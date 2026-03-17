from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple


@dataclass
class Paths:
    config_dir: Path
    config_env: Path
    state_env: Path
    pid_file: Path
    log_dir: Path
    log_file: Path
    bin_dir: Path


def default_config_dir() -> Path:
    if os.name == "nt":
        home = Path(os.environ.get("USERPROFILE", str(Path.home())))
        return home / ".superindiv" / "claim-ai-id"
    return Path.home() / ".superindiv" / "claim-ai-id"


def paths(config_dir: Optional[Path] = None) -> Paths:
    d = (config_dir or default_config_dir()).resolve()
    return Paths(
        config_dir=d,
        config_env=d / "config.env",
        state_env=d / "state.env",
        pid_file=d / "tunnel.pid",
        log_dir=d / "logs",
        log_file=d / "logs" / "tunnel.log",
        bin_dir=d / "bin",
    )


def ensure_dirs(p: Paths) -> None:
    p.config_dir.mkdir(parents=True, exist_ok=True)
    p.log_dir.mkdir(parents=True, exist_ok=True)
    p.bin_dir.mkdir(parents=True, exist_ok=True)
    _best_effort_harden_dir(p.config_dir)


def _best_effort_harden_dir(dir_path: Path) -> None:
    # On POSIX, keep config material private by default.
    if os.name == "nt":
        return
    try:
        os.chmod(dir_path, 0o700)
    except Exception:
        pass


def _best_effort_harden_file(file_path: Path) -> None:
    # On POSIX, config/state files should not be group/world-readable.
    if os.name == "nt":
        return
    try:
        os.chmod(file_path, 0o600)
    except Exception:
        pass


def write_config_template(p: Paths, platform_url: str, gateway_url: str) -> None:
    ensure_dirs(p)
    if p.config_env.exists():
        return
    p.config_env.write_text(
        "\n".join(
            [
                "SUPERINDIV_API_KEY=",
                "SUPERINDIV_AGENT_SLUG=",
                f"SUPERINDIV_PLATFORM_URL={platform_url}",
                f"GATEWAY_URL={gateway_url}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _best_effort_harden_file(p.config_env)


_ENV_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


def parse_env(text: str) -> Dict[str, str]:
    env: Dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _ENV_LINE_RE.match(line)
        if not m:
            continue
        k = m.group(1)
        v = m.group(2).strip()
        env[k] = v
    return env


def read_env_file(path: Path) -> Dict[str, str]:
    return parse_env(path.read_text(encoding="utf-8"))


def load_config(p: Paths, platform_url_default: str, gateway_url_default: str) -> Tuple[Dict[str, str], Optional[str]]:
    """
    Returns (config, error_message).
    If config.env missing, it will be created and an error message is returned for the user.
    """
    write_config_template(p, platform_url_default, gateway_url_default)
    if not p.config_env.exists():
        return {}, f"Missing config: {p.config_env}"

    cfg = read_env_file(p.config_env)
    _best_effort_harden_file(p.config_env)
    cfg.setdefault("SUPERINDIV_PLATFORM_URL", platform_url_default)
    cfg.setdefault("GATEWAY_URL", gateway_url_default)

    # Windows: migrate plaintext API key to DPAPI and then prefer DPAPI.
    if os.name == "nt":
        try:
            from lib.secret_store import load_api_key, migrate_plaintext_key_to_dpapi_if_needed

            migrate_plaintext_key_to_dpapi_if_needed(p, p.config_env, cfg)
            dpapi_key = load_api_key(p)
            if dpapi_key:
                cfg["SUPERINDIV_API_KEY"] = dpapi_key
        except Exception:
            # Do not block config load if secret store fails; user can still use plaintext.
            pass

    if not cfg.get("SUPERINDIV_API_KEY") or not cfg.get("SUPERINDIV_AGENT_SLUG"):
        return cfg, f"Missing SUPERINDIV_API_KEY or SUPERINDIV_AGENT_SLUG in {p.config_env}"

    return cfg, None


def write_state(p: Paths, tunnel_url: str, tunnel_pid: int, updated_at_iso: str) -> None:
    ensure_dirs(p)
    p.state_env.write_text(
        "\n".join(
            [
                f"TUNNEL_URL={tunnel_url}",
                f"TUNNEL_PID={tunnel_pid}",
                f"TUNNEL_UPDATED_AT={updated_at_iso}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _best_effort_harden_file(p.state_env)


def read_state(p: Paths) -> Dict[str, str]:
    if not p.state_env.exists():
        return {}
    return read_env_file(p.state_env)
