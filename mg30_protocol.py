"""Protocolo MIDI SysEx do NUX MG-30 via USB."""

import time
import rtmidi
from effects import (
    CATEGORIES, EFFECTS_BY_SAVE_ON, EFFECTS_BY_SAVE_OFF, EffectDefinition,
)

SYSEX_HEADER = [0xF0, 0x43, 0x58]
SYSEX_END = 0xF7
IDENTITY_HEADER = [0x43, 0x58, 0x10]  # resposta ao comando 0x00


class EffectBlock:
    def __init__(self, definition: EffectDefinition, is_on: list[bool],
                 is_enabled: bool = True, is_parallel: bool = False):
        self.definition = definition
        self.is_on = is_on
        self.is_enabled = is_enabled
        self.is_parallel = is_parallel

    def to_dict(self, scene: int) -> dict:
        return {
            "category": self.definition.category.id,
            "name": self.definition.name,
            "subcategory": self.definition.subcategory,
            "active": self.is_on[scene] if scene < len(self.is_on) else False,
            "enabled": self.is_enabled,
            "parallel": self.is_parallel,
            "scenes": {
                f"S{i+1}": self.is_on[i] for i in range(len(self.is_on))
            },
        }


class MG30Connection:
    def __init__(self):
        self.midi_out: rtmidi.MidiOut | None = None
        self.midi_in: rtmidi.MidiIn | None = None
        self.program_no: int = 0
        self.scene: int = 0
        self.tempo: int = 120
        self.program_names: list[str] = []
        self.effect_chain: list[EffectBlock] = []
        self.firmware: str = ""
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    @staticmethod
    def list_devices() -> dict[str, list[str]]:
        midi_out = rtmidi.MidiOut()
        midi_in = rtmidi.MidiIn()
        result = {
            "output_ports": midi_out.get_ports(),
            "input_ports": midi_in.get_ports(),
        }
        del midi_out, midi_in
        return result

    def connect(self, port_name: str | None = None) -> str:
        self.midi_out = rtmidi.MidiOut()
        self.midi_in = rtmidi.MidiIn()
        self.midi_in.ignore_types(sysex=False)

        out_ports = self.midi_out.get_ports()
        in_ports = self.midi_in.get_ports()

        out_idx = None
        in_idx = None

        for i, name in enumerate(out_ports):
            if port_name and port_name.lower() in name.lower():
                out_idx = i
                break
            if "nux" in name.lower() or "mg-30" in name.lower() or "mg30" in name.lower():
                out_idx = i
                break

        for i, name in enumerate(in_ports):
            if port_name and port_name.lower() in name.lower():
                in_idx = i
                break
            if "nux" in name.lower() or "mg-30" in name.lower() or "mg30" in name.lower():
                in_idx = i
                break

        if out_idx is None or in_idx is None:
            available = {"output": out_ports, "input": in_ports}
            raise ConnectionError(
                f"MG-30 não encontrado nas portas MIDI. Disponíveis: {available}"
            )

        self.midi_out.open_port(out_idx)
        self.midi_in.open_port(in_idx)

        device_name = out_ports[out_idx]
        if not self._verify_device():
            self.disconnect()
            raise ConnectionError(
                f"Dispositivo '{device_name}' não é um NUX MG-30 v4.0.3"
            )

        self._connected = True
        self._load_current_state()
        return device_name

    def disconnect(self):
        if self.midi_out:
            self.midi_out.close_port()
            self.midi_out = None
        if self.midi_in:
            self.midi_in.close_port()
            self.midi_in = None
        self._connected = False
        self.program_names.clear()
        self.effect_chain.clear()

    def _send(self, data: list[int]):
        self.midi_out.send_message(data)

    def _receive(self, timeout: float = 2.0) -> list[int] | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self.midi_in.get_message()
            if msg:
                return msg[0]
            time.sleep(0.01)
        return None

    def _receive_sysex(self, expected_header: list[int],
                       expected_len: int | set[int] | None = None,
                       timeout: float = 2.0) -> list[int] | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self.midi_in.get_message()
            if msg:
                data = msg[0]
                if data and data[0] == 0xF0:
                    header_match = data[1:1+len(expected_header)] == expected_header
                    if isinstance(expected_len, int):
                        len_match = len(data) == expected_len
                    elif isinstance(expected_len, set):
                        len_match = len(data) in expected_len
                    else:
                        len_match = True
                    if header_match and len_match:
                        return data
            time.sleep(0.005)
        return None

    def _verify_device(self) -> bool:
        self._send([0xF0, 0x43, 0x58, 0x00, 0xF7])
        resp = self._receive_sysex(IDENTITY_HEADER, expected_len=45)
        if resp is None:
            return False
        # Firmware string começa no byte 4 (ex: "v6.0.2"), termina em 0x00
        fw_bytes = []
        for b in resp[4:]:
            if b == 0:
                break
            fw_bytes.append(b)
        self.firmware = "".join(chr(b) for b in fw_bytes)
        # Nome do modelo aparece após os zeros (ex: "MG-30")
        model = "".join(
            chr(b) for b in resp[37:43] if 32 <= b < 127
        ).strip()
        # Aceita qualquer MG-30 (header de identidade já confirmou ser NUX)
        return resp[:3] == [0xF0] + IDENTITY_HEADER[:2] and (
            "MG-30" in model or len(self.firmware) > 0
        )

    def _load_current_state(self):
        self._send([0xF0, 0x43, 0x58, 0x70, 0x15, 0x00, 0xF7])
        resp = self._receive_sysex([0x43, 0x58, 0x70, 0x15, 0x02], expected_len=15)
        if resp:
            self.program_no = resp[6]
            self.scene = resp[9]

        self._send([0xF0, 0x43, 0x58, 0x70, 0x0C, 0x00, 0xF7])
        resp = self._receive_sysex([0x43, 0x58, 0x70, 0x0C, 0x02],
                                   expected_len={218, 222})
        if resp:
            self._parse_effect_state(resp)

        self._load_all_preset_names()

    def _load_all_preset_names(self):
        self.program_names.clear()
        for i in range(128):
            self._send([
                0xF0, 0x43, 0x58, 0x70, 0x0B, 0x00,
                i, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF7
            ])
            resp = self._receive_sysex(
                [0x43, 0x58, 0x70, 0x0B, 0x02], expected_len={218, 222}, timeout=3.0
            )
            if resp:
                name = self._extract_program_name(resp)
                self.program_names.append(name if name else f"Preset {self._program_no_to_label(i)}")
            else:
                self.program_names.append(f"Preset {self._program_no_to_label(i)}")

    @staticmethod
    def _decode_name_at(data: list[int], start: int) -> str:
        """Decodifica nome no esquema 3-bytes->2-chars do MG-30 a partir de `start`."""
        result = []
        i = start
        while i + 2 < len(data):
            c1 = data[i]
            if c1 == 0 or not (32 <= c1 < 127):
                break
            result.append(chr(c1))
            second = data[i + 2] // 2
            if data[i + 1] == 1:
                second += 0x40
            if second == 0 or not (32 <= second < 127):
                break
            result.append(chr(second))
            i += 3
        return "".join(result)

    def _extract_program_name(self, data: list[int]) -> str:
        """Acha o nome do preset.

        v4.0.3 (resposta de 218 bytes): offset fixo 165.
        v6.0.2 (resposta de 222 bytes): o nome não tem offset fixo (há dados
        variáveis antes dele). Varremos os offsets candidatos, pegamos o
        decode mais longo e removemos o artefato de prefixo "letra+espaço".
        Best-effort — nomes podem perder o 1º caractere em alguns presets.
        """
        if len(data) == 218:
            return self._decode_name_at(data, 165).strip()

        # Firmware v6+: escolhe o candidato mais longo
        best = ""
        for s in range(169, 175):
            cand = self._decode_name_at(data, s)
            if len(cand) > len(best):
                best = cand
        # Remove prefixo espúrio do tipo "X " ou "X-" (1 char + separador)
        if len(best) >= 3 and best[1] in " -" and best[0] not in " -":
            best = best[2:]
        return best.strip()

    def _parse_effect_state(self, data: list[int]):
        self.effect_chain.clear()

        # Nome funciona em ambas as firmwares via scanner
        name = self._extract_program_name(data)
        if self.program_no < len(self.program_names) and name:
            self.program_names[self.program_no] = name

        # O mapeamento detalhado da cadeia de efeitos só foi confirmado
        # para o firmware v4.0.3 (resposta de 218 bytes). Em firmwares
        # mais novas os offsets mudaram; evitamos exibir dados incorretos.
        if len(data) != 218:
            return

        self.tempo = data[143] * 64 + data[144]

        effect_type_chain = self._get_effect_type_chain(data)

        block_configs = [
            (0, "WAH", 8, 2, 1, "single"),
            (1, "CMP", 9, 4, 1, "dual"),
            (2, "EFX", 11, 8, 1, "single"),
            (3, "AMP", 12, 16, 1, "dual"),
            (4, "EQ", 14, 32, 1, "single"),
            (5, "GATE", 15, 64, 1, "dual"),
            (6, "MOD", 17, 1, 0, "single"),
            (7, "DLY", 18, 2, 0, "dual"),
            (8, "RVB", 20, 1, 2, "single"),
            (9, "IR", 21, 2, 2, "dual"),
            (10, "S/R", 22, 4, 2, "dual"),
            (11, "VOL", 24, 8, 2, "dual"),
        ]

        type_to_config = {cfg[0]: cfg for cfg in block_configs}

        for effect_type in effect_type_chain:
            if effect_type not in type_to_config:
                continue
            _, cat_id, byte_loc, mask, scene_offset, mode = type_to_config[effect_type]

            effect_code = data[byte_loc]
            definition = EFFECTS_BY_SAVE_ON.get(cat_id, {}).get(effect_code)
            if definition is None and mode == "dual":
                definition = EFFECTS_BY_SAVE_OFF.get(cat_id, {}).get(effect_code)
            if definition is None:
                continue

            s1 = bool(data[208 + scene_offset] & mask)
            s2 = bool(data[211 + scene_offset] & mask)
            s3 = bool(data[214 + scene_offset] & mask)

            block = EffectBlock(definition, [s1, s2, s3])
            if cat_id == "WAH" and data[194] != 2:
                block.is_enabled = False

            self.effect_chain.append(block)

        # Parallel routing for MOD/DLY/RVB
        mod_dly_rvb = [b for b in self.effect_chain
                       if b.definition.category.id in ("MOD", "DLY", "RVB")]
        if len(mod_dly_rvb) == 3:
            if data[146] & 2:
                mod_dly_rvb[0].is_parallel = True
                mod_dly_rvb[1].is_parallel = True
            if data[146] & 4:
                mod_dly_rvb[1].is_parallel = True
                mod_dly_rvb[2].is_parallel = True

    def _get_effect_type_chain(self, data: list[int]) -> list[int]:
        return [
            data[147],
            data[149] // 2,
            data[150],
            data[152] // 2,
            data[153],
            data[155] // 2,
            data[156],
            data[158] // 2,
            data[159],
            data[161] // 2,
            data[162],
            data[164] // 2,
        ]

    # --- Comandos públicos ---

    def change_program(self, program_no: int):
        if not 0 <= program_no <= 127:
            raise ValueError("program_no deve ser entre 0 e 127")
        self._send([0xC0, program_no])
        self.program_no = program_no
        self.scene = 0
        time.sleep(0.1)
        self._send([
            0xF0, 0x43, 0x58, 0x70, 0x0B, 0x00,
            program_no, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF7
        ])
        resp = self._receive_sysex(
            [0x43, 0x58, 0x70, 0x0B, 0x02], expected_len={218, 222}, timeout=3.0
        )
        if resp:
            self._parse_effect_state(resp)

    def toggle_effect(self, category_id: str) -> bool:
        """Alterna um bloco. Requer estado da cadeia (apenas firmware v4.0.3)."""
        category_id = category_id.upper()
        block = None
        for b in self.effect_chain:
            if b.definition.category.id == category_id:
                block = b
                break
        if block is None:
            raise ValueError(
                f"Estado do bloco '{category_id}' indisponível nesta firmware "
                f"({self.firmware}). Use set_effect com on=True/False."
            )

        currently_on = block.is_on[self.scene]
        cc_value = block.definition.cc_off if currently_on else block.definition.cc_on
        cc_no = block.definition.category.cc_no
        self._send([0xB0, cc_no, cc_value])
        block.is_on[self.scene] = not currently_on
        return block.is_on[self.scene]

    def set_effect(self, category_id: str, on: bool):
        """Liga/desliga um bloco enviando CC diretamente (independe de firmware).

        Usa o efeito atualmente conhecido na cadeia se disponível; senão
        usa o primeiro efeito da categoria (os códigos on/off de bypass do
        bloco são consistentes por categoria via CC).
        """
        category_id = category_id.upper()
        if category_id not in CATEGORIES:
            raise ValueError(
                f"Categoria inválida: '{category_id}'. "
                f"Use uma de: {', '.join(CATEGORIES.keys())}"
            )

        # Procura o efeito específico do preset se a cadeia foi parseada
        definition = None
        for b in self.effect_chain:
            if b.definition.category.id == category_id:
                definition = b.definition
                break
        # Fallback: qualquer efeito da categoria (cc_on/cc_off do bypass)
        if definition is None:
            candidates = list(EFFECTS_BY_SAVE_ON.get(category_id, {}).values())
            if not candidates:
                raise ValueError(f"Sem definição de efeito para '{category_id}'")
            definition = candidates[0]

        cc_no = definition.category.cc_no
        cc_value = definition.cc_on if on else definition.cc_off
        self._send([0xB0, cc_no, cc_value])

        # Atualiza estado local se conhecíamos o bloco
        for b in self.effect_chain:
            if b.definition.category.id == category_id:
                b.is_on[self.scene] = on

    def set_tempo(self, bpm: int):
        if not 40 <= bpm <= 480:
            raise ValueError("Tempo deve ser entre 40 e 480 BPM")
        self.tempo = bpm
        self._send([
            0xF0, 0x43, 0x58, 0x70, 0x03, 0x01,
            bpm // 128, bpm % 128,
            0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF7
        ])

    def get_status(self) -> dict:
        program_label = self._program_no_to_label(self.program_no)
        name = self.program_names[self.program_no] if self.program_no < len(self.program_names) else "-"
        return {
            "connected": self._connected,
            "firmware": self.firmware,
            "program_no": self.program_no,
            "program_label": program_label,
            "program_name": name,
            "scene": self.scene + 1,
            "tempo_bpm": self.tempo,
            "effect_chain": [b.to_dict(self.scene) for b in self.effect_chain],
            "effect_chain_available": len(self.effect_chain) > 0,
        }

    def list_presets(self) -> list[dict]:
        result = []
        for i, name in enumerate(self.program_names):
            result.append({
                "index": i,
                "label": self._program_no_to_label(i),
                "name": name,
                "active": i == self.program_no,
            })
        return result

    @staticmethod
    def _program_no_to_label(program_no: int) -> str:
        num = (program_no // 4) + 1
        char = "ABCD"[program_no % 4]
        return f"{num:02d}{char}"
