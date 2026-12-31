# 입어 보기용 GPU 한 대

가상 모델이 상품을 입은 사진을 서울 AWS의 GPU 서버(g6.2xlarge)에서 여러 장씩 미리 만든다. **`gpu.sh start`만 돈이 든다.** 켜기 전에 팀에 먼저 알린다.

| 파일 | 하는 일 | 어디서 |
|---|---|---|
| `gpu.sh`, `stack.yaml` | 서버를 켜고 끈다 | 서울 리전 AWS CloudShell |
| `dress.py` | 옷을 입힌다 | GPU 서버(저절로 돈다) |
| `test/` | 가짜 AWS로 처음부터 끝까지 돌려 본다 | 이 PC |

순서는 `bash gpu.sh`만 치면 나온다. 다 쓰면 `bash gpu.sh stop`을 꼭 한다. 서버는 스스로 꺼지지만 버킷과 역할은 `stop`이 지운다.

## 꺼지는 장치

1. 다 만들거나, 실패하거나, 먼저 볼 것을 만든 뒤 30분 안에 `go`가 없으면 스스로 꺼진다.
2. 그래도 켜져 있으면 서버 안의 타이머가 **160분**에 끈다.
3. 그것도 안 되면 AWS 예약이 켜는 명령부터 **180분**에 지운다. 이때가 최대 요금이고 약 $3.61에 디스크 값이 조금 붙는다.

`stack.yaml`은 160분보다 긴 타이머를 받지 않는다. `gpu.sh`의 숫자를 늘려도 서버가 만들어지기 전에 멈춘다. 밖의 예약은 시각으로 넘기는 값이라 `stack.yaml`이 막지 못하고 `gpu.sh`가 정한다. **콘솔에서 직접 켠 서버에는 이 장치가 하나도 없다.**

## 사본을 만들지 않는다

`gpu.sh`와 `stack.yaml`의 원본은 이 폴더 하나다. 묶음을 만드는 코드는 만들 때마다 여기서 가져간다. CloudShell에는 새로 만든 묶음을 올리고, 전에 올린 것을 다시 쓰지 않는다.

## 돈 없이 시험하기

```bash
docker build -t tryon-gpu-test - < test/Dockerfile
docker run --rm --network none -v "$PWD:/lab:ro" tryon-gpu-test bash /lab/test/run.sh
```

이 폴더에서 돌린다. 인터넷을 끊은 컨테이너 안에서 가짜 AWS와 가짜 모델로 켜기부터 지우기까지 돈다. 진짜 묶음으로 보려면 `-v "<묶음 폴더>:/bundle"`을 더한다. CI에는 넣지 않았으니 `gpu.sh`나 `stack.yaml`을 고치면 손으로 돌린다.
