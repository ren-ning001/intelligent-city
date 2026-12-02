#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

bash "$SCRIPT_DIR/start-backend.sh" &
BACKEND_PID=$!

# 等后端健康检查通过后再启动前端，避免首屏代理连接被拒绝。
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

bash "$SCRIPT_DIR/start-frontend.sh" &
FRONTEND_PID=$!

cleanup() {
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "ZYourRoad 开发服务正在启动："
echo "前端：http://127.0.0.1:5173"
echo "API 文档：http://127.0.0.1:8000/docs"

wait "$BACKEND_PID" "$FRONTEND_PID"
