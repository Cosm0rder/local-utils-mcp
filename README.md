# local-utils-mcp

A small utility MCP (Model Context Protocol) stdio server for local LLM
agents: the handful of tools an agent needs constantly, with zero
dependencies (pure Python 3 standard library).

| Tool | Description |
|---|---|
| `now` | Current date/time (local + UTC + unix) |
| `calculate` | Safe arithmetic evaluation (AST-whitelisted: `+ - * / // % **`, parentheses, `sqrt`, `log`, `sin`, `floor`, …) |
| `text_stats` | Character / word / line / UTF-8 byte counts |
| `hash_text` | Hex digest (`sha256` default; also `sha512`, `sha1`, `md5`) |
| `system_status` | Read-only host snapshot: load average, disk, memory pressure, and memgate status if installed |
| `tts_speak` | Synthesize speech via a local TTS bridge and save a WAV file |

Speaks newline-delimited JSON-RPC over stdio (MCP protocol 2024-11-05).

## Configuration

| Environment variable | Default | Purpose |
|---|---|---|
| `TTS_HOST` | `127.0.0.1` | Host of the local TTS bridge used by `tts_speak` |
| `MCP_OUT_DIR` | `./output` | Where `tts_speak` writes WAV files |
| `MEMGATE_BIN` | `memgate` from `PATH` | memgate executable (or `memgate.py`) whose `status` output is included in `system_status`; the section is skipped if not found |

`tts_speak` expects a bridge that accepts `POST /tts` with a JSON body
`{"text": "..."}` on ports 8765–8768 (the port selects the voice variant)
and returns WAV audio.

## Usage

```sh
python3 local_utils_mcp.py
```

Example MCP host configuration (opencode):

```json
{
  "mcp": {
    "local-utils": {
      "type": "local",
      "command": ["python3", "/path/to/local_utils_mcp.py"],
      "enabled": true
    }
  }
}
```

## License

MIT — see [LICENSE](LICENSE).
