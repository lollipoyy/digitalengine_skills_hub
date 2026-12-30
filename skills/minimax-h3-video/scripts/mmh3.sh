#!/usr/bin/env bash
# MiniMax H3 视频 V2 CLI 包装器：找到可用的 Python 3.9+ 后转交给 mmh3.py。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

pick_python() {
  local candidate
  for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
        if [ "$candidate" = "py" ]; then
          echo "py -3"
        else
          echo "$candidate"
        fi
        return 0
      fi
    fi
  done
  return 1
}

PY_CMD="$(pick_python)" || {
  echo '{"ok": false, "error": "未找到 Python 3.9+，请安装 Python 或直接用绝对路径运行 python scripts/mmh3.py"}' >&2
  exit 127
}

exec $PY_CMD "$SCRIPT_DIR/mmh3.py" "$@"
