#!/bin/bash
# DB를 파일 하나로 백업한다. 매일 한 번(aws.yaml의 타이머)과 배포 직전에 돈다.
. "$(dirname "$0")/env.sh"
umask 077
mkdir -p "$BACKUP_DIR"
file=$BACKUP_DIR/trendfit-$(date -u +%Y%m%dT%H%M%SZ).dump
docker compose exec -T db pg_dump -U trendfit -Fc trendfit >"$file.part"
mv "$file.part" "$file"
if [ -n "${BACKUP_BUCKET:-}" ]; then
  aws s3 cp --only-show-errors "$file" "s3://$BACKUP_BUCKET/"
fi
# 서버에는 이틀 치만 둔다. S3에는 7일 치가 남는다(aws.yaml)
find "$BACKUP_DIR" -name 'trendfit-*.dump*' -mtime +1 -delete
echo "$file"
