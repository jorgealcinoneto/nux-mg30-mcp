# NUX MG-30 MCP

Servidor [MCP](https://modelcontextprotocol.io) para controlar a pedaleira **NUX MG-30** via USB MIDI a partir do Claude Code (ou qualquer cliente MCP).

Protocolo MIDI SysEx baseado em engenharia reversa do [mg30-controller](https://github.com/sirosss/mg30-controller) (GPLv3, firmware v4.0.3).

## Instalação

```bash
pip3 install -r requirements.txt --break-system-packages
```

Registro no Claude Code (já configurado em `~/.claude/.mcp.json`), ou manualmente:

```bash
claude mcp add nux-mg30 -- python3 /Users/jorgealcinoneto/dev/nux-mg30-mcp/server.py
```

## Tools

| Tool | Descrição |
|---|---|
| `list_midi_devices` | Lista portas MIDI USB |
| `connect` | Conecta ao MG-30 (auto-detecta) |
| `disconnect` | Desconecta |
| `get_status` | Preset atual, scene, tempo, firmware, cadeia de efeitos |
| `list_presets` | Os 128 presets com nomes |
| `change_preset` | Troca preset por número (0-127) ou label ("05C") |
| `toggle_effect` | Alterna um bloco (requer estado da cadeia — só v4.0.3) |
| `set_effect` | Liga/desliga um bloco explicitamente (qualquer firmware) |
| `set_tempo` | Define BPM (40-480) |
| `list_effects` | Catálogo de efeitos por categoria |

## Protocolo (resumo)

- **Header SysEx:** `F0 43 58 ...`
- **Identidade:** envia `F0 43 58 00 F7` → resposta `F0 43 58 10 <firmware> ... MG-30`
- **Program no atual:** `F0 43 58 70 15 00 F7` → byte[6]=preset, byte[9]=scene
- **Estado de efeitos:** `F0 43 58 70 0C 00 F7`
- **Ler preset N:** `F0 43 58 70 0B 00 <N> 00*7 F7`
- **Trocar preset:** Program Change MIDI `C0 <N>` (padrão, independe de firmware)
- **Liga/desliga bloco:** Control Change `B0 <cc_no> <valor>`
- **Tempo:** `F0 43 58 70 03 01 <bpm/128> <bpm%128> 03 00*5 F7`

## Compatibilidade de firmware

O `mg30-controller` original tem como alvo o firmware **v4.0.3** (resposta de estado = 218 bytes).

Firmwares mais novas mudaram o layout dos dados. No **v6.0.2** (testado):
- A resposta de estado tem **222 bytes** (4 a mais), e os offsets internos mudaram.
- ✅ **Funcionam plenamente:** troca de preset, tempo, liga/desliga de blocos (CC), detecção de firmware, leitura do preset/scene ativos.
- ⚠️ **Best-effort:** leitura dos nomes dos presets — o campo de nome não tem offset fixo no v6.0.2 e a decodificação pode perder o 1º caractere em alguns presets.
- ❌ **Não suportado:** leitura detalhada do estado da cadeia de efeitos (quais blocos estão on/off, tipos de efeito) — os offsets de `0x0C` no v6.0.2 ainda não foram mapeados.

Para mapear o v6.0.2 completamente seria preciso renomear presets para strings conhecidas e comparar os bytes, e alternar cada bloco observando as mudanças no buffer.
