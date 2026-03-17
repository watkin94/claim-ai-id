from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Tuple


def get(url: str, timeout_s: float) -> Tuple[bool, str]:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            _ = resp.read(1)
        return True, ""
    except Exception as exc:
        return False, str(exc)


def post_json(url: str, bearer_token: str, payload: Dict[str, Any], timeout_s: float) -> Tuple[bool, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Authorization", f"Bearer {bearer_token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            _ = resp.read()
        return True, ""
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return False, f"HTTP {exc.code} {exc.reason} {body}".strip()
    except Exception as exc:
        return False, str(exc)

