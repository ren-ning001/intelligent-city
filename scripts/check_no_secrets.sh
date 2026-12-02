#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

status=0

if [ -f .env ]; then
  echo "找到本地 .env"
  if [ "$(stat -f '%Lp' .env 2>/dev/null || stat -c '%a' .env 2>/dev/null)" != "600" ]; then
    echo "提示：建议执行 chmod 600 .env"
  fi
else
  echo "没有找到 .env；如果只是使用规划器，这是正常的。"
fi

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "当前目录不是 Git 仓库；网页上传或压缩包上传时必须手动排除 .env。"
  exit "$status"
fi

if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo "错误：.env 已被 Git 跟踪。请执行 git rm --cached .env，并立即轮换密钥。"
  status=1
else
  echo "通过：.env 未被 Git 跟踪。"
fi

if git diff --cached --name-only | grep -qx '.env'; then
  echo "错误：.env 已进入暂存区。请执行 git restore --staged .env。"
  status=1
fi

if git grep -lE 'sk-[A-Za-z0-9_-]{20,}' -- . ':!.env' ':!.env.example' >/dev/null 2>&1; then
  echo "警告：已跟踪文件中出现疑似 API Key，请人工检查。"
  status=1
fi

if [ "$status" -eq 0 ]; then
  echo "密钥文件检查通过。"
fi
exit "$status"
