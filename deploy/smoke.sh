#!/bin/bash
# 커밋한 것을 배포할 때와 같은 스크립트로 이 컴퓨터에 띄워 확인하고 지운다. CI가 부른다.
# 포트와 이름은 SMOKE_PORT, SMOKE_NAME으로 바꾼다. SMOKE_KEEP=1이면 지우지 않는다.
set -euo pipefail
cd "$(dirname "$0")"
port=${SMOKE_PORT:-5243}
work=$(mktemp -d)
export TRENDFIT_ENV=$work/env LOG=$work/log
key=$(openssl rand -hex 16)
cat >"$TRENDFIT_ENV" <<ENV
COMPOSE_PROJECT_NAME=${SMOKE_NAME:-trendfit-smoke}
IMAGE=${IMAGE:-trendfit}
HTTP_PORT=127.0.0.1:$port
BACKUP_DIR=$work/backups
ORIGIN_KEY=$key
POSTGRES_PASSWORD=$(openssl rand -hex 16)
PHOTO_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
ENV

finish() {
  code=$?
  if [ $code != 0 ]; then tail -n 150 "$LOG" || true; fi
  if [ -z "${SMOKE_KEEP:-}" ]; then
    (. ./env.sh && docker compose down -v --timeout 5) >/dev/null 2>&1 || true
    rm -rf "$work"
  else
    echo "남겨 둠: TRENDFIT_ENV=$TRENDFIT_ENV LOG=$LOG"
  fi
}
trap finish EXIT

(. ./env.sh && docker compose build -q)
./deploy.sh
# 배포는 상품을 넣지 않는다. 시험할 가상 상품은 여기서만 넣는다
(. ./env.sh && docker compose exec -T server python -m app.seed) >>"$LOG" 2>&1
python3 smoke.py "http://127.0.0.1:$port" "$key"
# 다시 배포하는 동안 끊기지 않는다
while sleep 0.1; do
  curl -s -o /dev/null -m 5 -w '%{http_code}\n' -H "X-Origin-Key: $key" "http://127.0.0.1:$port/api/products"
done >"$work/codes" &
probe=$!
./deploy.sh
kill $probe
wait $probe 2>/dev/null || true
echo "다시 배포하는 동안의 응답: $(sort "$work/codes" | uniq -c | xargs)"
if grep -qv 200 "$work/codes"; then exit 1; fi
# 백업으로 되돌리고, 컨테이너를 모두 지웠다가 다시 띄워도 자료가 남는다
file=$(./backup.sh)
./restore.sh "$file" >>"$LOG" 2>&1
(. ./env.sh && docker compose down --timeout 5) >>"$LOG" 2>&1
./deploy.sh
python3 smoke.py "http://127.0.0.1:$port" "$key" again
