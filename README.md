# claim-ai-id

Expose a local OpenClaw Gateway to the public internet via a Cloudflare Quick Tunnel, then report the tunnel URL to SuperIndiv and keep it alive with a heartbeat.

Python is optional. On Windows/Linux/macOS the wrappers fall back to legacy PowerShell/bash scripts if Python is not installed.

## Prerequisites

- OpenClaw Gateway running locally (default: `http://127.0.0.1:18789`)
- A SuperIndiv `agent_slug`
- A SuperIndiv API key

## Quick Start

### Windows

1. Create the config template:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 doctor
```

2. Set your `agent_slug` in:

- `%USERPROFILE%\.superindiv\claim-ai-id\config.env`

3. Store your API key encrypted (DPAPI, CurrentUser):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 set-key
```

4. Start the tunnel:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 start
```

### Linux/macOS

1. Create the config template:

```bash
./scripts/claim-ai-id.sh doctor
```

2. Edit the config:

- `~/.superindiv/claim-ai-id/config.env`

3. Start the tunnel:

```bash
./scripts/claim-ai-id.sh start
```

## Common Commands

```bash
./scripts/claim-ai-id.sh status
./scripts/claim-ai-id.sh tunnel status
./scripts/claim-ai-id.sh restart
./scripts/claim-ai-id.sh stop
./scripts/claim-ai-id.sh autostart status
./scripts/claim-ai-id.sh autostart install
./scripts/claim-ai-id.sh autostart remove
```

Skip installing autostart:

```bash
./scripts/claim-ai-id.sh start --no-autostart
```

## Troubleshooting

Diagnostics:

```bash
./scripts/claim-ai-id.sh doctor
./scripts/claim-ai-id.sh doctor --json
./scripts/claim-ai-id.sh status --json
```

If the Gateway is not reachable, start your OpenClaw Gateway first (default: `http://127.0.0.1:18789`).

## Safety

- Never prints your API key.
- Only sends `agent_slug`, `tunnel_url`, and `timestamp` (and heartbeat `agent_slug` + `tunnel_url`) to the SuperIndiv API.
- Windows recommendation: store the API key encrypted in `%USERPROFILE%\.superindiv\claim-ai-id\api_key.dpapi` and keep `SUPERINDIV_API_KEY` blank in `config.env`.

## Reference

See [SKILL.md](SKILL.md) for the full skill instructions.

