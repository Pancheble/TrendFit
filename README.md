# TrendFit

최신 트렌드 기반 AI 패션 커머스 플랫폼 (크래프톤 정글 나만무)

기획 문서는 GitBook에서 본다.

**[TrendFit 기획안 (GitBook)](https://pancheble.gitbook.io/trendfit/)**

원본은 `docs/`에 있고, PR이 `dev`에 머지되면 GitBook에 자동으로 반영된다.

## 개발

규칙과 검사 명령은 [AGENTS.md](AGENTS.md)에 있다. 클론한 뒤 한 번 실행한다.

```bash
git config core.hooksPath .githooks
```

### 로컬에서 띄우기

[Docker](https://docs.docker.com/get-started/get-docker/)만 있으면 된다. 외부 계정이나 키는 필요 없다.

```bash
docker compose up
```

처음에는 이미지와 패키지를 받느라 몇 분 걸린다(검색 엔진 이미지가 약 1GB다). 검색 엔진이 메모리를 1GB쯤 쓴다. DB 표를 만들고 가상 입점사 상품 300개를 넣는 일까지 함께 한다.

| 무엇 | 주소 |
| --- | --- |
| 화면 | http://localhost:5173 |
| 서버 API 문서 | http://localhost:8000/docs |
| PostgreSQL | `localhost:5432` (사용자, 비밀번호, DB 이름 모두 `trendfit`) |

- `server/app`과 `web/src`를 고치면 바로 반영된다. 패키지나 마이그레이션을 바꿨으면 `docker compose restart`를 한다.
- 포트가 이미 쓰이고 있으면 바꿔서 띄운다: `WEB_PORT=5174 SERVER_PORT=8001 DB_PORT=5433 docker compose up`
- 끌 때는 `docker compose down`, DB까지 비울 때는 `docker compose down -v`.

### 시연용 계정

A·B 계정(`demo-a@trendfit.example`, `demo-b@trendfit.example`)과 발표에서 쓸 상태는 띄운 상태에서 명령 하나로 만든다. 비밀번호를 물어본다(8자 이상). 환경 변수 `DEMO_A_PASSWORD`, `DEMO_B_PASSWORD`를 `exec -e`로 넘겨도 된다. 비밀번호는 레포에 적지 않는다.

```bash
docker compose exec server uv run python -m app.demo_accounts
```

두 사람은 같은 가죽 재킷 코디를 저장했다. A는 재킷을 남기고 하의를 바꿔 봤고, B는 립을 세 번 바꿨다. 명령은 이 행동을 넣고 랭킹·취향·홈 배치를 돌리므로 홈은 진짜 배치가 만든다. 새 DB에서 이것만 돌려도 A와 B의 홈이 다르고 위쪽 인기 상품이 채워진다.

A·B는 코디에서 바로 입어 볼 수 있도록 시연용 치수(170cm, 60kg, 250mm), 신체 정보 동의와 둥근 가상 얼굴을 미리 넣어 둔다. 사진 동의는 받지 않는다.

시연이나 연습이 끝나면 처음 상태로 되돌린다. 비밀번호는 그대로이고 로그인은 풀린다.

```bash
docker compose exec server uv run python -m app.demo_accounts reset
```

A·B의 행동, 찜, 저장한 코디, 입어 보기, 장바구니, 주문, 사진, 치수와 동의를 지우고 처음 행동과 시연용 입어 보기 설정을 다시 넣는다. 주문이 잡은 재고는 돌려놓는다(테스트 결제라 결제대행사의 결제는 취소하지 않는다). 다른 회원, 상품, 주문은 건드리지 않는다.

배포에서는 HTTPS를 쓰고 `COOKIE_SECURE`를 넣지 않는다. 배포하고 되돌리는 방법은 [docs/tech/deploy.md](docs/tech/deploy.md)에 있다.

### 브라우저 시험

시연 흐름(로그인 → 말로 찾기 → 입어 보기 → 찜·결제 → 배치 → 달라진 홈)을 진짜 브라우저로 돌린다. Docker와 Node 24가 필요하고 `web/`에서 돌린다. 처음 한 번 브라우저를 받는다.

```bash
cd web && npm ci && npx playwright install chromium
```

```bash
cd web && npm run e2e
```

- `compose.yaml`에 `web/e2e/compose.yaml`을 덧씌워 `trendfit-e2e`라는 다른 프로젝트로 띄우고, 끝나면 컨테이너와 볼륨까지 지운다. 개발용 `trendfit`은 건드리지 않는다. 포트는 5273, 8273, 5473이고 `WEB_PORT`, `SERVER_PORT`, `DB_PORT`로 바꾼다.
- 검색 해석과 입어 보기 그림은 지금의 예시를 그대로 쓰고, 결제만 가짜다. 가짜 결제는 시험용 서버(`server/tests/e2e_server.py`)를 띄울 때만 켜지고, 결제창은 시험이 브라우저에서 바꿔 끼운다. 외부로 나가는 요청이 있으면 실패한다.
- 실패하면 `web/test-results/`에 화면 녹화, trace, 컨테이너 로그가 남는다. CI에서는 `e2e-results` 파일로 받는다.

### 랭킹

띄우면 랭킹 배치가 한 번 돌고, 그 뒤 1시간마다 돈다. 바로 반영하려면 손으로 돌린다.

```bash
docker compose exec server uv run python -m app.reco.ranking
```

배포에서는 `batch` 컨테이너가 같은 명령을 1시간마다 부른다.

### 칸별 취향과 개인화 홈

행동 기록에서 칸마다 속성 취향을 배우고 홈을 만들어 두는 배치도 띄울 때 한 번 돌고, 그 뒤 10분마다 돈다. 홈은 저장·찜·구매가 있던 사람만 다시 만든다. 바로 반영하려면 손으로 돌린다. 인기 쪽 점수는 랭킹에서 가져오니 랭킹을 먼저 돌린다.

```bash
docker compose exec server uv run python -m app.reco.home
```

취향의 식과 시작값은 `server/app/reco/preference.py` 맨 위에 있고, 다른 모듈은 `load`로 읽는다. 상품 순서의 식은 `server/app/reco/home.py` 맨 위에 있다. 배포에서는 `batch` 컨테이너가 같은 명령을 10분마다 부른다.

점수로 줄인 후보의 마지막 순서와 이유는 LLM에 묻는다. 지금은 외부 API 없이 취향과 겹치는 값을 세는 예시가 답하고, 그 순서는 기록만 해서 홈에는 점수 순서가 나온다. 진짜 모델은 `server/app/reco/llm.py`의 `ask`를 바꿔 끼우고 `NAME`을 바꾼다. 답의 `sample`이 거짓이면 그때부터 홈에 쓴다. 물을 때마다 점수만 쓴 순서와 LLM의 순서, 시간, 토큰, 비용이 `home_orders` 표에 남는다.

후보 순서를 섞었을 때 답이 얼마나 흔들리는지는 아래 명령으로 잰다. Docker를 켜고 돌리면 시험용 PostgreSQL을 따로 띄웠다가 지운다. 진짜 모델을 끼우면 200번쯤 불러 돈이 든다.

```bash
cd server && uv run python -m experiments.llm_order
```

### 상품 태깅

상품 사진과 설명에서 공통 속성과 임베딩을 뽑는다. 비어 있는 속성만 채우고, 새 상품과 내용이 바뀐 상품만 한다. 띄우면 한 번 돌고, 그 뒤 1시간마다 돈다. 바로 반영하려면 손으로 돌린다.

```bash
docker compose exec server uv run python -m app.catalog.tagging
```

실패한 상품은 저절로 다시 하지 않는다. 다시 하려면 뒤에 `--failed`를 붙인다. 상품마다 든 비용과 시간, 실패한 원인은 `tag_runs` 표에 남는다. 배포에서는 `batch` 컨테이너가 같은 명령을 1시간마다 부른다.

사진과 설명이 다르거나 확신도가 낮은 속성은 검토 목록에 모인다. 고친 값은 다시 태깅해도 바뀌지 않는다.

```bash
docker compose exec server uv run python -m app.catalog.review
docker compose exec server uv run python -m app.catalog.review <상품 ID> color navy
```

지금은 외부 API 없이 정해 둔 낱말과 가장 넓은 색만 보는 예시다. 임베딩도 자리만 채운 값이라 뜻 검색에 쓸 수 없다. 진짜 모델은 `server/app/catalog/tagger.py`의 `read`와 `embed`를 바꿔 끼우고 `NAME`을 바꾼다. 그러면 모든 상품을 다시 태깅한다.

### 말로 찾기

찾는 말을 조건으로 읽고(`GET /api/search/conditions`), 그 조건으로 찾는다(`GET /api/search`). 검색 엔진은 OpenSearch이고, 한국어를 나누는 Nori를 넣은 이미지는 `search/Dockerfile`에 있다. 포트는 밖에 열지 않는다. 꺼져 있으면 검색만 안 되고 나머지는 그대로 된다.

상품이 바뀌었는지 1분마다 보고, 바뀌었으면 색인을 통째로 새로 만들어 갈아 끼운다. 바로 반영하려면 손으로 돌린다. 색인의 가격은 후보를 고르는 데만 쓰고, 화면에 나오는 가격과 재고, 조건에 맞는지는 늘 DB의 지금 값으로 본다. 그래서 새 상품이나 값을 내린 상품은 1분쯤 늦게 나올 수 있어도, 조건을 어긴 상품은 나오지 않는다.

```bash
docker compose exec server uv run python -m app.search.index
```

지금은 외부 API 없이 공통 속성의 낱말과 가격 표현만 읽는 예시다. 저장된 임베딩도 자리만 채운 값이라 뜻 검색은 꺼 두었다. 진짜 모델(#127)은 `server/app/search/reader.py`의 `ask`와 `embed`를 바꿔 끼우고, `EMBEDDING`에 상품 임베딩의 모델 이름을 적는다.

### 대화로 찾기

메뉴의 "AI 검색"(`/chat`)에서 앞의 조건에 이어 말한다(`POST /api/agent/chat`). 화면이 지금까지의 조건을 들고 있다가 한 말과 함께 보낸다. 서버는 대화를 저장하거나 로그에 남기지 않는다. 해석기는 무엇을 바꿀지만 답하고, `server/app/agent/change.py`의 `apply`가 확인한 뒤 고친다. 찾기는 위의 말로 찾기를 그대로 쓴다. 상품과 코디는 화면 전체 폭의 순위 목록으로 보이고, 이어지는 말은 오른쪽 아래의 대화창에서 한다. 근거 칩은 상품에 있는 속성만 쓰고 점수는 보여 주지 않는다.

"이 바지에 어울리는 코디"라고 하면 코디를 부른다. 해석기는 상품을 보지 못하고 "바지"라고만 답한다. 어느 상품인지는 `server/app/agent/outfit.py`가 화면에 보이는 상품에서 찾고, 하나로 정해지지 않으면 묻는다. 코디는 `recommend`(`server/app/outfit/compose.py`)가 만든다. 고정한 상품과 예산은 찾는 조건과 따로 이어진다.

"건성인데 향료 뺀 크림"처럼 성분이나 피부 타입을 말하면 화장품을 성분으로 찾고(`server/app/agent/cosmetics.py`), "이 바지 자세히"라고 하면 그 상품의 등록된 정보를 보여 준다.

`AGENT_MODEL`이 없으면 외부 API 없이 정해 둔 말만 알아듣는 예시가 읽는다. 진짜 LLM으로 띄우려면 Bedrock을 부를 수 있는 AWS 프로필을 셸에만 불러온다. 키를 파일에 적지 않는다.

```bash
eval "$(aws configure export-credentials --profile <프로필> --format env)"
AGENT_MODEL=global.anthropic.claude-haiku-4-5-20251001-v1:0 docker compose up
```

LLM에는 한 말, 지금까지의 조건, 하던 일, 코디 예산만 보내고 이메일과 전화번호는 가린다. LLM을 부르는 말은 한 사람이 하루에 정한 횟수까지만 받는다(`server/app/agent/limit.py`). `AGENT_TALK=1`을 함께 주면 취향 요약을 보고 짧게 답하는 LLM을 한 번 더 동시에 부른다(`server/app/agent/talk.py`, 기본은 꺼짐).

로그인했고 행동 기록이 있으면 조건에 맞는 상품 안에서 순서만 취향에 맞춘다(`server/app/reco/personal.py`). LLM과 상관없이 늘 켜져 있다.

조건을 얼마나 맞게 고치는지는 아래 명령으로 잰다. 결과는 [docs/validation/chat.md](docs/validation/chat.md)에 있다.

```bash
cd server && uv run python -m experiments.chat
```

### 실제 상품 넣기

가상 입점사 상품 300개로 시작한다. 무신사·에이블리 상품은 로컬 브라우저에서 수집하고, 공개 라이선스 상품은 공급처의 파일에서 가져온다. [검증 결과](docs/validation/catalog-import.md)

#### 무신사·에이블리 상품

로컬에서 `server/`로 이동해 마이그레이션이 적용된 DB의 `DATABASE_URL`을 설정한다. 개발용 의존성과 Chromium을 설치한 뒤 분류와 상품 상세 주소를 지정한다. 예시는 아우터 두 개를 수집한다.

```bash
uv sync --locked
uv run playwright install chromium
mkdir -p data
uv run python -m app.catalog.marketplace outer https://www.musinsa.com/products/2516036 https://m.a-bly.com/goods/12663630/install
uv run python -m app.catalog.marketplace --export data/marketplace.json
```

파일에는 제목, 대표 이미지 주소, 판매가, 상세 이미지 주소 목록과 등록에 필요한 원본 URL·분류·수집일이 담긴다. 네 항목이 모두 있는 상품만 내보낸다. 동일한 상품을 다시 가져오면 기존 상품의 정보가 갱신된다. [배포용 가져오기](docs/tech/deploy.md)

#### 공개 라이선스 상품

신발·가방·모자와 화장품 약 1만 7천 개를 넣는다. 띄울 때 저절로 하지 않고, 안 해도 가상 입점사 상품 300개로 다 돌아간다. 원본과 사진은 `server/data/`에 두고 커밋하지 않는다(모두 합쳐 약 500MB).

원본부터 받는다.

```bash
mkdir -p server/data/amazon_berkeley_objects server/data/open_beauty_facts
```

```bash
(cd server/data/amazon_berkeley_objects && curl -fZ --remote-name-all "https://amazon-berkeley-objects.s3.amazonaws.com/listings/metadata/listings_{0,1,2,3,4,5,6,7,8,9,a,b,c,d,e,f}.json.gz" "https://amazon-berkeley-objects.s3.amazonaws.com/images/metadata/images.csv.gz")
```

```bash
(cd server/data/open_beauty_facts && curl -fO "https://static.openbeautyfacts.org/data/openbeautyfacts-products.jsonl.gz")
```

그다음 공급처마다 돌린다. 수집 → 사진 → 중복 제거와 등록(화장품은 전성분까지) → 태깅이 이어서 돌고, 끝에 출처별 건수가 나온다. 처음에는 사진을 받느라 신발·가방·모자는 몇 분, 화장품은 30분쯤 걸리고(사진 서버의 안내대로 한 장씩 받는다), 다시 돌리면 바뀐 것만 한다.

```bash
docker compose exec server uv run python -m app.catalog.ingest run amazon_berkeley_objects
```

```bash
docker compose exec server uv run python -m app.catalog.ingest run open_beauty_facts
```

- 중간에 실패하면 그 단계부터 다시 돌린다: `run <공급처> --from photos`(`collect`, `photos`, `register`, `tag`)
- 건수만 보기: `count`
- 애매한 짝 보기: `pairs`. 같으면 `same <공급처> <번호> <번호>`, 다르면 `different …`로 정하고 `run <공급처> --from register`로 반영한다
- 그 출처의 상품과 사진을 모두 내리기: `remove <공급처>`

공개 라이선스 상품은 가격 정보가 없어 찜까지만 된다. 무신사·에이블리 상품은 원본 판매 페이지로 연결한다. 센 수와 중복 기준은 [docs/validation/catalog-import.md](docs/validation/catalog-import.md)에 있다.

### 가상 사용자 실험

칸별 취향이 행동 몇 번 만에 맞히고 언제 틀리는지 가상 사용자로 잰다. Docker를 켜고 돌리면 시험용 PostgreSQL을 따로 띄웠다가 지운다(4~5분). 난수를 고정해 같은 결과가 나온다.

```bash
cd server && uv run python -m experiments.virtual_users
```

결과와 재는 방법은 [docs/validation/virtual-users.md](docs/validation/virtual-users.md)에 있다.

### 코디 조합 실험

Beam Search가 가장 좋은 코디를 얼마나 놓치는지와 응답 시간을 잰다. 마찬가지로 Docker만 켜져 있으면 된다. 놓친 비율은 늘 같게 나오고, 응답 시간은 잴 때마다 다르다. 시간을 잴 때는 다른 일을 돌리지 않는다.

```bash
cd server && uv run python -m experiments.outfit_beam
```

결과와 재는 방법은 [docs/validation/outfit-beam.md](docs/validation/outfit-beam.md)에 있다.

### 실제 상품만 보이기

시연처럼 가상 상품을 보이지 않으려면 `REAL_PRODUCTS_ONLY=1`을 서버, 워커, 배치에 모두 넣는다. 홈, 검색, 랭킹, 추천, 코디, 상세, 찜, 입어 보기에서 실제 상품만 나오고, 모자라도 가상 상품으로 채우지 않는다. 가상 상품은 DB에 그대로 있다. 켠 뒤에는 랭킹, 홈, 검색 색인의 배치를 한 번 돌린다.

장바구니와 결제는 거르지 않는다. 실제 상품은 우리가 팔지 않아서, 켜 두면 새로 담거나 테스트 결제를 할 상품이 없다.

### 입어 보기 이미지 워커

`docker compose up`이 서버와 따로 `worker`를 띄운다. 큐는 PostgreSQL의 `tryon_jobs` 표이고, 지금은 외부 API 없이 예시 그림을 그린다. 진짜 편집(#51)은 `server/app/tryon/editor.py`의 `edit`만 바꿔 끼운다. 워커는 코드를 고쳐도 저절로 다시 뜨지 않으니 `docker compose restart worker`를 한다.

### 렌즈

사진에서 옷을 알아보는 곳은 아직 예시다. 세로 사진은 늘 하의 한 벌, 가로 사진은 상의와 하의 두 벌, 배경과 다른 색이 없는 사진은 옷이 없다고 답한다. 색은 배경을 뺀 나머지에서 가장 넓은 색이다. 진짜 모델은 `server/app/tryon/lens.py`의 `read`만 바꿔 끼운다.

### 내 사진

올린 사진과 그 사진으로 만든 결과는 암호화해 DB에 둔다(`server/app/tryon/storage.py`). S3가 생기면(#34, #43) 이 파일에서 객체 키로 바꾼다.

- 키는 환경 변수 `PHOTO_KEY`(Fernet 키)로 받는다. 없으면 사진을 저장하지 않고 실패한다.
- 로컬에서는 `PHOTO_KEY`가 없으면 `compose.yaml`이 처음 한 번 키를 만들어 `photo_key` 볼륨에 두고 `PHOTO_KEY_FILE`로 읽는다. 키는 레포에 없다. `docker compose down -v`를 하면 DB와 함께 지워진다.
- 렌즈로 넣은 내 옷(`server/app/tryon/clothes.py`)의 사진도 동의, 형식, 암호화, 보관, 삭제가 같다. 옷을 지우거나 30일이 지나면 그 옷을 입혀 만든 결과도 함께 지운다.
- 올린 지 30일이 지난 사진과 결과는 1시간마다 지운다. 손으로 돌리려면 아래 명령을 쓴다. 배포에서는 `batch` 컨테이너가 같은 명령을 부른다.

```bash
docker compose exec server uv run python -m app.tryon.cleanup
```

### 테스트 결제

토스페이먼츠 테스트 모드를 쓴다. 실제 돈은 나가지 않는다. 레포 맨 위의 `.env`(커밋되지 않는다)나 셸에 키 두 개를 넣고 띄운다. 주문서형(결제위젯) 연동 키다. 없으면 결제 화면이 "지금은 결제할 수 없어요"라고 나오고 나머지는 그대로 된다.

| 환경 변수 | 무엇 |
| --- | --- |
| `TOSS_CLIENT_KEY` | 화면의 결제 수단을 그릴 때 쓰는 클라이언트 키 |
| `TOSS_SECRET_KEY` | 서버가 승인하고 취소할 때 쓰는 시크릿 키 |

- `test_`로 시작하는 키만 받는다. 실제 결제용 키를 넣으면 키가 없는 것으로 본다.
- 결제하기를 누르면 재고를 10분 동안 잡는다. 그 안에 끝나지 않은 결제의 재고와, 답을 받지 못한 승인과 취소는 1분마다 정리한다. 손으로 돌리려면 아래 명령을 쓴다. 배포에서는 `batch` 컨테이너가 같은 명령을 부른다.

```bash
docker compose exec server uv run python -m app.order.sweep
```

### 트렌드 판정

후보 키워드의 검색량을 네이버 데이터랩에서 받아 꾸준히 유행, 반짝 유행, 시즌을 가른다. 띄울 때 한 번 돌고, 그 뒤 하루에 한 번 돈다. 손으로 돌리려면 아래 명령을 쓴다. 배포에서는 `batch` 컨테이너가 같은 명령을 부른다.

```bash
docker compose exec server uv run python -m app.trend.batch
```

- 레포 맨 위의 `.env`(커밋되지 않는다)나 셸에 `DATALAB_CLIENT_ID`와 `DATALAB_CLIENT_SECRET`을 넣는다. 없으면 판정을 쉬고 마지막 판정을 그대로 둔다.
- 후보 키워드는 `server/app/trend/keywords.json`에 적는다. 지금 든 것은 예시다.
- `.env`에 `TREND_COLLECT=1`을 넣으면 Bluesky 글과 패션·뷰티 매체의 RSS를 모아 새 키워드 후보를 찾고, 검색량으로 확인된 것만 트렌드에 올린다([트렌드 알고리즘](docs/tech/trend.md)). 기본은 꺼져 있고 배포에서는 켠다. 돌리고 나면 `모은 글 → 거른 뒤 → 후보 → 확인` 수를 알려 준다.
- 검색량은 저장하지 않는다. 저장해도 되는 기간을 아직 확인하지 못했다([이용 조건](docs/tech/data-sources.md)).

과거로 돌아가 판정이 맞았을지 재는 백테스트는 명령 하나다. 재는 말은 `server/experiments/trend_cases.json`에 적는다. 기준과 재는 방법은 [docs/validation/trend-backtest.md](docs/validation/trend-backtest.md)에 있다.

```bash
cd server && uv run python -m experiments.trend_backtest
```

### 화장품 전성분

가상 입점사 화장품에는 지어낸 견본 전성분을 넣고 화면에 견본이라고 적는다. 확보한 제품 수에는 넣지 않는다. 실제 화장품의 전성분은 등록할 때 함께 들어간다. #113 전에 등록해 둔 DB라면 등록만 다시 돌린다.

```bash
docker compose exec server uv run python -m app.catalog.ingest run open_beauty_facts --from register
```

성분 이름 사전(`server/app/cosmetics/`의 `dictionary.py`, `inci.py`)이나 나누는 규칙(`parse.py`, `names.py`)을 고쳤으면 저장해 둔 전성분을 다시 묶는다.

```bash
docker compose exec server uv run python -m app.cosmetics.store
```

제품 수와 성분 이름을 묶은 비율은 아래 명령으로 센다. Open Beauty Facts의 JSONL 덤프 파일을 주면 DB에 넣지 않고 그 파일을 센다. 맞게 묶은 비율은 `--sample 200`으로 뽑은 표를 사람이 채점한 뒤 `--graded`로 계산한다.

```bash
docker compose exec server uv run python -m app.cosmetics.count
```

성분 추천의 응답 시간은 지금 DB에서 읽기만 해서 잰다. `--here` 대신 `--real`을 주면 받아 둔 원본을 시험용 PostgreSQL에 사진 없이 등록해서 재고, 아무것도 주지 않으면 흉내 낸 화장품으로 잰다. 둘은 Docker가 있는 `server/`에서 돌린다. 결과는 [docs/tech/cosmetics.md](docs/tech/cosmetics.md)에 있다.

```bash
docker compose exec server uv run python -m experiments.cosmetic_speed --here
```

추천 이유에 붙이는 논문은 `server/app/cosmetics/papers.py`에 있다. 고치거나 더했으면 PubMed 기록과 대조한다. 뜻이 맞는지는 초록을 직접 읽어 확인한다([대조한 결과](docs/validation/cosmetic-papers.md)).

```bash
cd server && uv run python -m experiments.cosmetic_papers
```

### 폴더

| 폴더 | 내용 |
| --- | --- |
| `server/` | FastAPI 서버. 모든 모듈이 함께 쓰는 형식은 `app/contract.py`에 있다 |
| `server/experiments/` | 추천 실험. 서버 실행에는 쓰지 않는다 |
| `deploy/` | 배포용 실행 구성, 배포·백업 스크립트, AWS 템플릿 |
| `web/` | React 화면. `src/api/schema.d.ts`는 서버의 OpenAPI에서 만든 타입이다 |
| `docs/` | 기획 문서(GitBook)와 ADR |
