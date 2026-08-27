#!/usr/bin/env bash
set -euo pipefail

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "需要先安装 Docker Engine 与 Docker Compose。" >&2
  exit 1
fi

read -r -s -p "设置 autobrr_Diversion 管理员密码: " admin_password
echo
if [[ -z "$admin_password" ]]; then
  echo "管理员密码不能为空。" >&2
  exit 1
fi

session_secret="$(docker run --rm python:3.13-slim python -c 'import secrets; print(secrets.token_hex(32))')"
fernet_key="$(docker run --rm python:3.13-slim python -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"

umask 077
printf 'ADMIN_PASSWORD=%s\nSESSION_SECRET=%s\nFERNET_KEY=%s\n' \
  "$admin_password" "$session_secret" "$fernet_key" > .env

docker compose up -d --build
echo "安装完成：打开 http://服务器IP:50000 登录。"
