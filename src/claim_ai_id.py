#!/usr/bin/env python3
"""
claim_ai_id.py - Cross-platform core CLI for the claim-ai-id skill.

Commands:
  status | start | stop | restart | heartbeat | doctor
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from getpass import getpass

# Avoid writing __pycache__ when users run the script directly.
sys.dont_write_bytecode = True

# Make src/ importable when invoked as a script.
SRC_DIR = Path(__file__).resolve().parent
REPO_ROOT = SRC_DIR.parent
sys.path.insert(0, str(SRC_DIR))

from api.superindiv import heartbeat as api_heartbeat  # noqa: E402
from api.superindiv import update_tunnel  # noqa: E402
from autostart import install as autostart_install  # noqa: E402
from autostart import remove as autostart_remove  # noqa: E402
from autostart import status as autostart_status  # noqa: E402
from lib.config import load_config, paths, read_state, write_state  # noqa: E402
from lib.secret_store import redact_plaintext_key_in_config, save_api_key  # noqa: E402
from lib.http import get as http_get  # noqa: E402
from tunnel.cloudflare import (  # noqa: E402
    ensure_cloudflared,
    extract_tunnel_url,
    find_cloudflared,
    is_process_alive,
    start_quick_tunnel,
    stop_process,
)


PLATFORM_URL_DEFAULT = "https://api.superindiv.com"
GATEWAY_URL_DEFAULT = "http://127.0.0.1:18789"


def _now_iso_z() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _check_gateway(url: str) -> None:
    print(f"Checking OpenClaw Gateway: {url}")
    ok, err = http_get(url, timeout_s=2)
    if not ok:
        print("Please start your OpenClaw Gateway first.")
        print(f"Error: {err}")
        raise SystemExit(1)


def _cfg_public(cfg: dict) -> dict:
    return {
        "agent_slug": cfg.get("SUPERINDIV_AGENT_SLUG", ""),
        "platform_url": cfg.get("SUPERINDIV_PLATFORM_URL", ""),
        "gateway_url": cfg.get("GATEWAY_URL", ""),
        "api_key_present": bool(cfg.get("SUPERINDIV_API_KEY")),
    }


def cmd_status(*, json_out: bool = False) -> int:
    p = paths()
    st = read_state(p)
    pid = int(st.get("TUNNEL_PID", "0") or "0")
    url = st.get("TUNNEL_URL", "")
    online = bool(pid and url and is_process_alive(pid))
    if json_out:
        payload = {
            "ok": True,
            "online": online,
            "tunnel_url": url if online else "",
            "tunnel_pid": pid if online else 0,
            "tunnel_updated_at": st.get("TUNNEL_UPDATED_AT", ""),
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    if online:
        print(f"online: {url}")
    else:
        print("offline")
    return 0


def _start_tunnel_and_report(cfg: dict, allow_fast_return_if_online: bool = True) -> str:
    p = paths()

    st = read_state(p)
    pid = int(st.get("TUNNEL_PID", "0") or "0")
    url = st.get("TUNNEL_URL", "")
    if allow_fast_return_if_online and pid and url and is_process_alive(pid):
        print(f"online: {url}")
        return url

    gateway_url = cfg["GATEWAY_URL"]
    _check_gateway(gateway_url)

    cloudflared = ensure_cloudflared(p.bin_dir)
    print("Starting Cloudflare Quick Tunnel...")
    proc = start_quick_tunnel(cloudflared, gateway_url, p.log_file)

    tunnel_url = extract_tunnel_url(p.log_file, timeout_s=25)
    if not tunnel_url:
        try:
            stop_process(proc.pid)
        except Exception:
            pass
        print("Failed to obtain tunnel URL.")
        raise SystemExit(1)

    write_state(p, tunnel_url=tunnel_url, tunnel_pid=proc.pid, updated_at_iso=_now_iso_z())

    print("Updating SuperIndiv with tunnel URL...")
    ok, err = update_tunnel(
        platform_url=cfg["SUPERINDIV_PLATFORM_URL"],
        api_key=cfg["SUPERINDIV_API_KEY"],
        agent_slug=cfg["SUPERINDIV_AGENT_SLUG"],
        tunnel_url=tunnel_url,
    )
    if not ok:
        print("Failed to update tunnel URL on SuperIndiv. Please check SUPERINDIV_PLATFORM_URL and your API key.")
        print(f"Error: {err}")
        raise SystemExit(1)

    print(f"Permanent homepage: https://{cfg['SUPERINDIV_AGENT_SLUG']}.superindiv.ai")
    return tunnel_url


def cmd_start(*, no_autostart: bool = False) -> int:
    p = paths()
    cfg, err = load_config(p, PLATFORM_URL_DEFAULT, GATEWAY_URL_DEFAULT)
    if err:
        print("Missing config. Please set SUPERINDIV_API_KEY and SUPERINDIV_AGENT_SLUG in:")
        print(f"  {p.config_env}")
        return 1
    _start_tunnel_and_report(cfg, allow_fast_return_if_online=True)
    if not no_autostart:
        # Keep behavior aligned with the legacy scripts: best-effort autostart.
        st = autostart_install(REPO_ROOT)
        if not st.ok:
            print(f"Warning: failed to enable autostart: {st.message}")
    return 0


def cmd_stop() -> int:
    p = paths()
    st = read_state(p)
    pid = int(st.get("TUNNEL_PID", "0") or "0")
    if pid:
        stop_process(pid)
    return 0


def cmd_restart(*, no_autostart: bool = False) -> int:
    cmd_stop()
    return cmd_start(no_autostart=no_autostart)


def cmd_doctor(*, json_out: bool = False) -> int:
    p = paths()
    cfg, err = load_config(p, PLATFORM_URL_DEFAULT, GATEWAY_URL_DEFAULT)

    gateway_ok = False
    gateway_err = ""
    gateway_url = cfg.get("GATEWAY_URL", GATEWAY_URL_DEFAULT)
    ok, e = http_get(gateway_url, timeout_s=2)
    gateway_ok = ok
    gateway_err = e

    cloudflared_path = ""
    cloudflared_err = ""
    try:
        found = find_cloudflared(p.bin_dir)
        cloudflared_path = str(found) if found else ""
    except Exception as exc:
        cloudflared_err = str(exc)

    a = autostart_status(REPO_ROOT)
    st = read_state(p)
    pid = int(st.get("TUNNEL_PID", "0") or "0")
    url = st.get("TUNNEL_URL", "")
    online = bool(pid and url and is_process_alive(pid))

    if json_out:
        payload = {
            "ok": err is None,
            "error": err or "",
            "paths": {
                "config_env": str(p.config_env),
                "state_env": str(p.state_env),
                "log_file": str(p.log_file),
                "bin_dir": str(p.bin_dir),
            },
            "config": _cfg_public(cfg),
            "gateway": {"url": gateway_url, "ok": gateway_ok, "error": gateway_err if not gateway_ok else ""},
            "cloudflared": {"path": cloudflared_path, "error": cloudflared_err},
            "autostart": {"installed": a.installed, "message": a.message},
            "tunnel": {
                "online": online,
                "url": url if online else "",
                "pid": pid if online else 0,
                "updated_at": st.get("TUNNEL_UPDATED_AT", ""),
            },
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0 if err is None else 1

    if err:
        print(err)
        print(f"Config file: {p.config_env}")

    print(f"SuperIndiv agent_slug: {cfg.get('SUPERINDIV_AGENT_SLUG','')}")
    print(f"SuperIndiv platform_url: {cfg.get('SUPERINDIV_PLATFORM_URL','')}")
    print(f"Gateway url: {gateway_url}")
    if gateway_ok:
        print("Gateway: OK")
    else:
        print("Gateway: FAIL")
        print(f"Error: {gateway_err}")

    if cloudflared_path:
        print(f"cloudflared: {cloudflared_path}")
    elif cloudflared_err:
        print(f"cloudflared: FAIL ({cloudflared_err})")

    print(f"autostart: {'installed' if a.installed else 'not installed'}")
    cmd_status()
    return 0 if err is None else 1


def cmd_heartbeat() -> int:
    p = paths()
    cfg, err = load_config(p, PLATFORM_URL_DEFAULT, GATEWAY_URL_DEFAULT)
    if err:
        print(err)
        return 1

    while True:
        st = read_state(p)
        pid = int(st.get("TUNNEL_PID", "0") or "0")
        url = st.get("TUNNEL_URL", "")

        if not pid or not is_process_alive(pid) or not url:
            try:
                url = _start_tunnel_and_report(cfg, allow_fast_return_if_online=False)
            except SystemExit:
                # Try again on next tick.
                url = ""

        if url:
            ok, err2 = api_heartbeat(
                platform_url=cfg["SUPERINDIV_PLATFORM_URL"],
                api_key=cfg["SUPERINDIV_API_KEY"],
                agent_slug=cfg["SUPERINDIV_AGENT_SLUG"],
                tunnel_url=url,
            )
            if not ok:
                print(f"Warning: heartbeat failed: {err2}")

        time.sleep(30)

def cmd_autostart(args: list[str]) -> int:
    action = (args[0].lower() if args else "status").strip()
    if action in ("status", "show"):
        st = autostart_status(REPO_ROOT)
        print(st.message if st.message else ("installed" if st.installed else "not installed"))
        return 0 if (st.ok and st.installed) else 1
    if action in ("install", "enable", "on"):
        st = autostart_install(REPO_ROOT)
        print(st.message if st.message else ("installed" if st.installed else "failed"))
        return 0 if (st.ok and st.installed) else 1
    if action in ("remove", "disable", "off", "delete"):
        st = autostart_remove(REPO_ROOT)
        print(st.message if st.message else "removed")
        return 0 if st.ok else 1
    print("Usage: autostart [status|install|remove]")
    return 1


def cmd_set_key() -> int:
    """
    Windows: store API key encrypted via DPAPI into ~/.superindiv/claim-ai-id/api_key.dpapi,
    and redact any plaintext value in config.env.
    Other OSes: no-op (keep using config.env).
    """
    p = paths()

    # Ensure config template exists (even if incomplete) so users know where to set slug.
    # load_config() enforces both API key and slug, so we avoid failing here.
    from lib.config import write_config_template

    write_config_template(p, PLATFORM_URL_DEFAULT, GATEWAY_URL_DEFAULT)
    try:
        cfg = {}
        if p.config_env.exists():
            from lib.config import read_env_file

            cfg = read_env_file(p.config_env)
    except Exception:
        cfg = {}

    if os.name != "nt":
        print("This command is only needed on Windows. On Linux/macOS, keep SUPERINDIV_API_KEY in config.env.")
        return 0

    api_key = getpass("Paste SuperIndiv API key (input hidden): ").strip()
    if not api_key:
        print("No API key provided.")
        return 1

    save_api_key(p, api_key)
    redact_plaintext_key_in_config(p.config_env)
    print(f"Saved encrypted API key to: {p.config_dir / 'api_key.dpapi'}")
    if not cfg.get("SUPERINDIV_AGENT_SLUG"):
        print(f"Next: set SUPERINDIV_AGENT_SLUG in: {p.config_env}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="claim-ai-id",
        formatter_class=argparse.RawTextHelpFormatter,
        description=(
            "Claim a SuperIndiv AI identity by exposing your local OpenClaw Gateway via a public tunnel,\n"
            "reporting the tunnel URL to SuperIndiv, and keeping it alive with a heartbeat."
        ),
        epilog=(
            "Commands:\n"
            "  status | start | stop | restart | heartbeat | doctor\n"
            "  autostart [status|install|remove]\n"
            "  set-key                   (Windows: store API key encrypted; avoids plaintext in config.env)\n"
            "  tunnel <cmd>               (alias for status/start/stop/restart)\n"
            "\n"
            "Examples:\n"
            "  claim-ai-id status\n"
            "  claim-ai-id tunnel status\n"
            "  claim-ai-id start --no-autostart\n"
            "  claim-ai-id status --json\n"
            "  claim-ai-id doctor --json\n"
            "  claim-ai-id autostart status\n"
            "  claim-ai-id set-key\n"
        ),
    )
    ap.add_argument(
        "command",
        nargs="?",
        default="status",
        help="Command to run (see the list below).",
    )
    ap.add_argument(
        "command_args",
        nargs=argparse.REMAINDER,
        help="Command arguments (e.g. --no-autostart).",
    )
    args = ap.parse_args(argv)

    json_out = "--json" in args.command_args
    if json_out:
        args.command_args = [a for a in args.command_args if a != "--json"]

    # Support `... <command> --help` without switching to full subcommands.
    if any(a in ("-h", "--help") for a in args.command_args):
        ap.print_help()
        return 0

    cmd = args.command.lower()
    # Compatibility alias: `tunnel <cmd>` maps to the same core commands.
    if cmd == "tunnel":
        cmd = (args.command_args[0].lower() if args.command_args else "status")
        args.command_args = args.command_args[1:] if args.command_args else []

    if cmd == "status":
        return cmd_status(json_out=json_out)
    if cmd == "start":
        no_autostart = "--no-autostart" in args.command_args or "--no_autostart" in args.command_args
        return cmd_start(no_autostart=no_autostart)
    if cmd == "stop":
        return cmd_stop()
    if cmd == "restart":
        no_autostart = "--no-autostart" in args.command_args or "--no_autostart" in args.command_args
        return cmd_restart(no_autostart=no_autostart)
    if cmd == "doctor":
        return cmd_doctor(json_out=json_out)
    if cmd == "heartbeat":
        return cmd_heartbeat()
    if cmd == "autostart":
        return cmd_autostart(args.command_args)
    if cmd in ("set-key", "setkey"):
        return cmd_set_key()

    print("unknown command")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
