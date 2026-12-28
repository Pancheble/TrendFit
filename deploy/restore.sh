#!/bin/bash
# 백업으로 되돌린다: restore.sh <파일 이름>. 새 DB에 다 넣은 뒤에 갈아 끼운다.
# 원래 DB는 이름만 바꿔 남긴다. 확인한 뒤 사람이 지운다.
. "$(dirname "$0")/env.sh"
name=$(basename "${1:?백업 파일 이름을 주세요}")
file=$BACKUP_DIR/$name
if [ ! -f "$file" ]; then
  mkdir -p "$BACKUP_DIR"
  aws s3 cp --only-show-errors "s3://$BACKUP_BUCKET/$name" "$file"
fi
old=trendfit_$(date -u +%Y%m%d%H%M%S)
db() { docker compose exec -T db "$@"; }

db dropdb -U trendfit --if-exists restoring
db createdb -U trendfit restoring
db pg_restore -U trendfit --exit-on-error -d restoring <"$file"
docker compose stop web server batch worker
db psql -U trendfit -d postgres -v ON_ERROR_STOP=1 \
  -c "ALTER DATABASE trendfit RENAME TO $old" \
  -c "ALTER DATABASE restoring RENAME TO trendfit"
docker compose run --rm --no-deps server alembic upgrade head
docker compose up -d --no-build --wait
echo "되돌렸어요. 원래 DB는 $old에 있어요"
