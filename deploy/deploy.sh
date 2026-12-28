#!/bin/bash
# 지금 체크아웃한 커밋을 띄운다: deploy.sh [rollback]
# rollback은 DB를 건드리지 않는다. 옛 버전은 새 DB 변경을 몰라서 alembic이 실패하기 때문이다.
# 출력은 공개 저장소의 Actions 로그에 나온다. 자세한 것은 LOG에만 남기고 say만 내보낸다.
. "$(dirname "$0")/env.sh"
mode=${1:-deploy}
LOG=${LOG:-/var/log/trendfit-deploy.log}
exec 3>&1 >>"$LOG" 2>&1
say() { echo "$*" | tee /dev/fd/3; }
trap 'say "실패했어요($step). 자세한 것은 서버의 $LOG"' ERR

up() { docker compose up -d --no-build --remove-orphans --wait --wait-timeout 240; }

# 새것을 옆에 하나 더 띄워 확인한 뒤 옛것을 끈다. 새것이 뜨지 않으면 새것만 지운다
roll() {
  local old new
  old=$(docker compose ps -q "$1")
  if [ -z "$old" ]; then return 0; fi # 처음이면 up이 띄운다
  if docker compose up -d --no-build --no-deps --no-recreate \
    --scale "$1=$(($(wc -w <<<"$old") + 1))" --wait --wait-timeout 120 "$1"; then
    sleep 3 # nginx가 새 주소를 알 때까지 둘 다 둔다
    # shellcheck disable=SC2086
    docker stop $old && docker rm $old
  else
    docker compose logs --tail 100 "$1"
    new=$(docker compose ps -aq "$1" | grep -vxF "$old")
    # shellcheck disable=SC2086
    docker rm -f $new
    return 1
  fi
}

step="이미지 받기"
running=$(docker compose ps -q server | head -n 1)
prev=""
if [ -n "$running" ]; then
  prev=$(docker inspect -f '{{.Config.Image}}' "$running")
  prev=${prev##*:server-}
fi
if [[ $IMAGE == *.amazonaws.com/* ]]; then
  aws ecr get-login-password | docker login --username AWS --password-stdin "${IMAGE%%/*}"
fi
docker compose pull -q --policy missing

if [ "$mode" != rollback ]; then
  step="DB 준비"
  docker compose up -d --no-build --wait db
  if [ -n "$prev" ]; then
    step="백업"
    ./backup.sh
  fi
  step="DB 변경. 전 버전이 계속 돌아요"
  docker compose run --rm --no-deps server sh -c "alembic upgrade head && python -m app.seed"
fi

step="새 버전 띄우기"
if ! { roll server && roll web && up; }; then
  docker compose logs --tail 100 server web
  if [ -n "$prev" ] && [ "$prev" != "$VERSION" ]; then
    git checkout -q "$prev"
    SEARCH_VERSION=$(git rev-parse HEAD:search)
    export VERSION=$prev SEARCH_VERSION
    roll server && up
    say "새 버전이 뜨지 않아 $prev로 되돌렸어요. 자세한 것은 서버의 $LOG"
  else
    say "새 버전이 뜨지 않았어요. 자세한 것은 서버의 $LOG"
  fi
  exit 1
fi
if [ -n "${PARAM_PATH:-}" ]; then
  docker image prune -af --filter until=168h || true
fi
say "떴어요: $VERSION (전 버전: ${prev:-없음})"
