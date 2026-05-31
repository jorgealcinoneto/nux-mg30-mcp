"""MCP Server para NUX MG-30 via USB MIDI."""

import json
from mcp.server.fastmcp import FastMCP
from mg30_protocol import MG30Connection

mcp = FastMCP("nux-mg30", instructions="Controla NUX MG-30 via USB MIDI")
mg30 = MG30Connection()


@mcp.tool()
def list_midi_devices() -> str:
    """Lista todas as portas MIDI USB disponíveis no sistema."""
    devices = MG30Connection.list_devices()
    if not devices["output_ports"] and not devices["input_ports"]:
        return "Nenhuma porta MIDI encontrada. Verifique se o MG-30 está conectado via USB."
    return json.dumps(devices, indent=2, ensure_ascii=False)


@mcp.tool()
def connect(port_name: str = "") -> str:
    """Conecta ao NUX MG-30 via USB MIDI.

    Args:
        port_name: Nome (ou parte do nome) da porta MIDI. Se vazio, busca automaticamente.
    """
    if mg30.connected:
        return "Já conectado ao MG-30."
    try:
        device = mg30.connect(port_name if port_name else None)
        status = mg30.get_status()
        lines = [
            f"Conectado ao MG-30 via '{device}' (firmware {status['firmware']}).",
            f"Preset atual: {status['program_label']} — {status['program_name']}",
        ]
        if status["effect_chain_available"]:
            lines.append(f"Scene: {status['scene']}, Tempo: {status['tempo_bpm']} BPM")
            lines.append(f"Cadeia: {', '.join(b['category'] for b in status['effect_chain'])}")
        else:
            lines.append(
                "Obs: leitura detalhada da cadeia de efeitos não suportada nesta "
                "firmware — troca de preset, tempo e liga/desliga de blocos funcionam."
            )
        return "\n".join(lines)
    except ConnectionError as e:
        return f"Erro de conexão: {e}"


@mcp.tool()
def disconnect() -> str:
    """Desconecta do NUX MG-30."""
    if not mg30.connected:
        return "Não está conectado."
    mg30.disconnect()
    return "Desconectado do MG-30."


@mcp.tool()
def get_status() -> str:
    """Retorna o estado atual do MG-30: preset, scene, tempo e cadeia de efeitos."""
    if not mg30.connected:
        return "Não conectado. Use 'connect' primeiro."
    status = mg30.get_status()
    lines = [
        f"Firmware: {status['firmware']}",
        f"Preset: {status['program_label']} — {status['program_name']}",
    ]
    if status["effect_chain_available"]:
        lines.append(f"Scene: {status['scene']} | Tempo: {status['tempo_bpm']} BPM")
        lines.append("")
        lines.append("Cadeia de efeitos:")
        for block in status["effect_chain"]:
            state = "ON" if block["active"] else "OFF"
            parallel = " [parallel]" if block["parallel"] else ""
            enabled = "" if block["enabled"] else " (disabled)"
            lines.append(f"  [{state}] {block['category']}: {block['name']}{parallel}{enabled}")
    else:
        lines.append(
            "\nLeitura detalhada da cadeia de efeitos não disponível nesta firmware. "
            "Use set_effect(block, on) para ligar/desligar blocos."
        )
    return "\n".join(lines)


@mcp.tool()
def list_presets() -> str:
    """Lista todos os 128 presets do MG-30 com seus nomes."""
    if not mg30.connected:
        return "Não conectado. Use 'connect' primeiro."
    presets = mg30.list_presets()
    lines = []
    for p in presets:
        marker = " ◀" if p["active"] else ""
        lines.append(f"{p['label']}: {p['name']}{marker}")
    return "\n".join(lines)


@mcp.tool()
def change_preset(preset: str) -> str:
    """Troca o preset ativo do MG-30.

    Args:
        preset: Número (0-127) ou label (ex: '01A', '05C', '32D').
    """
    if not mg30.connected:
        return "Não conectado. Use 'connect' primeiro."

    program_no = _parse_preset(preset)
    if program_no is None:
        return f"Preset inválido: '{preset}'. Use número (0-127) ou label (ex: '05C')."

    mg30.change_program(program_no)
    status = mg30.get_status()
    return (
        f"Preset trocado para {status['program_label']} — {status['program_name']}\n"
        f"Tempo: {status['tempo_bpm']} BPM"
    )


@mcp.tool()
def toggle_effect(block: str) -> str:
    """Liga/desliga um bloco de efeito no preset atual.

    Args:
        block: ID do bloco (WAH, CMP, EFX, AMP, EQ, GATE, MOD, DLY, RVB, IR, S/R, VOL).
    """
    if not mg30.connected:
        return "Não conectado. Use 'connect' primeiro."
    try:
        new_state = mg30.toggle_effect(block)
        state_str = "ON" if new_state else "OFF"
        return f"{block.upper()} → {state_str}"
    except ValueError as e:
        return str(e)


@mcp.tool()
def set_effect(block: str, on: bool) -> str:
    """Liga ou desliga um bloco de efeito explicitamente (funciona em qualquer firmware).

    Args:
        block: ID do bloco (WAH, CMP, EFX, AMP, EQ, GATE, MOD, DLY, RVB, IR, S/R, VOL).
        on: True para ligar, False para desligar.
    """
    if not mg30.connected:
        return "Não conectado. Use 'connect' primeiro."
    try:
        mg30.set_effect(block, on)
        return f"{block.upper()} → {'ON' if on else 'OFF'}"
    except ValueError as e:
        return str(e)


@mcp.tool()
def set_tempo(bpm: int) -> str:
    """Define o tempo (BPM) do preset atual.

    Args:
        bpm: Valor entre 40 e 480.
    """
    if not mg30.connected:
        return "Não conectado. Use 'connect' primeiro."
    try:
        mg30.set_tempo(bpm)
        return f"Tempo definido: {bpm} BPM"
    except ValueError as e:
        return str(e)


@mcp.tool()
def list_effects(category: str = "") -> str:
    """Lista os efeitos disponíveis para uma categoria, ou todas as categorias.

    Args:
        category: ID da categoria (WAH, CMP, EFX, AMP, EQ, GATE, MOD, DLY, RVB, IR). Vazio = todas.
    """
    from effects import CATEGORIES, EFFECTS_BY_SAVE_ON

    if category:
        cat_id = category.upper()
        if cat_id not in CATEGORIES:
            return f"Categoria inválida: '{category}'. Use: {', '.join(CATEGORIES.keys())}"
        effects = EFFECTS_BY_SAVE_ON.get(cat_id, {})
        lines = [f"Efeitos em {cat_id}:"]
        for effect in effects.values():
            lines.append(f"  • {effect.name} ({effect.subcategory})")
        return "\n".join(lines)

    lines = ["Categorias disponíveis:"]
    for cat_id, cat in CATEGORIES.items():
        count = len(EFFECTS_BY_SAVE_ON.get(cat_id, {}))
        lines.append(f"  {cat_id} (CC#{cat.cc_no}) — {count} efeitos")
    return "\n".join(lines)


def _parse_preset(value: str) -> int | None:
    if value.isdigit():
        n = int(value)
        return n if 0 <= n <= 127 else None
    value = value.upper().strip()
    if len(value) >= 2 and value[-1] in "ABCD":
        try:
            num = int(value[:-1])
            char_offset = "ABCD".index(value[-1])
            program_no = (num - 1) * 4 + char_offset
            return program_no if 0 <= program_no <= 127 else None
        except ValueError:
            return None
    return None


if __name__ == "__main__":
    mcp.run()
