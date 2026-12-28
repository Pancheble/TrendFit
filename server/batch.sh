#!/bin/sh
# 정해진 시간마다 도는 배치 목록. 로컬(compose.yaml)과 배포(deploy/compose.yaml)가 같이 쓴다.
# ponytail: 서버가 한 대라 반복문으로 충분하다. Fargate로 옮기면 EventBridge 스케줄로 바꾼다
every() { # 간격(초) 모듈 [실패했을 때의 간격]
  while true; do
    if python -m "$2"; then sleep "$1"; else sleep "${3:-$1}"; fi
  done &
}

every 3600 app.catalog.tagging
every 3600 app.reco.ranking
every 600 app.reco.home
every 3600 app.tryon.cleanup
every 60 app.order.sweep
every 86400 app.trend.batch
every 60 app.search.index 5
wait
