#!/usr/bin/env bash
# 가짜 AWS와 가짜 모델로 gpu.sh를 처음부터 끝까지 돌린다. 돈이 들지 않고 인터넷의 AWS에 닿지 않는다.
# 돌리는 법은 README.md에 있다. /bundle에 진짜 묶음을 걸지 않으면 작은 묶음을 만들어 쓴다.
set -uo pipefail
export FAKE=/tmp/fake BIN=/tmp/bin PAUSE=1 LANG=C.UTF-8
export DRESS="$(command -v python) dress.py --mock"
mkdir -p $FAKE $BIN /tmp/cloudshell
printf '#!/bin/bash\nexec %s /lab/test/fake_aws.py "$@"\n' "$(command -v python)" >$BIN/aws
printf '#!/bin/bash\n[[ "$*" == *driver_version* ]] && echo "${FAKE_DRIVER:-595.10}" || echo "가짜 GPU, 24 GiB"\n' >$BIN/nvidia-smi
printf '#!/bin/bash\necho "shutdown $*" >>/tmp/fake/shutdown.log\n[[ "$1 $2" == "-h now" ]] && sed -i "s/running/terminated/" /tmp/fake/stack.json\nexit 0\n' >$BIN/shutdown
printf '#!/bin/bash\nexit 0\n' >$BIN/uv
chmod +x $BIN/*; export PATH=$BIN:$PATH
zip=/bundle/tryon-gpu.zip
[[ -f $zip ]] || { zip=/tmp/bundle/tryon-gpu.zip; python /lab/test/bundle.py /tmp/bundle || exit 1; }
python -m zipfile -e $zip /tmp/cloudshell && cd /tmp/cloudshell || exit 1
bad=0
ok() { if eval "$2"; then echo "  통과 $1"; else echo "  실패 $1"; bad=1; fi; }
# 이유를 말하고 오류로 끝나야 한다
stops() { local out; if out=$(eval "$3" 2>&1); then echo "  실패 $1: 멈추지 않았다"; bad=1; elif [[ "$out" == *"$2"* ]]; then echo "  통과 $1"; else echo "  실패 $1: $out"; bad=1; fi; }
until_log() { for _ in $(seq 60); do bash gpu.sh status 2>&1 | grep -q "$1" && return; sleep 1; done; return 1; }

echo "■ 켤 수 없는 경우"
stops "한도 0이면 멈춘다" "한도가 모자란다" 'FAKE_QUOTA=0.0 bash gpu.sh check'
stops "GPU 서버가 이미 있으면 멈춘다" "이미 켜진" 'FAKE_BUSY=1 bash gpu.sh check'
stops "yes가 아니면 켜지 않는다" "켜지 않았다" 'echo no | bash gpu.sh start'
ok "여기까지 켜는 명령을 부르지 않았다" '! grep -q "cloudformation deploy" $FAKE/calls.log'
echo "■ 시간 제한"
for minutes in 0 161 180; do
  sed "s/^MINUTES=[0-9]*/MINUTES=$minutes/" gpu.sh >other.sh
  stops "${minutes}분으로 고치면 켜지지 않는다" "must be a number not" 'echo yes | bash other.sh start'
done
ok "거절되면 남는 것이 없다" '[[ ! -e $FAKE/stack.json && ! -e $FAKE/s3 && ! -e $FAKE/shutdown.log ]]'
echo "■ 켜고 첫 장"
export FAKE_FULL=subnet-a
echo yes | bash gpu.sh start 2>&1 | tee /tmp/start; unset FAKE_FULL
ok "첫 자리가 차면 다음 자리에서 켠다" 'grep -q "sufficient" /tmp/start && grep -q "켰다" /tmp/start'
ok "맨 먼저 160분 뒤 꺼지게 건다" '[[ "$(head -1 $FAKE/shutdown.log)" == "shutdown -h +160" ]]'
left=$(python -c "import json,sys;from datetime import UTC,datetime as d;s=json.load(open(sys.argv[1]));print(int((d.fromisoformat(s['given']['KillAt']).replace(tzinfo=UTC)-d.fromisoformat(s['launched'])).total_seconds()))" $FAKE/stack.json)
ok "밖의 예약은 켜고 180분 안이다(${left}초)" '((left > 178 * 60 && left <= 180 * 60))'
until_log "첫 단계가 됐다"; bash gpu.sh status
count(){ python -c "import json,sys;print(len(json.load(open(sys.argv[1]))['images']))" "$1"; }
planned() { python -c "import json,sys;print(sum(w['stage'] in sys.argv[2:] for w in json.load(open(sys.argv[1]))['images']))" jobs.json "$@"; }
ok "먼저 볼 것만 만들고 기다린다" '[[ $(count $FAKE/s3/files-1/out/results.json) == $(planned first) ]]'
# 보고 마음에 안 드는 것을 하나 뺀다
python -c "import json;p=json.load(open('jobs.json'));p['images'].pop();json.dump(p,open('jobs.json','w'))"
stops "두 번 켜지 않는다" "앞에 켠 것이" 'echo yes | bash gpu.sh start'
echo "■ 나머지"
bash gpu.sh go; until_log "다 됐다"; sleep 2; bash gpu.sh status | head -1
ok "끝나면 스스로 끈다" 'tail -1 $FAKE/shutdown.log | grep -q -- "-h now"'
stops "꺼진 뒤에는 go가 안 된다" "이미 꺼졌다" 'bash gpu.sh go'
# 꺼진 지 오래되면 AWS가 서버를 기억하지 못한다
ok "기록이 사라진 뒤에도 지운다" 'FAKE_FORGOT=1 bash gpu.sh stop'
ok "뺀 것 말고 다 만들었다" '[[ $(count /tmp/tryon-result/results.json) == $(planned first rest) ]]'
ok "다 지운다" '[[ ! -e $FAKE/stack.json && ! -e $FAKE/s3 ]] && bash gpu.sh stop | grep -q "켜 둔 것이 없다"'
[[ ! -d /bundle ]] || cp /tmp/tryon-result.zip /bundle/fake-result.zip
echo "■ 켜진 채로 지우기, 첫 장 실패, 낮은 드라이버, go 없음"
echo yes | bash gpu.sh start >/dev/null 2>&1; until_log "첫 단계가 됐다"
ok "켜진 채로도 지운다" 'bash gpu.sh stop >/tmp/b 2>&1 && [[ ! -e $FAKE/stack.json ]] || { cat /tmp/b; false; }'
real=$DRESS; export DRESS=false; : >$FAKE/shutdown.log
echo yes | bash gpu.sh start >/dev/null 2>&1; until_log "실패: 첫 단계"; sleep 1
ok "첫 장이 실패하면 바로 끈다" 'grep -q -- "-h now" $FAKE/shutdown.log'; bash gpu.sh stop >/dev/null 2>&1; export DRESS=$real
export FAKE_DRIVER=570.1; echo yes | bash gpu.sh start >/dev/null 2>&1
ok "드라이버가 낮으면 멈춘다" 'until_log "드라이버가 낮다"'; bash gpu.sh stop >/dev/null 2>&1; unset FAKE_DRIVER
sed -i 's/^WAIT=30 /WAIT=0 /' gpu.sh; : >$FAKE/shutdown.log; echo yes | bash gpu.sh start >/dev/null 2>&1
ok "go가 없으면 끈다" 'until_log "go가 없어서" && sleep 1 && grep -q -- "-h now" $FAKE/shutdown.log'; bash gpu.sh stop >/dev/null 2>&1
[[ $bad == 0 ]] && echo "모두 통과" || { echo "실패가 있다"; cat $FAKE/boot.log; exit 1; }
