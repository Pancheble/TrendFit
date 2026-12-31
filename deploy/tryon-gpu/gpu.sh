#!/usr/bin/env bash
# 서울 리전 AWS CloudShell에서 돌린다. 켜는 것은 start 하나뿐이고, 켜기 전에 묻는다.
#
#   bash gpu.sh check    켤 수 있는지만 본다. 돈이 들지 않는다
#   bash gpu.sh start    서버를 켜고 먼저 볼 것을 만든다
#   bash gpu.sh status   어디까지 됐는지와 지금까지의 비용
#   bash gpu.sh result   지금까지의 결과를 zip으로 받는다
#   bash gpu.sh go       보고 괜찮으면 나머지를 만든다. 그 전에 jobs.json에서 뺄 수 있다
#   bash gpu.sh stop     결과를 받고 전부 지운다
set -euo pipefail
cd "$(dirname "$0")"

STACK=trendfit-tryon-lab
TYPE=g6.2xlarge
CORES=8
PRICE=1.202   # 시간당 달러. AWS 공개 가격표(2026-12-28)
MINUTES=160   # 서버가 스스로 꺼지기까지. stack.yaml이 이보다 긴 값을 받지 않는다
KILL=180      # 스스로 못 꺼졌을 때 AWS 예약이 지우기까지. 켜는 명령부터 센다
OUT=/tmp/tryon-result # CloudShell의 홈은 1GB라 사진과 zip이 함께 안 들어간다
WAIT=30       # 첫 장을 만들고 go를 기다리는 분
export AWS_REGION=ap-northeast-2 AWS_DEFAULT_REGION=ap-northeast-2 AWS_PAGER=""

die() { echo "멈춤: $*" >&2; exit 1; }
dollars() { awk -v m="$1" -v p="$PRICE" 'BEGIN { printf "%.2f", m * p / 60 }'; }
output() {
  aws cloudformation describe-stacks --stack-name "$STACK" --output text \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" 2>/dev/null
}
stack_status() {
  aws cloudformation describe-stacks --stack-name "$STACK" --output text \
    --query 'Stacks[0].StackStatus' 2>/dev/null || echo 없음
}
bucket() {
  local name
  name=$(output Bucket) || true
  [[ -n "$name" && "$name" != None ]] || die "켜 둔 것이 없다"
  echo "$name"
}

check() {
  local quota used zones size
  quota=$(aws service-quotas get-service-quota --service-code ec2 --quota-code L-DB2E81BA \
    --query Quota.Value --output text)
  echo "GPU 한도: ${quota%.*} vCPU (필요한 것 $CORES)"
  awk -v q="$quota" -v n="$CORES" 'BEGIN { exit !(q >= n) }' ||
    die "GPU 한도가 모자란다. Service Quotas에서 'Running On-Demand G and VT instances'를 $CORES로 올려 달라고 신청한다"

  used=$(aws ec2 describe-instances --output text \
    --filters 'Name=instance-type,Values=g*,vt*' 'Name=instance-state-name,Values=pending,running,stopping' \
    --query 'Reservations[].Instances[].[InstanceId,InstanceType]')
  [[ -z "$used" ]] || die "이미 켜진 GPU 서버가 있다: $used"

  IMAGE=$(aws ssm get-parameter --query Parameter.Value --output text \
    --name /aws/service/deeplearning/ami/x86_64/base-oss-nvidia-driver-gpu-ubuntu-22.04/latest/ami-id)
  ROOT=$(aws ec2 describe-images --image-ids "$IMAGE" --query 'Images[0].RootDeviceName' --output text)
  size=$(aws ec2 describe-images --image-ids "$IMAGE" --output text \
    --query "Images[0].BlockDeviceMappings[?DeviceName=='$ROOT'].Ebs.VolumeSize | [0]")
  # 이미지가 쓰는 만큼에 모델과 라이브러리 자리를 더한다
  DISK=$((size + 60))
  echo "서버 이미지: $IMAGE, 디스크 ${DISK}GB"

  VPC=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
  [[ "$VPC" == vpc-* ]] || die "기본 VPC가 없다"
  zones=$(aws ec2 describe-instance-type-offerings --location-type availability-zone \
    --filters "Name=instance-type,Values=$TYPE" --query 'InstanceTypeOfferings[].Location' --output text)
  [[ -n "$zones" ]] || die "서울에 $TYPE이 없다"
  SUBNETS=$(aws ec2 describe-subnets --query 'Subnets[].SubnetId' --output text --filters \
    "Name=vpc-id,Values=$VPC" Name=default-for-az,Values=true \
    "Name=availability-zone,Values=$(tr -s '[:space:]' ',' <<<"$zones" | sed 's/,$//')")
  [[ -n "$SUBNETS" ]] || die "$TYPE을 켤 서브넷이 없다"
  echo "켤 수 있는 자리: $(wc -w <<<"$SUBNETS")곳 ($(tr -s '[:space:]' ' ' <<<"$zones"))"
  [[ -f jobs.json && -f dress.py && -d people && -d clothes ]] || die "묶음의 파일이 빠졌다. zip을 다시 푼다"
  echo "켤 수 있다. 시간당 \$$PRICE, 길어야 ${KILL}분이라 최대 \$$(dollars "$KILL")에 디스크 값이 조금 붙는다"
}

start() {
  local subnet answer made="" files now
  now=$(stack_status)
  [[ "$now" == 없음 ]] || die "앞에 켠 것이 남아 있다($now). 먼저 bash gpu.sh stop"
  check
  read -r -p "서버를 켤까요? 켜려면 yes: " answer
  [[ "$answer" == yes ]] || die "켜지 않았다"
  for subnet in $SUBNETS; do
    echo "켜는 중 ($subnet). 몇 분 걸린다"
    if aws cloudformation deploy --stack-name "$STACK" --template-file stack.yaml \
      --capabilities CAPABILITY_IAM --parameter-overrides \
      "VpcId=$VPC" "SubnetId=$subnet" "ImageId=$IMAGE" "RootDevice=$ROOT" "DiskSize=$DISK" "InstanceType=$TYPE" \
      "Minutes=$MINUTES" "KillAt=$(date -u -d "+$KILL minutes" +%Y-%m-%dT%H:%M:%S)"; then
      made=1
      break
    fi
    echo "여기서는 못 켰다:"
    aws cloudformation describe-stack-events --stack-name "$STACK" --output text \
      --query "StackEvents[?ResourceStatus=='CREATE_FAILED'].[LogicalResourceId,ResourceStatusReason]" | tail -5
    aws cloudformation delete-stack --stack-name "$STACK"
    aws cloudformation wait stack-delete-complete --stack-name "$STACK"
  done
  [[ -n "$made" ]] || die "어디서도 못 켰다. 남은 것은 없다"
  files=$(bucket)
  aws s3 sync . "s3://$files/in" --quiet --exclude '*' \
    --include jobs.json --include dress.py --include gpu.sh --include 'people/*' --include 'clothes/*' --include 'made/*'
  # 마지막에 올린다. 서버는 이것을 보고 시작한다
  echo ready | aws s3 cp - "s3://$files/in/READY"
  echo "켰다. 첫 장은 모델을 내려받느라 몇 분 걸린다. bash gpu.sh status로 본다"
}

# 켜짐 여부와 켠 시각. 꺼지고 한 시간쯤 지나면 AWS가 기록도 지운다
server() {
  aws ec2 describe-instances --instance-ids "$(output Instance)" --output text \
    --query 'Reservations[0].Instances[0].[State.Name,LaunchTime]' 2>/dev/null | grep -v '^None' || echo "terminated -"
}

status() {
  local files state launched minutes
  files=$(bucket)
  read -r state launched < <(server)
  if [[ "$state" == running || "$state" == pending ]]; then
    minutes=$((($(date +%s) - $(date -d "$launched" +%s)) / 60))
    echo "서버: 켜져 있음, ${minutes}분, 약 \$$(dollars "$minutes")"
  else
    echo "서버: 꺼짐($state). 서버 비용은 더 들지 않는다. 남은 것은 bash gpu.sh stop으로 지운다"
  fi
  aws s3 cp "s3://$files/out/log.txt" - 2>/dev/null | tail -15 || echo "아직 기록이 없다"
}

result() {
  local files
  files=$(bucket)
  rm -rf "$OUT" "$OUT.zip"
  aws s3 sync "s3://$files/out" "$OUT" --quiet
  [[ -f "$OUT/results.json" ]] || die "아직 만든 것이 없다"
  python3 - "$OUT" <<'PY' || die "받은 결과가 빠지거나 깨졌다"
import hashlib, json, pathlib, shutil, sys
out = pathlib.Path(sys.argv[1])
done = json.loads((out / "results.json").read_text("utf-8"))
for key, made in done["images"].items():
    assert hashlib.sha256((out / f"images/{key}.png").read_bytes()).hexdigest() == made["sha256"], key
shutil.make_archive(str(out), "zip", out)
print(f"{len(done['images'])}장, 실패 {len(done['errors'])}장")
PY
  echo "받을 파일: $OUT.zip ($(du -m "$OUT.zip" | cut -f1)MB)"
  echo "CloudShell의 Actions → Download file에 위 경로를 넣는다"
}

go() {
  local files state _
  files=$(bucket)
  aws s3 ls "s3://$files/out/results.json" >/dev/null || die "만든 것이 아직 없다"
  read -r state _ < <(server)
  [[ "$state" == running ]] || die "서버가 이미 꺼졌다($state). stop 뒤에 다시 start한다"
  aws s3 cp jobs.json "s3://$files/in/jobs.json" --quiet
  echo go | aws s3 cp - "s3://$files/in/GO"
  echo "나머지를 만든다. bash gpu.sh status로 본다"
}

stop() {
  local files now id
  now=$(stack_status)
  [[ "$now" != 없음 ]] || { echo "켜 둔 것이 없다"; return; }
  files=$(output Bucket) || true
  if [[ -n "$files" && "$files" != None ]]; then
    # 서버를 먼저 끈다. 켜진 채로 비우면 서버가 다시 써서 버킷이 안 지워진다
    id=$(output Instance)
    if [[ "$(server)" != terminated* ]]; then
      aws ec2 terminate-instances --instance-ids "$id" >/dev/null
      aws ec2 wait instance-terminated --instance-ids "$id"
    fi
    if aws s3 ls "s3://$files/out/results.json" >/dev/null; then
      (result) || die "결과를 못 받아 버킷을 지우지 않았다. 서버는 껐다. 다시 bash gpu.sh stop"
    else
      echo "받을 결과가 없어 그냥 지운다"
    fi
    aws s3 rm "s3://$files" --recursive --quiet
  fi
  aws cloudformation delete-stack --stack-name "$STACK"
  echo "지우는 중. 몇 분 걸린다"
  aws cloudformation wait stack-delete-complete --stack-name "$STACK"
  echo "다 지웠다. 더 나가는 돈은 없다"
}

# 서버 안에서 돈다. 끝나거나 실패하면 부른 쪽(stack.yaml)이 서버를 끈다
on_gpu() {
  local driver
  place=$1 # 끝날 때도 쓰므로 local이 아니다
  mkdir -p out
  save() { aws s3 sync out "$place/out" --quiet || true; }
  say() { echo "$(date -u +%H:%M:%S) $*" >>out/log.txt; save; }
  (while sleep 10; do save; done) &
  saver=$!
  trap 'kill "$saver" 2>/dev/null || true; say "켜져 있던 시간 $(cut -d. -f1 /proc/uptime)초"' EXIT

  driver=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1)
  say "GPU $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -1), 드라이버 $driver"
  # 쓰는 torch가 CUDA 13이라 580부터 된다
  [[ "${driver%%.*}" -ge 580 ]] || { say "실패: 드라이버가 낮다"; return 1; }
  if mountpoint -q /opt/dlami/nvme 2>/dev/null; then # 서버에 딸린 빠른 디스크
    export HF_HOME=/opt/dlami/nvme/hf UV_CACHE_DIR=/opt/dlami/nvme/uv
  fi
  command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh

  say "설치하고 모델(약 16GB)을 내려받는다"
  ${DRESS:-uv run dress.py} --stage first >>out/log.txt 2>&1 || { say "실패: 첫 단계"; return 1; }
  say "첫 단계가 됐다. ${WAIT}분 안에 bash gpu.sh go가 없으면 끈다"
  for _ in $(seq $((WAIT * 6))); do
    if aws s3 ls "$place/in/GO" >/dev/null; then
      say "나머지를 만든다"
      aws s3 cp "$place/in/jobs.json" jobs.json --quiet
      ${DRESS:-uv run dress.py} --stage rest >>out/log.txt 2>&1 || { say "실패: 나머지"; return 1; }
      say "다 됐다. 서버를 끈다"
      return
    fi
    sleep "${PAUSE:-10}"
  done
  say "go가 없어서 끈다"
}

case "${1:-}" in
  check | start | status | go | result | stop) "$1" ;;
  on-gpu) on_gpu "$2" ;;
  *) sed -n '2,10p' "$0" ;;
esac
