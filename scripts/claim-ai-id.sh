#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"

if [ "$#" -eq 0 ]; then
  set -- status
fi

if command -v python3 >/dev/null 2>&1; then
  PYTHONUTF8=1 PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 exec python3 "$ROOT/src/claim_ai_id.py" "$@"
fi
if command -v python >/dev/null 2>&1; then
  PYTHONUTF8=1 PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 exec python "$ROOT/src/claim_ai_id.py" "$@"
fi

# Fallback (no Python): run legacy implementation.
echo "Info: Python not found. Falling back to legacy shell implementation (scripts/legacy/claim-ai-id.sh)." >&2
exec "$DIR/legacy/claim-ai-id.sh" "$@"
