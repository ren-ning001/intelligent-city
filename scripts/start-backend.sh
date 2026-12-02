#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

if [[ ! -f .env ]]; then
  echo "警告：未找到 .env。OSM 和路线规划仍可用，但 Agent 需要 DeepSeek API 密钥。" >&2
fi

if [[ -n "${ZYOURROAD_PYTHON:-}" ]]; then
  exec "$ZYOURROAD_PYTHON" -m uvicorn backend.app.main:app \
    --host 127.0.0.1 --port 8000 --reload
fi

if command -v conda >/dev/null 2>&1 \
  && conda env list | awk '{print $1}' | grep -qx "zyourroad"; then
  exec conda run --no-capture-output -n zyourroad \
    python -m uvicorn backend.app.main:app \
    --host 127.0.0.1 --port 8000 --reload
fi

if [[ -x .venv/bin/python ]]; then
  exec .venv/bin/python -m uvicorn backend.app.main:app \
    --host 127.0.0.1 --port 8000 --reload
fi

exec python3 -m uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000 --reload
