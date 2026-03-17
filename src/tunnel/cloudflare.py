from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Optional, Tuple


TRY_CLOUDFLARE_RE = re.compile(r"(https://[^ \r\n]+\.trycloudflare\.com)")


def find_cloudflared(bin_dir: Path) -> Optional[Path]:
    """
    Locate cloudflared without downloading. Checks PATH first, then bin_dir.
    """
    existing = shutil.which("cloudflared")
    if existing:
        return Path(existing)

    candidate = (bin_dir / ("cloudflared.exe" if os.name == "nt" else "cloudflared")).resolve()
    if candidate.exists():
        return candidate
    return None


def _arch_tag() -> str:
    # Best-effort mapping compatible with cloudflared naming.
    m = (os.uname().machine if hasattr(os, "uname") else "").lower()
    if "aarch64" in m or "arm64" in m:
        return "arm64"
    return "amd64"


def _os_tag() -> str:
    if os.name == "nt":
        return "windows"
    p = sys.platform
    if p.startswith("linux"):
        return "linux"
    if p.startswith("darwin"):
        return "darwin"
    return "linux"


def ensure_cloudflared(bin_dir: Path) -> Path:
    """
    Return a path to cloudflared, downloading to bin_dir if missing.
    """
    existing = find_cloudflared(bin_dir)
    if existing:
        return existing

    bin_dir.mkdir(parents=True, exist_ok=True)

    os_tag = _os_tag()
    arch = _arch_tag()
    if os_tag == "windows":
        filename = "cloudflared.exe"
        url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
    else:
        filename = "cloudflared"
        url = f"https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-{os_tag}-{arch}"

    target = (bin_dir / filename).resolve()
    if target.exists():
        return target

    print("Downloading cloudflared...")
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = resp.read()
    target.write_bytes(data)

    if os_tag != "windows":
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    return target


def start_quick_tunnel(
    cloudflared: Path,
    gateway_url: str,
    log_file: Path,
) -> subprocess.Popen:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        log_file.write_text("", encoding="utf-8")
    except Exception:
        pass

    args = [
        str(cloudflared),
        "tunnel",
        "--url",
        gateway_url,
        "--no-autoupdate",
        "--logfile",
        str(log_file),
        "--loglevel",
        "info",
    ]

    if os.name == "nt":
        # Avoid opening a console window.
        creationflags = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
        return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=creationflags)

    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def extract_tunnel_url(log_file: Path, timeout_s: float = 25.0) -> Optional[str]:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if log_file.exists():
            try:
                text = log_file.read_text(encoding="utf-8", errors="replace")
            except Exception:
                text = ""
            m = TRY_CLOUDFLARE_RE.search(text)
            if m:
                return m.group(1)
        time.sleep(1)
    return None


def stop_process(pid: int) -> None:
    if pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
        return
    try:
        os.kill(pid, 15)
    except Exception:
        pass


def is_process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # Best-effort: tasklist output contains pid.
        try:
            cp = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True, timeout=3)
            return str(pid) in cp.stdout
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False
