#!/usr/bin/env bash
# Деплой на сервер. Запускается из GitHub Actions (по SSH или на self-hosted runner),
# но можно запустить и руками:  IMAGE=ghcr.io/<owner>/<repo>:latest ./deploy.sh
set -euo pipefail

: "${IMAGE:?нужна переменная IMAGE (например ghcr.io/owner/repo:latest)}"
DEPLOY_PATH="${DEPLOY_PATH:-/opt/nimbus-photos}"
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"

mkdir -p "$DEPLOY_PATH"
[ "$SRC_DIR" = "$(cd "$DEPLOY_PATH" && pwd)" ] || cp "$SRC_DIR/docker-compose.yml" "$DEPLOY_PATH/"
cd "$DEPLOY_PATH"

# При первом деплое секреты генерируются автоматически
if [ ! -f .env ]; then
  echo ">> .env не найден, генерирую новые секреты"
  rand() { head -c 64 /dev/urandom | od -An -tx1 | tr -d ' \n' | head -c "$1"; }
  cat > .env <<ENV
POSTGRES_PASSWORD=$(rand 32)
SECRET_KEY=$(rand 64)
TZ=Europe/Moscow
ENV
  chmod 600 .env
fi
sed -i '/^IMAGE=/d' .env
echo "IMAGE=$IMAGE" >> .env

if [ -n "${GHCR_TOKEN:-}" ]; then
  echo "$GHCR_TOKEN" | docker login ghcr.io -u "${GHCR_USER:-github}" --password-stdin
fi

docker network inspect web >/dev/null 2>&1 || docker network create web
docker compose pull app
[ -n "${GHCR_TOKEN:-}" ] && docker logout ghcr.io >/dev/null || true
docker compose up -d --no-build --remove-orphans
docker image prune -f >/dev/null

echo ">> Ожидание healthcheck..."
for _ in $(seq 1 30); do
  status="$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q app)" 2>/dev/null || echo unknown)"
  [ "$status" = "healthy" ] && { docker compose ps; echo ">> Готово"; exit 0; }
  sleep 2
done
docker compose logs --tail 50 app
echo ">> Приложение не стало healthy" >&2
exit 1
