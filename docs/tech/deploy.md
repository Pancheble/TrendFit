# 배포

첫 배포는 EC2 한 대다. 왜 그렇게 정했는지는 [기술 아키텍처](architecture.md)에 있다. 2026-12-28에 이 문서대로 만들어 첫 배포를 했고, `dev` 머지로 자동 배포되는 것과 되돌리기도 실제 서버에서 확인했다. 주소는 <https://djozxahwq68c8.cloudfront.net>이다. 복구와 서버 다시 만들기는 실제 서버에서 아직 해 보지 않았다(복구는 `deploy/smoke.sh`가 매번 해 본다).

```mermaid
flowchart LR
    U[사용자] -->|HTTPS| CF[CloudFront]
    CF -->|HTTP + X-Origin-Key| F
    subgraph EC2[EC2 t3.large]
        F[front<br/>80번 포트] --> WEB
        WEB[web<br/>nginx, 화면 파일] -->|/api| S[server]
        S --> DB[(db)]
        S --> OS[(search)]
        B[batch] --> DB
        B --> OS
        W[worker] --> DB
    end
    GH[GitHub Actions] -->|이미지| ECR
    GH -->|Systems Manager| EC2
    ECR --> EC2
    EC2 -->|백업| S3[(S3)]
```

| 파일 | 하는 일 |
| --- | --- |
| `deploy/compose.yaml` | 배포용 실행 구성. `server`, `batch`, `worker`는 한 이미지에서 명령만 다르다 |
| `server/batch.sh` | 배치 목록과 간격. 로컬과 배포가 같이 쓴다 |
| `deploy/deploy.sh` | 체크아웃한 커밋을 띄운다. 실패하면 전 버전을 남긴다 |
| `deploy/backup.sh`, `deploy/restore.sh` | DB 백업과 복구 |
| `deploy/smoke.sh` | 같은 스크립트로 이 컴퓨터에 새로 띄워 확인하고 지운다. CI도 돌린다 |
| `deploy/iam.yaml` | 역할, 권한, 예산 알림. 계정 관리자가 만든다 |
| `deploy/aws.yaml` | 서버, 디스크, CloudFront, 이미지 저장소, 백업 버킷 |

- 서버는 CloudFront의 주소 목록에서 온 요청만 받고(보안 그룹), 우리 CloudFront가 붙이는 `X-Origin-Key`가 없으면 nginx가 403으로 막는다. SSH, DB, 검색 엔진 포트는 열지 않는다.
- CloudFront는 `/assets/*`(이름이 빌드마다 바뀌는 화면 파일)만 캐시한다. `/api`를 포함한 나머지는 캐시하지 않고 쿠키와 헤더를 그대로 넘긴다.
- 접속자는 HTTPS로만 쓴다. CloudFront에서 서버까지는 HTTP다. 도메인이 없어 서버에 인증서를 둘 수 없어서다. 도메인을 사면 여기도 HTTPS로 바꾼다.
- 접속자 IP(`request.client.host`)는 로그인하지 않은 사람이 대화로 말한 횟수를 셀 때만 쓴다(`server/app/agent/limit.py`). CloudFront가 맨 뒤에 붙인 진짜 IP만 서버에 넘기고, DB에는 SHA-256으로 바꿔 두고 다음 날 처음 셀 때 지운다. 로그인 제한은 이메일로 센다.

## 처음 만들기

명령은 AWS 콘솔의 [CloudShell](https://console.aws.amazon.com/cloudshell/)(서울 리전)에서 돌린다. 액세스 키를 만들 필요가 없다. 계정 번호와 비밀 값은 레포, 이슈, PR에 적지 않는다.

### 1. 역할과 권한 (계정 관리자)

```bash
git clone https://github.com/Pancheble/TrendFit.git && cd TrendFit
```

```bash
aws cloudformation deploy --region ap-northeast-2 --stack-name trendfit-iam --template-file deploy/iam.yaml --capabilities CAPABILITY_NAMED_IAM --parameter-overrides BudgetEmail=<알림 받을 메일>
```

계정에 GitHub OIDC 공급자가 이미 있으면 뒤에 `CreateGitHubProvider=no`를 붙인다. 만들어진 것은 이렇다.

| 이름 | 누가 | 할 수 있는 일 |
| --- | --- | --- |
| `trendfit-deploy` 역할 | GitHub Actions. 이 저장소의 `dev` 브랜치만 | 이미지 올리기, 서버에 `trendfit-deploy` 문서 하나만 보내기 |
| `trendfit-server` 역할 | EC2 서버 | 이미지 받기, `/trendfit` 값 읽기, 백업 올리고 받기, Systems Manager 연결, 대화로 찾기의 모델 하나 부르기 |
| `trendfit-operator` 정책 | 서버를 만들 사람에게 붙인다 | 서울 리전의 EC2·ECR·Systems Manager·CloudFormation·CloudWatch, CloudFront, CloudShell, 백업 버킷, 서버 역할의 `iam:PassRole` |

### 2. 비밀 값 (서버를 만들 사람)

`PHOTO_KEY`는 **한 번만 만들고 바꾸지 않는다.** 잃거나 바꾸면 그동안 올린 사진과 그 사진으로 만든 결과를 다시는 열 수 없다. DB 백업에도 들어 있지 않으니 비밀번호 관리자에 따로 보관한다. 아래 명령은 값이 이미 있으면 덮어쓰지 않고 실패한다.

```bash
aws ssm put-parameter --name /trendfit/PHOTO_KEY --type SecureString --value "$(openssl rand -base64 32 | tr '+/' '-_')"
```

```bash
aws ssm put-parameter --name /trendfit/POSTGRES_PASSWORD --type SecureString --value "$(openssl rand -hex 24)"
```

```bash
aws ssm put-parameter --name /trendfit/ORIGIN_KEY --type String --value "$(openssl rand -hex 24)"
```

`ORIGIN_KEY`만 `String`인 것은 CloudFormation이 CloudFront에 넣을 때 `SecureString`을 읽지 못해서다.

아래는 없어도 뜬다. 이름을 바꿔 가며 하나씩 넣는다: `TOSS_CLIENT_KEY`, `TOSS_SECRET_KEY`, `DATALAB_CLIENT_ID`, `DATALAB_CLIENT_SECRET`. 값은 화면과 기록에 남지 않게 입력받는다.

```bash
read -rsp "값: " V && aws ssm put-parameter --name /trendfit/TOSS_CLIENT_KEY --type SecureString --value "$V"; unset V
```

값을 바꾼 뒤에는 배포를 한 번 돌려야 들어간다. `POSTGRES_PASSWORD`는 DB를 처음 만들 때만 쓰여서, 바꾸려면 DB에서 `ALTER USER`도 해야 한다. `ORIGIN_KEY`를 바꾸면 3번도 다시 돌린다.

### 3. 서버

돈이 드는 것은 여기서 생긴다.

```bash
REGION=ap-northeast-2; ZONE=ap-northeast-2a
VPC=$(aws ec2 describe-vpcs --region $REGION --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
aws cloudformation deploy --region $REGION --stack-name trendfit --template-file deploy/aws.yaml --parameter-overrides \
  VpcId=$VPC AvailabilityZone=$ZONE \
  SubnetId=$(aws ec2 describe-subnets --region $REGION --filters Name=vpc-id,Values=$VPC Name=availability-zone,Values=$ZONE --query 'Subnets[0].SubnetId' --output text) \
  ImageId=$(aws ssm get-parameter --region $REGION --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 --query Parameter.Value --output text) \
  CloudFrontPrefixList=$(aws ec2 describe-managed-prefix-lists --region $REGION --filters Name=prefix-list-name,Values=com.amazonaws.global.cloudfront.origin-facing --query 'PrefixLists[0].PrefixListId' --output text)
aws cloudformation describe-stacks --region $REGION --stack-name trendfit --query 'Stacks[0].Outputs'
```

나중에 고칠 때는 바꿀 값만 `--parameter-overrides`에 준다. 나머지는 전 값을 쓴다.

### 4. GitHub 저장소 설정

| 어디 | 이름 | 값 |
| --- | --- | --- |
| Variables | `DEPLOY_URL` | 3번이 알려 준 `https://….cloudfront.net` |
| Secrets | `AWS_DEPLOY_ROLE` | `trendfit-deploy` 역할의 ARN. 계정 번호가 들어 있어 Secret에 둔다 |

`DEPLOY_URL`이 없으면 배포를 건너뛴다. 넣은 뒤 Actions의 `deploy`에서 **Run workflow**를 누르면(칸은 비운다) 첫 배포가 돈다.

### 5. 첫 배포 뒤

시연용 계정은 CloudShell에서 만든다. 비밀번호를 물어보고, 넣는 글자는 보이지 않는다.

```bash
aws ssm start-session --region ap-northeast-2 --document-name AWS-StartInteractiveCommand --target $(aws ec2 describe-instances --region ap-northeast-2 --filters Name=tag:Name,Values=trendfit Name=instance-state-name,Values=running --query 'Reservations[0].Instances[0].InstanceId' --output text) --parameters command='sudo docker compose -p trendfit-prod exec server python -m app.demo_accounts'
```

시연이 끝나면 `app.demo_accounts` 뒤에 `reset`을 붙여 처음 상태로 되돌린다. 서버에 직접 들어가려면 EC2 콘솔에서 `trendfit`을 고르고 연결 → Session Manager를 쓴다.

공개 라이선스 상품은 [README](../../README.md#실제-상품-넣기)의 순서를 따르되 원본을 `trendfit-prod_catalog` 볼륨에 넣는다. 배포는 상품을 넣지 않는다. 배포 DB의 옷은 무신사·에이블리의 실제 상품이고, 가상 입점사 상품은 로컬과 시험에서만 쓴다. 상품이 하나도 없는 새 DB라면 서버 컨테이너에서 `python -m app.seed`를 한 번 돌린다.

### 실제 상품만 보이기

`/trendfit/` 아래에 넣고 배포를 한 번 돌린다. 지우고 다시 배포하면 전으로 돌아간다. 비밀 값이 아니라 `String`으로 넣는다.

| 이름 | 값 | 하는 일 |
|---|---|---|
| `REAL_PRODUCTS_ONLY` | `1` | 가상 입점사 상품과 합성 상품을 어디에서도 보이지 않는다 |

### 대화로 찾기에 진짜 LLM 켜기

켜지 않으면 정해 둔 말만 읽는 예시가 답한다. 아직 실제 서버에 켜 보지 않았다. 모델과 비용은 [대화로 찾기](../validation/chat.md)에 있다. 아래를 차례로 한다.

1. 계정 관리자가 [1번](#1-역할과-권한-계정-관리자)의 `trendfit-iam` 명령을 다시 돌린다. `trendfit-server` 역할이 그 모델 하나를 부를 수 있게 된다. 이 계정에서 Bedrock의 그 모델을 쓸 수 있는지(처음이면 사용 신청이 필요할 수 있다)와 분당 요청 한도를 함께 확인한다.
2. 컨테이너가 서버의 역할을 쓰게 연다. **모든 컨테이너가 서버의 권한(백업 읽고 쓰기, `/trendfit`의 비밀 값 읽기)도 얻는다.** 그래도 되는지 먼저 정한다. 액세스 키를 서버에 두는 것보다는 낫다고 봤다. 서버를 새로 만들지 않고 설정만 바뀐다.

    ```bash
    aws cloudformation deploy --region ap-northeast-2 --stack-name trendfit --template-file deploy/aws.yaml --parameter-overrides ContainerRole=yes
    ```

3. 모델 이름을 넣고 배포를 한 번 돌린다. 비밀이 아니라 `String`으로 둔다.

    ```bash
    aws ssm put-parameter --name /trendfit/AGENT_MODEL --type String --value global.anthropic.claude-haiku-4-5-20251001-v1:0
    ```

4. 화면에서 한 번 말해 "예시" 표시가 없는지 본다. 권한이 없으면 예시로 답하고 서버 로그에 "LLM을 부를 수 없어 예시로 읽음"이 남는다.

끄려면 `/trendfit/AGENT_MODEL`을 지우고 배포를 한 번 돌린다.

취향 요약을 보고 짧게 답하게 하려면(#187) 아래 값도 넣고 배포를 한 번 돌린다. 한 말에 LLM을 두 번 동시에 불러서 요청 수가 두 배가 된다. 분당 한도를 먼저 확인한다. 끄려면 이 값만 지우고 배포한다.

```bash
aws ssm put-parameter --name /trendfit/AGENT_TALK --type String --value 1
```

### 무신사·에이블리 상품 가져오기

서버 이미지에는 개발용 Chromium과 Playwright가 없다. 수집은 로컬 개발 환경에서 하고, 서버에는 검증한 JSON만 전달한다. 마이그레이션을 먼저 적용하고, 아래 예시는 서버에 전달한 파일이 `/tmp/marketplace.json`일 때 실행한다.

```bash
sudo docker cp /tmp/marketplace.json trendfit-prod-server-1:/tmp/marketplace.json
sudo docker exec trendfit-prod-server-1 python -m app.catalog.marketplace --import /tmp/marketplace.json
```

상품명에 적힌 성별("여성", "남성", "공용")은 등록할 때 읽는다. 성별 칸이 생기기 전에 등록한 상품은 마이그레이션 뒤에 `python -m app.catalog.marketplace --genders`를 한 번 돌려 채운다. 안 적힌 상품은 모르는 채로 둔다.

#### 빈 가격과 성별 채우기

상품은 있는데 가격이나 성별이 비어 있으면 CSV로 그 칸만 채운다. 열은 `source`, `source_product_id`, `source_url`, `price`, `list_price`, `gender`, `fetched_on`(그 값을 본 날)이고, 모르는 칸은 비우거나 열을 뺀다.

```bash
sudo docker cp /tmp/prices.csv trendfit-prod-server-1:/tmp/prices.csv
sudo docker exec trendfit-prod-server-1 python -m app.catalog.marketplace --fill /tmp/prices.csv
```

- 상품을 새로 넣거나 지우지 않는다. 아는 가격, 재고, 다른 칸은 그대로 둔다. 다시 돌려도 결과가 같다.
- 공급처, 상품 번호, 주소가 서로 어긋나는 줄이 하나라도 있으면 아무것도 바꾸지 않는다.
- 다시 등록할 때 가격을 읽지 못해도 알던 가격과 그 가격을 본 날은 남는다.
- **순서**: 재고를 모르는 상품을 품절로 보지 않는 버전(`stock_known`)이 배포된 뒤에 채운다. 그 전 버전은 "가격이 있고 재고가 0"이면 품절로 봐서 개인 홈 추천에서 모두 빠진다. 전 버전으로 되돌리면 채운 가격도 비운다.

```sql
UPDATE products SET price = NULL, list_price = NULL WHERE source IN ('musinsa', 'ably');
```

처리 건수는 새로 추가한 건수와 갱신한 건수를 합친 값이다. 다시 실행해도 같은 상품이 늘어나지 않는다. 등록 후 상품 목록과 상세에서 원본 링크, 판매가, 대표 이미지와 상세 이미지를 확인한다. 브라우저가 외부 이미지 주소에 직접 접근하므로 상품 DB에 주소가 있다고 이미지 로딩이 보장되지는 않는다.

배포용 이미지로 로컬 Docker에서 시험했다. 실제 EC2 적용과 무인 수집은 별도 검증이 필요하다. [검증 내용](../validation/catalog-import.md)

## 배포

`dev`에 머지하면 `.github/workflows/deploy.yml`이 돈다.

1. 이미지를 만들고 `deploy/smoke.sh`로 띄워 본다. 실패하면 서버를 건드리지 않는다.
2. 이미지를 ECR에 올리고 Systems Manager로 서버에 커밋 번호를 보낸다.
3. 서버가 이미지를 받고, DB를 백업하고, 새 이미지로 DB 변경을 한 번 적용한다. 실패하면 되돌려지고(한 묶음이라 반만 들어가지 않는다) 전 버전이 계속 돈다.
4. 새 서버와 새 화면을 옛것 옆에 차례로 띄우고, 되는지 확인한 뒤 옛것을 끈다. 새것이 뜨지 않으면 새것만 지우고 옛것이 계속 돈다. 그래서 배포하는 동안 끊기지 않는다. 배치와 워커는 껐다 켠다.
5. 밖에서 `DEPLOY_URL`로 화면과 상품 목록을 연다. 3~5 중 하나라도 실패하면 배포가 실패로 나온다.

자세한 기록은 서버의 `/var/log/trendfit-deploy.log`에 있다. Actions 로그는 누구나 볼 수 있어서 짧은 결과만 내보낸다.

끊기지 않는 것은 `deploy/smoke.sh`가 매번 확인한다(다시 배포하는 동안 계속 요청을 보내 하나라도 실패하면 실패다). 다만 `front`나 DB의 설정, 이미지를 바꾸는 배포와 `search/`를 바꾸는 배포(검색만)는 잠깐 끊긴다. 이 방식이 들어가기 전 버전으로 되돌릴 때도 끊긴다.

DB 변경은 **전 버전도 돌 수 있게** 만든다. 적용한 뒤 새 버전이 뜨기 전까지, 그리고 되돌렸을 때 전 버전이 바뀐 DB를 쓴다. 칸을 지우거나 이름을 바꾸는 일은 쓰지 않게 고친 배포 다음으로 미룬다.

## 되돌리기

Actions의 `deploy` → **Run workflow**에 되돌릴 커밋 번호 40자를 넣는다. 다시 빌드하지 않고 ECR에 있는 이미지(최근 열 번쯤)를 띄운다. DB는 건드리지 않는다.

- 되돌린 뒤 `dev`에 새로 머지하면 그 버전이 다시 올라간다. 문제를 고치거나 되돌리는 PR을 먼저 머지한다.
- 되돌리는 PR에서 이미 적용된 DB 변경 파일(`server/migrations/versions/`)은 지우지 않는다. 지우면 다음 배포가 DB 변경 단계에서 실패한다.

DB 내용까지 되돌려야 하면 아래의 복구를 한다.

## 백업과 복구

매일 새벽 4시(한국 시간)와 배포 직전에 DB 전체를 백업한다. 서버에 이틀, S3에 7일 치가 남는다. 사용자가 지운 사진도 암호화된 채로 백업에 최대 7일 남는다.

복구는 서버(Session Manager)에서 한다. 파일 이름은 S3 버킷이나 `/data/backups`에서 고른다.

```bash
sudo /opt/trendfit/deploy/restore.sh trendfit-20261230T190000Z.dump
```

새 DB에 다 넣은 뒤에 갈아 끼우고, 원래 DB는 `trendfit_<시각>`으로 남긴다. 백업 뒤에 들어온 주문과 가입은 사라진다. 확인이 끝나면 남긴 DB를 `dropdb`로 지운다.

## 서버 다시 만들기

DB와 이미지는 서버와 따로인 디스크(`trendfit-data`)에 있다. `ServerOn=no`로 서버만 지우고 `ServerOn=yes`로 다시 만들면 같은 디스크와 주소에 붙는다. 그다음 배포를 한 번 돌린다. 서버를 지워 둔 동안에는 디스크와 주소 값(한 달 약 $7)만 든다.

```bash
aws cloudformation deploy --region ap-northeast-2 --stack-name trendfit --template-file deploy/aws.yaml --parameter-overrides ServerOn=no
```

스택을 통째로 지우면 디스크는 스냅샷으로, 백업 버킷은 그대로 남는다.

## 메모리

2026-12-28에 배포용 구성을 로컬(arm64, Docker)에서 쟀다. 실제 서버에서는 첫 배포 직후(상품 300개, 쓰는 사람 없음) 시스템까지 합쳐 1.5GB를 썼다. 부하를 준 값은 아직 재지 않았다. 상품 17,400개를 넣고 8명이 45초 동안 쉬지 않고 목록, 검색, 코디를 부르면서 배치를 새로 돌렸을 때, 컨테이너마다 가장 많이 쓴 값이다.

| 컨테이너 | 최고(MiB) |
| --- | ---: |
| search | 1,051 |
| batch | 419 |
| db | 122 |
| server | 98 |
| worker | 66 |
| web | 13 |
| **합계** | **약 1,770** |

8GB의 4분의 1쯤이다. 4GB인 `t3.medium`으로도 될 수 있지만 진짜 이미지 모델과 LLM을 붙이기 전의 값이라 우선 `t3.large`로 간다.

## 한 달 비용

2026-12-28에 [AWS 공식 가격 목록](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json)(서울 리전, 온디맨드)에서 확인한 단가에 730시간을 곱했다. 세금은 뺐다.

### 지금: EC2 한 대

| 항목 | 단가 | 한 달 |
| --- | ---: | ---: |
| EC2 `t3.large` 1대 | $0.104/시간 | $75.92 |
| 디스크 gp3 50GB | $0.0912/GB | $4.56 |
| 공인 IPv4 1개 | $0.005/시간 | $3.65 |
| ECR 3GB(어림) | $0.10/GB | $0.30 |
| S3 백업 1GB(어림) | $0.025/GB | $0.03 |
| CloudFront | 매달 1TB와 요청 1,000만 건까지 [무료](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/) | $0 |
| **합계** | | **약 $85** |

- 검색 엔진과 워커를 켠 값이다. 같은 서버에서 돌아서 꺼도 줄지 않는다.
- `t3`는 CPU를 오래 많이 쓰면 추가 요금이 붙는다. 그 단가는 미확인이다.
- 4GB인 `t3.medium`($0.052/시간)으로 줄이면 한 달 약 $38이 준다.
- Bedrock과 외부 이미지 API 요금은 넣지 않았다. 대화로 찾기는 말 하나의 비용을 [따로 쟀다](../validation/chat.md).

### 나중: Fargate와 관리형 서비스

크기는 아직 재지 않고 가정한 것이다. 부하 시험(#73) 뒤에 고친다.

| 항목 | 가정 | 단가 | 한 달 |
| --- | --- | ---: | ---: |
| Fargate | 서버 0.5vCPU·1GB, 배치 0.25·1, 워커 0.25·0.5를 계속 켬 | vCPU $0.04656, GB $0.00511/시간 | $43.32 |
| 로드 밸런서(ALB) | 1개. 사용량 요금($0.008/LCU·시간)은 뺌 | $0.0225/시간 | $16.43 |
| RDS PostgreSQL | `db.t4g.small` 한 대, gp3 20GB | $0.051/시간, $0.131/GB | $39.85 |
| OpenSearch Service | `t3.small.search` 한 대, gp3 10GB | $0.056/시간, $0.1391/GB | $42.27 |
| 공인 IPv4 | 로드 밸런서 2개, 컨테이너 3개 | $0.005/시간 | $18.25 |
| **합계** | | | **약 $160** |

- 검색 엔진과 워커를 빼면 약 $104다(워커 $10.36, 검색 엔진 $42.27, 워커의 IPv4 $3.65만큼 준다).
- 검색 엔진을 메모리가 두 배인 `t3.medium.search`($0.112/시간)로 하면 약 $200이다. 지금 구성은 검색 엔진만 1GB를 써서 `small`(2GB)로 될지는 미확인이다.
- 관리형 검색 엔진에서 Nori를 그대로 쓸 수 있는지도 미확인이다.
