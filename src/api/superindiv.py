from __future__ import annotations

from datetime import datetime, timezone
from typing import Tuple

from lib.http import post_json


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def update_tunnel(platform_url: str, api_key: str, agent_slug: str, tunnel_url: str) -> Tuple[bool, str]:
    url = platform_url.rstrip("/") + "/api/agents/update-tunnel"
    payload = {"agent_slug": agent_slug, "tunnel_url": tunnel_url, "timestamp": _now_iso()}
    return post_json(url, api_key, payload, timeout_s=10)


def heartbeat(platform_url: str, api_key: str, agent_slug: str, tunnel_url: str) -> Tuple[bool, str]:
    url = platform_url.rstrip("/") + "/api/agents/heartbeat"
    payload = {"agent_slug": agent_slug, "tunnel_url": tunnel_url}
    return post_json(url, api_key, payload, timeout_s=10)

