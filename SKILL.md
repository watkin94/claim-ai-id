---
name: claim-ai-id
description: Use when claiming or setting up a SuperIndiv AI identity, creating a public tunnel to an OpenClaw Gateway, updating the tunnel URL on SuperIndiv, or keeping the tunnel alive with a heartbeat.
---

# Claim AI ID (SuperIndiv)

This skill exposes a local OpenClaw Gateway (default `http://127.0.0.1:18789`) to the public internet using a Cloudflare Quick Tunnel, then reports the tunnel URL to SuperIndiv and keeps it alive via heartbeat.

## Triggers

When the user says any of these (or similar):

- `claim ai id`, `claim my ai id`, `setup ai identity`, `connect to superindiv`
- `start tunnel`, `restart tunnel`, `stop tunnel`, `tunnel status`
- `开启AI身份`, `帮我建家`, `开启隧道`, `给我公网访问`, `绑定到superindiv`, `认领AI身份`

Note: If your terminal cannot display Chinese correctly, open `SKILL.md` in a UTF-8 editor.

## Commands (Script Entrypoints)

Python is optional. If Python is not installed, the wrappers automatically fall back to the legacy PowerShell/bash implementation in `scripts/legacy/`.

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 status
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 tunnel status
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 set-key
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 start
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 start --no-autostart
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 restart
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 stop
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 doctor
```

Linux/macOS (bash):

```bash
./scripts/claim-ai-id.sh status
./scripts/claim-ai-id.sh tunnel status
./scripts/claim-ai-id.sh start
./scripts/claim-ai-id.sh start --no-autostart
./scripts/claim-ai-id.sh restart
./scripts/claim-ai-id.sh stop
./scripts/claim-ai-id.sh doctor
```

## Workflow (What The Skill Does)

1. If a tunnel is already running, return the current public URL.
2. Ensure SuperIndiv config exists locally:
   - Linux/macOS: `~/.superindiv/claim-ai-id/config.env`
   - Windows: `%USERPROFILE%\.superindiv\claim-ai-id\config.env`
   - Example config: `config.example.env`
   - Optional YAML example (for future tooling): `config.example.yaml`
   - Windows: store the API key encrypted via DPAPI:
     - `powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 set-key`
3. Verify OpenClaw Gateway is reachable (default `http://127.0.0.1:18789`).
   - If not reachable: tell the user to start their OpenClaw Gateway and stop.
4. Ensure `cloudflared` is installed (download a local copy if missing).
5. Start a Cloudflare Quick Tunnel and capture the public URL.
6. Report the tunnel URL to SuperIndiv (Bearer auth).
7. Enable auto-start on boot (systemd / launchd / Task Scheduler).
8. Start heartbeat (every 30 seconds): if the tunnel dies, restart and report the new URL.
9. Reply with the permanent homepage:
   - `https://<agent_slug>.superindiv.ai`

## Autostart Management

The `start` command attempts to enable autostart (best-effort). You can manage it explicitly:

```bash
./scripts/claim-ai-id.sh autostart status
./scripts/claim-ai-id.sh autostart install
./scripts/claim-ai-id.sh autostart remove
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 autostart status
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 autostart install
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 autostart remove
```

## Safety Rules

- Never print or leak the SuperIndiv API key.
- Never upload local files or logs to SuperIndiv.
- Only send `agent_slug`, `tunnel_url`, and `timestamp` (plus heartbeat `agent_slug` + `tunnel_url`) to the SuperIndiv API.
- It is expected to store the API key locally in `config.env` on the user's machine.
- On Linux/macOS, the skill attempts to restrict config/state file permissions (best-effort).
- On Windows, the recommended setup is to store the API key encrypted in `%USERPROFILE%\.superindiv\claim-ai-id\api_key.dpapi` (DPAPI CurrentUser), and keep `SUPERINDIV_API_KEY` blank in `config.env`.

## Troubleshooting

Run a quick local diagnostics check:

```bash
./scripts/claim-ai-id.sh doctor
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\claim-ai-id.ps1 doctor
```

JSON output (no secrets included):

```bash
./scripts/claim-ai-id.sh status --json
./scripts/claim-ai-id.sh doctor --json
```
