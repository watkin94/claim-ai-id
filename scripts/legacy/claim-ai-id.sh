#!/usr/bin/env bash
set -euo pipefail

CMD="${1:-status}"

# Parse flags (kept minimal; legacy is a fallback).
NO_AUTOSTART=0
for a in "$@"; do
  case "$a" in
    --no-autostart|--no_autostart) NO_AUTOSTART=1 ;;
  esac
done

# Compatibility alias: `tunnel <cmd>` maps to core commands.
if [ "$CMD" = "tunnel" ]; then
  CMD="${2:-status}"
fi

CONFIG_DIR="$HOME/.superindiv/claim-ai-id"
CONFIG_FILE="$CONFIG_DIR/config.env"
STATE_FILE="$CONFIG_DIR/state.env"
LOG_DIR="$CONFIG_DIR/logs"
LOG_FILE="$LOG_DIR/tunnel.log"
PID_FILE="$CONFIG_DIR/tunnel.pid"
BIN_DIR="$CONFIG_DIR/bin"

SUPERINDIV_PLATFORM_URL_DEFAULT="https://api.superindiv.com"
GATEWAY_URL_DEFAULT="http://127.0.0.1:18789"

ensure_config() {
  mkdir -p "$CONFIG_DIR" "$LOG_DIR" "$BIN_DIR"
  if [ ! -f "$CONFIG_FILE" ]; then
    cat > "$CONFIG_FILE" <<EOF
SUPERINDIV_API_KEY=
SUPERINDIV_AGENT_SLUG=
SUPERINDIV_PLATFORM_URL=$SUPERINDIV_PLATFORM_URL_DEFAULT
GATEWAY_URL=$GATEWAY_URL_DEFAULT
EOF
    echo "Missing config. Please set SUPERINDIV_API_KEY and SUPERINDIV_AGENT_SLUG in:"
    echo "  $CONFIG_FILE"
    exit 1
  fi

  # shellcheck disable=SC1090
  source "$CONFIG_FILE"

  SUPERINDIV_PLATFORM_URL="${SUPERINDIV_PLATFORM_URL:-$SUPERINDIV_PLATFORM_URL_DEFAULT}"
  GATEWAY_URL="${GATEWAY_URL:-$GATEWAY_URL_DEFAULT}"

  if [ -z "${SUPERINDIV_API_KEY:-}" ] || [ -z "${SUPERINDIV_AGENT_SLUG:-}" ]; then
    echo "Missing SUPERINDIV_API_KEY or SUPERINDIV_AGENT_SLUG in $CONFIG_FILE"
    exit 1
  fi
}

ensure_cloudflared() {
  if ! command -v curl >/dev/null 2>&1; then
    echo "Missing dependency: curl"
    exit 1
  fi

  if command -v cloudflared >/dev/null 2>&1; then
    CLOUDFLARED_BIN="$(command -v cloudflared)"
    return 0
  fi

  local os arch url bin_path
  os="$(uname -s)"
  arch="$(uname -m)"

  case "$arch" in
    x86_64|amd64) arch="amd64" ;;
    arm64|aarch64) arch="arm64" ;;
    *) arch="amd64" ;;
  esac

  case "$os" in
    Linux) url="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$arch" ;;
    Darwin) url="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-$arch" ;;
    *) echo "Unsupported OS: $os"; exit 1 ;;
  esac

  bin_path="$BIN_DIR/cloudflared"
  echo "Downloading cloudflared..."
  curl -fsSL "$url" -o "$bin_path"
  chmod +x "$bin_path"
  CLOUDFLARED_BIN="$bin_path"
}

check_gateway() {
  echo "Checking OpenClaw Gateway: $GATEWAY_URL"
  if ! curl -fsS --max-time 2 "$GATEWAY_URL" >/dev/null 2>&1; then
    echo "Please start your OpenClaw Gateway first."
    exit 1
  fi
}

write_state() {
  local url pid
  url="${1:-}"
  pid="${2:-}"
  cat > "$STATE_FILE" <<EOF
TUNNEL_URL=$url
TUNNEL_PID=$pid
TUNNEL_UPDATED_AT=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
EOF
}

read_state() {
  if [ -f "$STATE_FILE" ]; then
    # shellcheck disable=SC1090
    source "$STATE_FILE"
  fi
}

start_tunnel() {
  check_gateway
  ensure_cloudflared

  echo "Starting Cloudflare Quick Tunnel..."
  : > "$LOG_FILE"
  nohup "$CLOUDFLARED_BIN" tunnel --url "$GATEWAY_URL" --no-autoupdate --logfile "$LOG_FILE" --loglevel info >/dev/null 2>&1 &
  local pid=$!
  echo "$pid" > "$PID_FILE"

  local url=""
  local deadline=$((SECONDS + 25))
  while [ $SECONDS -lt $deadline ]; do
    url="$(grep -oE 'https://[^ ]+\\.trycloudflare\\.com' "$LOG_FILE" | head -n1 || true)"
    if [ -n "$url" ]; then
      break
    fi
    sleep 1
  done

  if [ -z "$url" ]; then
    echo "Failed to obtain tunnel URL."
    return 1
  fi

  write_state "$url" "$pid"
  echo "Updating SuperIndiv with tunnel URL..."
  post_update "$url"
  return 0
}

stop_tunnel() {
  if [ -f "$PID_FILE" ]; then
    local pid
    pid="$(cat "$PID_FILE" || true)"
    if [ -n "$pid" ] && kill -0 "$pid" >/dev/null 2>&1; then
      kill "$pid" >/dev/null 2>&1 || true
    fi
    rm -f "$PID_FILE"
  fi
}

post_update() {
  local url="${1:-}"
  if [ -z "$url" ]; then
    return 1
  fi
  curl -fsS -X POST "$SUPERINDIV_PLATFORM_URL/api/agents/update-tunnel" \
    -H "Authorization: Bearer $SUPERINDIV_API_KEY" \
    -H "Content-Type: application/json" \
    -d "{\"agent_slug\":\"$SUPERINDIV_AGENT_SLUG\",\"tunnel_url\":\"$url\",\"timestamp\":\"$(date -u +"%Y-%m-%dT%H:%M:%SZ")\"}" >/dev/null
}

post_heartbeat() {
  local url="${1:-}"
  curl -fsS -X POST "$SUPERINDIV_PLATFORM_URL/api/agents/heartbeat" \
    -H "Authorization: Bearer $SUPERINDIV_API_KEY" \
    -H "Content-Type: application/json" \
    -d "{\"agent_slug\":\"$SUPERINDIV_AGENT_SLUG\",\"tunnel_url\":\"$url\"}" >/dev/null
}

setup_autostart() {
  local os
  os="$(uname -s)"
  local script_path
  # Prefer wrapper entrypoint so Python core can be used if installed later.
  script_path="$(cd "$(dirname "$0")/.." && pwd)/claim-ai-id.sh"

  if [ "$os" = "Linux" ]; then
    mkdir -p "$HOME/.config/systemd/user"
    cat > "$HOME/.config/systemd/user/claim-ai-id.service" <<EOF
[Unit]
Description=SuperIndiv Claim AI ID Tunnel

[Service]
ExecStart=$script_path heartbeat
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload || true
    systemctl --user enable --now claim-ai-id.service || true
    return 0
  fi

  if [ "$os" = "Darwin" ]; then
    cat > "$HOME/Library/LaunchAgents/com.superindiv.claim-ai-id.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.superindiv.claim-ai-id</string>
  <key>ProgramArguments</key>
  <array>
    <string>$script_path</string>
    <string>heartbeat</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
</dict>
</plist>
EOF
    launchctl unload "$HOME/Library/LaunchAgents/com.superindiv.claim-ai-id.plist" >/dev/null 2>&1 || true
    launchctl load "$HOME/Library/LaunchAgents/com.superindiv.claim-ai-id.plist" || true
  fi
}

autostart_status() {
  local os
  os="$(uname -s)"

  if [ "$os" = "Linux" ]; then
    if [ -f "$HOME/.config/systemd/user/claim-ai-id.service" ]; then
      echo "installed"
    else
      echo "not installed"
    fi
    return 0
  fi

  if [ "$os" = "Darwin" ]; then
    if [ -f "$HOME/Library/LaunchAgents/com.superindiv.claim-ai-id.plist" ]; then
      echo "installed"
    else
      echo "not installed"
    fi
    return 0
  fi
}

autostart_remove() {
  local os
  os="$(uname -s)"

  if [ "$os" = "Linux" ]; then
    systemctl --user disable --now claim-ai-id.service >/dev/null 2>&1 || true
    rm -f "$HOME/.config/systemd/user/claim-ai-id.service"
    systemctl --user daemon-reload >/dev/null 2>&1 || true
    echo "removed"
    return 0
  fi

  if [ "$os" = "Darwin" ]; then
    launchctl unload "$HOME/Library/LaunchAgents/com.superindiv.claim-ai-id.plist" >/dev/null 2>&1 || true
    rm -f "$HOME/Library/LaunchAgents/com.superindiv.claim-ai-id.plist"
    echo "removed"
    return 0
  fi
}

status() {
  read_state
  local pid="${TUNNEL_PID:-}"
  if [ -n "$pid" ] && kill -0 "$pid" >/dev/null 2>&1; then
    echo "online: ${TUNNEL_URL:-unknown}"
  else
    echo "offline"
  fi
}

doctor() {
  ensure_config
  echo "SuperIndiv agent_slug: $SUPERINDIV_AGENT_SLUG"
  echo "SuperIndiv platform_url: $SUPERINDIV_PLATFORM_URL"
  echo "Gateway url: $GATEWAY_URL"
  check_gateway
  ensure_cloudflared
  echo "cloudflared: $CLOUDFLARED_BIN"
  status
}

heartbeat_loop() {
  ensure_config
  while true; do
    read_state
    local pid="${TUNNEL_PID:-}"
    local url="${TUNNEL_URL:-}"
    if [ -z "$pid" ] || ! kill -0 "$pid" >/dev/null 2>&1; then
      start_tunnel || true
    fi
    read_state
    post_heartbeat "${TUNNEL_URL:-}" || echo "Warning: heartbeat failed"
    sleep 30
  done
}

case "$CMD" in
  start)
    ensure_config
    start_tunnel
    if [ "$NO_AUTOSTART" -eq 0 ]; then
      setup_autostart
    fi
    ;;
  autostart)
    ACTION="${2:-status}"
    case "$ACTION" in
      status) autostart_status ;;
      install) setup_autostart; autostart_status ;;
      remove) autostart_remove ;;
      *) echo "Usage: autostart [status|install|remove]"; exit 1 ;;
    esac
    ;;
  doctor)
    doctor
    ;;
  status)
    status
    ;;
  restart)
    stop_tunnel
    ensure_config
    start_tunnel
    if [ "$NO_AUTOSTART" -eq 0 ]; then
      setup_autostart
    fi
    ;;
  stop)
    stop_tunnel
    ;;
  heartbeat)
    heartbeat_loop
    ;;
  *)
    echo "unknown command"
    exit 1
    ;;
esac
