# TrendFit

## 프로젝트

최신 트렌드 기반 AI 패션 커머스 플랫폼이다(크래프톤 정글 나만무). 옷·헤어·메이크업 쇼핑에 필요한 기능을 한곳에 모으고, 모든 기능이 하나의 개인 스타일 프로필을 공유한다. 기획 문서는 `docs/`에 있고 `docs/README.md`부터 읽는다.

## 기획과 찾기

그릴링, 찾기, 명세는 깔린 스킬(grill-with-docs, grill-me, to-spec, to-tickets)의 방식을 따른다.

## 문서 위치

- `docs/`는 GitBook 루트다. `docs/SUMMARY.md`에 있는 파일만 GitBook에 나온다. 공개 문서는 `docs/architecture/`, `docs/algorithms/`, `docs/design/` 세 분류로 관리한다. DB/API/공통 계약 변경 시 해당 설계 문서도 같은 PR에서 갱신한다.
- 개발 문서(`docs/NEXT.md`, `docs/idea.md`, `docs/adr/`, `docs/agents/`)는 `docs/SUMMARY.md`에 넣지 않는다. 용어집은 레포 루트의 `GLOSSARY.md`다.
- GitBook 웹에서는 문서를 고치지 않는다. 문서도 PR로 고친다(`dev`는 PR 필수라 GitBook의 push가 막힌다).

## 작업 방식

메인 세션은 허브다. 실제 작업은 이슈마다 따로 띄운 하위 세션에서 한다.

- 메인 세션은 구현하지 않는다. 다음 이슈를 고르고, 하위 세션을 띄우고, 결과를 확인한다. 화면 시안, 그릴링부터 PRD·티켓까지도 하위 세션에서 한다.
- 하위 세션은 이슈마다 새 워크트리에서 연다. 이슈 번호만 넘긴다(맥락은 이슈, PRD, ADR, AGENTS.md에 있다). PR을 여는 데서 끝난다.
- 메인 세션은 하위 세션의 보고를 믿지 않고 CI 결과와 변경 내용을 직접 확인한다. 직접 확인한 것과 보고로만 들은 것을 나눠 말한다.
- 확인에서 걸리는 것이 없으면 메인 세션이 묻지 않고 스쿼시 머지하고 알린다. 걸리는 것이 있으면 머지하지 않고 알린다.
- 머지되면 하위 세션은 보관하고, 워크트리와 로컬 브랜치는 지운다. 남은 워크트리와 브랜치가 있으면 알린다.
- 화면을 사람이 확인해야 하는 이슈는 결과만 돌려주는 하위 에이전트가 아니라 말을 걸 수 있는 별도 세션으로 연다.
- 메인 세션도 마일스톤이 끝나거나 길어지면 `/handoff`하고 새로 연다.
- PR 전에 포맷 검사, 타입 검사, 테스트를 전부 통과시킨다. 화면 작업은 DESIGN.md가 있으면 먼저 읽는다.

### 하위 세션의 모델과 effort

하위 세션을 띄울 때 이슈의 size 라벨을 보고 아래 표대로 모델과 effort를 지정한다.

| 크기 | 어떤 일 | 시작 모델 | 시작 effort |
|---|---|---|---|
| `size:s` | 문서, 설정, 한 파일 안의 분명한 수정 | Haiku 5.5 (`claude-haiku-5-5`) | medium |
| `size:m` | 한 구성 요소 안의 기능이나 버그 | Sonnet 5.6 (`claude-sonnet-5-6`) | medium |
| `size:l` | 계약, 여러 구성 요소에 걸치는 것, 설계 판단이 필요한 것, 긴 작업이나 깊은 조사, 그릴링부터 PRD·티켓까지, 화면 시안, size 라벨이 없는 모든 것 | Opus 5.6 (`claude-opus-5-6`) | medium |

- `size:x`는 지금 쓰지 않는다(2026-12-22 @Pancheble: Opus 5.6이 Fable 5.2보다 낫다). 라벨은 남겨 두되 새 이슈에 붙이지 않는다. 새 Fable 모델이 나오면 다시 쓸지 사람이 정한다.
- size 라벨이 없으면 `size:l`로 본다. 작은 모델로 띄우려면 라벨이 붙어 있어야 한다.
- 이슈가 아닌 일(그릴링, PRD, 티켓 만들기, 화면 시안)은 라벨이 없으니 `size:l`이다.
- 메인 세션은 Opus 5.6으로 연다. 하위 세션은 메인 세션보다 높은 모델로 띄울 수 없어서, 메인 세션이 Opus 5.6보다 낮으면 `size:l`과 Opus로 올리기를 못 한다. 그때는 낮은 모델로 대신 띄우지 말고 사람에게 알린다.
- `size:l`은 메인 세션의 모델이 아니라 Opus 5.6으로 고정한다.
- 올릴지는 객관적 검사로 정한다: 포맷 검사, 타입 검사, 테스트, CI, 이슈의 완료 조건. 하위 세션이 "됐다"고 한 말이나 변경이 그럴듯해 보이는 것은 근거가 아니다.
- 검사에 떨어지면 같은 설정으로 다시 하지 않고 올려서 다시 띄운다. 먼저 effort를 한 칸 올리고, 그래도 떨어지면 모델을 한 단계 올린다: `size:s`는 Sonnet 5.6으로, `size:m`은 Opus 5.6으로. `size:l`은 올릴 모델이 없으니 effort를 high, xhigh로 올린다. 두 번 올려도 떨어지면 더 올리지 말고 사람에게 알린다(이슈가 잘못 쪼개졌거나 명세가 비어 있을 수 있다).
- low는 검색이나 확인을 건너뛰기 쉬워 쓰지 않는다.
- PR 본문에 한 줄로 기록한다: 크기, 실제로 돌린 모델과 effort, 시도 횟수, 올렸는지.
- 마일스톤이 끝나면 이 기록을 모아 표를 고칠지 제안한다. 바꾸는 것은 사람이 정한다.

## 검사와 테스트

로컬에서 띄우는 방법은 `README.md`에 있다. 검사에는 [uv](https://docs.astral.sh/uv/)와 Node 24가 필요하고, 서버 테스트는 Docker가 켜져 있어야 한다(PostgreSQL을 스스로 띄우고 지운다). CI(`.github/workflows/ci.yml`)가 PR마다 같은 것을 돌린다.

| 어디서 | 처음 한 번 | 포맷 고치기 | 포맷 검사 | 타입 검사 | 테스트 |
|---|---|---|---|---|---|
| `server/` | `uv sync` | `uv run ruff format . && uv run ruff check --fix .` | `uv run ruff format --check . && uv run ruff check .` | `uv run mypy` | `uv run pytest` |
| `web/` | `npm ci` | `npm run format` | `npm run format:check` | `npm run typecheck` | `npm test` |

- **브라우저 시험**: `web/`에서 `npm run e2e`(처음 한 번 `npx playwright install chromium`). Docker로 전체를 띄워 시연 흐름을 돌린다. CI의 `e2e` job이 같은 것을 돌린다. 화면은 역할과 이름으로 찾고, 정해 둔 시간만큼 기다리지 않는다.

- **계약**: 서버의 요청·응답 형식을 바꾸면 `web/`에서 `npm run api:gen`을 돌려 `src/api/schema.d.ts`를 함께 커밋한다. 어긋났는지는 `npm run api:check`로 본다. 이 파일은 손으로 고치지 않는다.
- **공통 속성**: `server/app/contract.py`에만 정의한다. 다른 모듈은 여기서 가져다 쓴다.
- **DB 변경**: 모델을 고친 뒤 `server/`에서 `DATABASE_URL=postgresql+psycopg://trendfit:trendfit@localhost/trendfit uv run alembic revision --autogenerate -m "설명"`으로 마이그레이션을 만들고 내용을 확인한다. 둘이 어긋나면 테스트가 실패한다.
- **새 서버 테스트**: `server/tests/test_products.py`를 본보기로 삼는다. 진짜 PostgreSQL에 준비하고, API를 부르고, 응답만 확인한다.

## 다음 할 일 알려 주기

한 단계가 끝나면 보고 마지막에 "다음:"으로 시작하는 줄을 두고, 사람이 할 일과 부를 말을 그대로 복사해 쓸 수 있게 적는다. 다음 이슈 번호는 추측하지 말고 이슈 목록에서 찾는다. "다음 뭐 해?"라고 물으면 `docs/NEXT.md`와 이슈 상태를 보고 답한다.

| 끝난 것 | 다음 |
|---|---|
| project-bootstrap | Claude Code를 다시 열고 `docs/idea.md`에 이번에 만들 범위를 몇 줄 쓴 뒤 "그릴링부터 PRD, 티켓까지 하위 세션으로 해 줘" |
| PRD·티켓 하위 세션(`/grill-with-docs` → `/to-spec` → `/to-tickets`) | 용어집, ADR, PRD를 확인해 합치기 → "이슈 #<첫 번호> 하위 세션으로 해 줘" |
| 이슈 구현 | 결과를 확인해 합치고 하위 세션 보관, 워크트리·브랜치 지우기 → "이슈 #<다음 ready-for-agent 번호> 하위 세션으로 해 줘". 마일스톤의 이슈가 다 닫혔으면 "릴리즈 해 줘" → "다음 단계 PRD와 티켓 하위 세션으로 해 줘" |
| 마일스톤이 다 끝난 뒤 | 마지막 릴리즈에서 2주가 지났고 feat나 fix가 머지돼 있으면 "릴리즈 해 줘"를 제안한다 |
| 세션이 길어짐 | `/handoff` → 새 세션 |

## Git 규칙

| 항목 | 규칙 |
|---|---|
| 접두사 | feat, fix, docs, refactor, test, chore, ci, perf |
| 커밋 제목 | `접두사(범위): 요약`. 범위는 선택(소문자, 숫자, 하이픈). 요약은 한국어, 50자 안쪽(글자 수), 끝 마침표 없음 |
| 범위 이름 | `web`(화면 공통), `shop`(회원·상품·찜), `order`(장바구니·주문·결제·판매자), `catalog`(상품 데이터), `search`, `reco`(행동·취향·홈·랭킹), `outfit`(코디 조합), `tryon`(입어 보기), `trend`, `cosmetics`, `agent`(대화형 추천), `infra`(계약·CI·배포). `area:*` 라벨과 같다 |
| 커밋 본문 | 왜 바꿨는지. 마지막 줄에 `Refs #이슈` |
| 깨지는 변경 | 제목에 `!`, 본문에 `BREAKING CHANGE:` |
| 브랜치 이름 | `접두사/이슈번호-짧은-영문-설명` |
| 작업 단위 | 이슈 하나 = 세션 하나 = 브랜치 하나 = PR 하나 |

- 새 규칙은 2026-12-21 뒤의 커밋에만 적용한다. 그 전의 커밋, 브랜치는 고치지 않는다.
- Git 규칙을 바꾸면 같은 변경에서 `.githooks/commit-msg`와 PR 제목 검사도 새 규칙에서 다시 만들고, 맞는 예와 틀린 예로 확인한다.
- 이 레포를 새로 클론하면 `git config core.hooksPath .githooks`를 한 번 실행한다. 세션을 시작할 때 이 설정이 꺼져 있으면 켠다.
- 강제 push는 훅(`.claude/hooks/block-dangerous-git.sh`)과 브랜치 규칙이 막는다. 충돌은 `dev`를 작업 브랜치에 머지해서 푼다.
- 이 훅은 명령 글자 전체를 본다. 막힌 문자열이 든 PR 본문이나 예시는 `--body-file`이나 파일로 넘긴다.

## GitHub 규칙

| 항목 | 규칙 |
|---|---|
| 저장소 | `Pancheble/TrendFit`, 공개, MIT |
| 브랜치 | `dev`(기본 브랜치, PR이 들어감) + `main`(릴리즈 때만 빨리 감기로 올림) |
| 머지 방식 | 스쿼시 머지만. 머지하면 브랜치 삭제. 스쿼시 커밋의 제목은 PR 제목, 본문은 PR 본문 |
| 비밀 값 검사 | secret scanning과 push 보호를 켠다 |
| PR | 제목은 커밋 제목 형식. 본문은 `.github/pull_request_template.md`. 작업 중이면 초안 PR. `type:*` 라벨을 하나 붙인다(릴리즈 노트가 이것으로 묶인다) |
| PR 제목 검사 | `.github/workflows/pr-title.yml`(job 이름 `pr-title`) |
| 라벨 | `type:*`(접두사마다), `ready-for-agent`. `size:s`·`size:m`·`size:l`(하위 세션의 모델을 정한다. 없으면 `size:l`). `size:x`는 지금 쓰지 않는다. `area:*`(구성 요소, 범위 이름과 같음). `stage:1`~`stage:5`(단계, 마일스톤과 같음) |
| ready-for-agent | 사람 없이 에이전트가 바로 할 수 있는 이슈에만 붙인다 |
| 프로젝트 보드 | TrendFit: Todo, In Progress, In Review, Done |
| 브랜치 규칙 | `dev`: 삭제·강제 push 금지, PR 필수(승인 0), 한 줄 기록, `pr-title`·`server`·`web`·`contract`·`e2e` 통과. `main`: 삭제·강제 push 금지, 한 줄 기록 |

- `server`, `web`, `contract`, `e2e`는 `.github/workflows/ci.yml`의 job 이름이다. job을 더하거나 이름을 바꾸면 `dev` 브랜치 규칙의 필수 검사도 함께 고친다.

## 버전 규칙

| 항목 | 규칙 |
|---|---|
| 방식 | 유의적 버전 태그 `vX.Y.Z` |
| 올리는 법 | feat는 Y, fix는 Z, 깨지는 변경은 X. 1.0 전에는 깨지는 변경도 Y |
| 언제 | 마일스톤이 남아 있는 동안: 마일스톤의 이슈가 다 닫히면. 마일스톤이 다 끝난 뒤: 2주마다 확인해서 마지막 릴리즈 뒤 feat나 fix가 머지됐으면 내고, 없으면 건너뛴다 |
| 바로 내는 것 | 보안 문제나 심각한 버그 수정은 기다리지 않고 그것 하나로 Z를 올려 낸다 |
| 모아서 내는 것 | 깨지는 변경은 다음 정기 릴리즈에 모은다 |
| 릴리즈 노트 | `gh release create vX.Y.Z --generate-notes`. `.github/release.yml`이 `type:*` 라벨별로 묶는다(기능, 수정, 문서, 그 밖에) |
| 패키지 파일의 버전 | 건드리지 않는다 |

"릴리즈 해 줘"를 받으면:

1. 마지막 태그 뒤에 머지된 PR을 보고 올릴 자리를 정한다. feat나 fix가 하나도 없으면 낼 것이 없다고 알린다.
2. 릴리즈 노트를 미리 보여 주고 확정받는다.
3. `main`에는 PR을 열지 않는다. `git push origin dev:main`으로 빨리 감기한다. 빨리 감기가 안 되면 멈추고 사람에게 알린다.
4. 그 커밋에 태그를 찍어 push한 뒤 `gh release create`를 돌린다(태그가 없으면 `gh`가 기본 브랜치 `dev`의 맨 끝에 태그를 만든다).

릴리즈 주기는 사람에게 알려 주는 기준이다. 자동으로 내지 않는다.

## Agent skills

스킬은 `.agents/skills/`에 있고 `.claude/skills`가 그 폴더를 가리킨다.

### Issue tracker

이슈와 PRD는 GitHub 이슈(`Pancheble/TrendFit`)에 둔다. See `docs/agents/issue-tracker.md`.

### Domain docs

single-context: 레포 루트의 `GLOSSARY.md`와 `docs/adr/`. See `docs/agents/domain.md`.
