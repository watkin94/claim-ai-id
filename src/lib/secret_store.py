from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from lib.config import Paths


def dpapi_key_file(p: Paths) -> Path:
    return (p.config_dir / "api_key.dpapi").resolve()


def load_api_key(p: Paths) -> Optional[str]:
    """
    Load the API key from the best available source.
    - Windows: prefer DPAPI blob file
    - Other OSes: return None (use config.env plaintext)
    """
    if os.name != "nt":
        return None

    key_path = dpapi_key_file(p)
    if not key_path.exists():
        return None

    from lib.windows_dpapi import unprotect_from_base64

    try:
        b64 = key_path.read_text(encoding="utf-8").strip()
        if not b64:
            return None
        raw = unprotect_from_base64(b64)
        return raw.decode("utf-8")
    except Exception:
        return None


def save_api_key(p: Paths, api_key: str) -> None:
    """
    Save API key in Windows DPAPI store (CurrentUser). No-op on non-Windows.
    """
    if os.name != "nt":
        return

    from lib.windows_dpapi import protect_to_base64

    key_path = dpapi_key_file(p)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    b64 = protect_to_base64(api_key.encode("utf-8"))
    key_path.write_text(b64 + "\n", encoding="utf-8")


def redact_plaintext_key_in_config(config_env_path: Path) -> None:
    """
    Best-effort: replace SUPERINDIV_API_KEY=... with SUPERINDIV_API_KEY=
    """
    try:
        lines = config_env_path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return

    out = []
    replaced = False
    for line in lines:
        if line.startswith("SUPERINDIV_API_KEY="):
            out.append("SUPERINDIV_API_KEY=")
            replaced = True
        else:
            out.append(line)

    if not replaced:
        out.append("SUPERINDIV_API_KEY=")

    try:
        config_env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    except Exception:
        pass


def migrate_plaintext_key_to_dpapi_if_needed(p: Paths, config_env_path: Path, cfg: dict) -> None:
    """
    If config.env contains a plaintext key and DPAPI storage is not present,
    move it into DPAPI and redact plaintext.
    """
    if os.name != "nt":
        return

    plain = (cfg.get("SUPERINDIV_API_KEY") or "").strip()
    if not plain:
        return

    if dpapi_key_file(p).exists():
        # DPAPI already exists; prefer it and redact plaintext anyway.
        redact_plaintext_key_in_config(config_env_path)
        return

    save_api_key(p, plain)
    redact_plaintext_key_in_config(config_env_path)

