from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple


WINDOWS_TASK_NAME = "claim-ai-id-heartbeat"
LINUX_SERVICE_NAME = "claim-ai-id.service"
MAC_LABEL = "com.superindiv.claim-ai-id"


@dataclass
class AutoStartResult:
    ok: bool
    installed: bool
    message: str


def _run(cmd: list[str], timeout_s: int = 15) -> Tuple[int, str]:
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        out = (cp.stdout or "").strip()
        err = (cp.stderr or "").strip()
        combined = "\n".join([s for s in [out, err] if s])
        return cp.returncode, combined
    except Exception as exc:
        return 1, str(exc)


def _repo_exec_paths(repo_root: Path) -> Tuple[Path, Path]:
    """
    Return (ps1_path, sh_path) wrapper entrypoints.
    """
    return (repo_root / "scripts" / "claim-ai-id.ps1").resolve(), (repo_root / "scripts" / "claim-ai-id.sh").resolve()


def _systemd_user_unit_path() -> Path:
    return (Path.home() / ".config" / "systemd" / "user" / LINUX_SERVICE_NAME).resolve()


def _launchd_plist_path() -> Path:
    return (Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist").resolve()


def render_systemd_unit(exec_sh: Path, repo_root: Path) -> str:
    return "\n".join(
        [
            "[Unit]",
            "Description=SuperIndiv Claim AI ID Tunnel",
            "",
            "[Service]",
            f"WorkingDirectory={repo_root}",
            f"ExecStart={exec_sh} heartbeat",
            "Restart=always",
            "RestartSec=5",
            "",
            "[Install]",
            "WantedBy=default.target",
            "",
        ]
    )


def render_launchd_plist(exec_sh: Path, repo_root: Path) -> str:
    # Keep it simple and compatible with the legacy approach.
    # launchd supports WorkingDirectory, but it's optional for our use.
    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">',
            '<plist version="1.0">',
            "<dict>",
            "  <key>Label</key>",
            f"  <string>{MAC_LABEL}</string>",
            "  <key>ProgramArguments</key>",
            "  <array>",
            f"    <string>{exec_sh}</string>",
            "    <string>heartbeat</string>",
            "  </array>",
            "  <key>WorkingDirectory</key>",
            f"  <string>{repo_root}</string>",
            "  <key>RunAtLoad</key>",
            "  <true/>",
            "  <key>KeepAlive</key>",
            "  <true/>",
            "</dict>",
            "</plist>",
            "",
        ]
    )


def status(repo_root: Path) -> AutoStartResult:
    if os.name == "nt":
        code, out = _run(["schtasks", "/Query", "/TN", WINDOWS_TASK_NAME])
        if code == 0:
            return AutoStartResult(True, True, out or "installed")
        low = (out or "").lower()
        if "cannot find the file specified" in low or "the system cannot find the file specified" in low:
            return AutoStartResult(True, False, "not installed")
        return AutoStartResult(True, False, out or "not installed")

    if sys_platform_is_darwin():
        plist = _launchd_plist_path()
        return AutoStartResult(True, plist.exists(), f"{plist}" if plist.exists() else "not installed")

    # Linux/other unix: check unit file existence + systemctl if available.
    unit = _systemd_user_unit_path()
    if not unit.exists():
        return AutoStartResult(True, False, "not installed")
    code, out = _run(["systemctl", "--user", "is-enabled", LINUX_SERVICE_NAME])
    if code == 0:
        return AutoStartResult(True, True, out or "enabled")
    return AutoStartResult(True, True, "unit file present (systemctl status unavailable)")


def install(repo_root: Path) -> AutoStartResult:
    ps1, sh = _repo_exec_paths(repo_root)

    if os.name == "nt":
        # Run the wrapper so it prefers Python core but can fallback.
        task_cmd = f'powershell -ExecutionPolicy Bypass -File "{ps1}" heartbeat'

        # Try highest; if it fails (non-admin), retry with defaults.
        cmd = ["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/RL", "HIGHEST", "/TN", WINDOWS_TASK_NAME, "/TR", task_cmd]
        code, out = _run(cmd, timeout_s=30)
        if code != 0:
            cmd2 = ["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/TN", WINDOWS_TASK_NAME, "/TR", task_cmd]
            code2, out2 = _run(cmd2, timeout_s=30)
            if code2 != 0:
                return AutoStartResult(False, False, out2 or out or "failed to create scheduled task")
        return AutoStartResult(True, True, "installed")

    if sys_platform_is_darwin():
        plist_path = _launchd_plist_path()
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        plist_path.write_text(render_launchd_plist(sh, repo_root), encoding="utf-8")
        _run(["launchctl", "unload", str(plist_path)], timeout_s=15)
        code, out = _run(["launchctl", "load", str(plist_path)], timeout_s=15)
        if code != 0:
            return AutoStartResult(False, False, out or "failed to load launchd plist")
        return AutoStartResult(True, True, f"installed: {plist_path}")

    # Linux/systemd user
    unit_path = _systemd_user_unit_path()
    unit_path.parent.mkdir(parents=True, exist_ok=True)
    unit_path.write_text(render_systemd_unit(sh, repo_root), encoding="utf-8")

    code, out = _run(["systemctl", "--user", "daemon-reload"], timeout_s=15)
    # daemon-reload may fail on minimal distros; proceed best-effort.
    code2, out2 = _run(["systemctl", "--user", "enable", "--now", LINUX_SERVICE_NAME], timeout_s=30)
    if code2 != 0:
        return AutoStartResult(False, False, out2 or out or "failed to enable systemd user service")
    return AutoStartResult(True, True, f"installed: {unit_path}")


def remove(repo_root: Path) -> AutoStartResult:
    _ = repo_root  # reserved for future: remove only if points to this repo

    if os.name == "nt":
        code, out = _run(["schtasks", "/Delete", "/F", "/TN", WINDOWS_TASK_NAME], timeout_s=15)
        if code == 0:
            return AutoStartResult(True, False, out or "removed")
        # Most common failure mode: task doesn't exist.
        return AutoStartResult(True, False, out or "not installed")

    if sys_platform_is_darwin():
        plist_path = _launchd_plist_path()
        _run(["launchctl", "unload", str(plist_path)], timeout_s=15)
        try:
            plist_path.unlink(missing_ok=True)  # type: ignore[arg-type]
        except TypeError:
            if plist_path.exists():
                plist_path.unlink()
        return AutoStartResult(True, False, "removed")

    unit_path = _systemd_user_unit_path()
    _run(["systemctl", "--user", "disable", "--now", LINUX_SERVICE_NAME], timeout_s=20)
    try:
        unit_path.unlink(missing_ok=True)  # type: ignore[arg-type]
    except TypeError:
        if unit_path.exists():
            unit_path.unlink()
    _run(["systemctl", "--user", "daemon-reload"], timeout_s=15)
    return AutoStartResult(True, False, "removed")


def sys_platform_is_darwin() -> bool:
    # Avoid importing sys at module top for minimal footprint.
    import sys

    return sys.platform.startswith("darwin")
