# 다른 스크립트가 불러 쓴다. 비밀 값은 파일로 남기지 않고 이 셸의 환경 변수에만 둔다.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
set -a
# 서버에서는 aws.yaml이 만든 파일이고, smoke.sh는 임시 파일을 준다
# shellcheck source=/dev/null
. "${TRENDFIT_ENV:-/etc/trendfit.env}"
VERSION=$(git rev-parse HEAD)
SEARCH_VERSION=$(git rev-parse HEAD:search)
if [ -n "${PARAM_PATH:-}" ]; then
  params=$(aws ssm get-parameters-by-path --path "$PARAM_PATH" --with-decryption \
    --query 'Parameters[].[Name,Value]' --output text)
  while IFS=$'\t' read -r name value; do
    if [ -n "$name" ]; then declare "${name##*/}=$value"; fi
  done <<<"$params"
  unset params name value
fi
set +a
