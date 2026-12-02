#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON_BIN="${PYTHON:-python3}"
if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "需要 Python 3.12 或更高版本；当前为 $("$PYTHON_BIN" -V 2>&1)。" >&2
  echo "也可以按 README 使用 Conda：conda env create -f environment.yml" >&2
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  "$PYTHON_BIN" -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt

if ! command -v npm >/dev/null 2>&1; then
  echo "未找到 npm，请先安装 Node.js 20.19 或更高版本。" >&2
  exit 1
fi
(cd frontend && npm install)

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "已生成 .env，请编辑并填入 DeepSeek API 密钥后再启动 Agent。" >&2
fi

echo "依赖准备完成。"
echo "启动前端和后端：bash scripts/start-dev.sh"
