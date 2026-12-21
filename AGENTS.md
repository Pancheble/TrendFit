# TrendFit

## 프로젝트

최신 트렌드 기반 AI 패션 커머스 플랫폼이다(크래프톤 정글 나만무). 옷·헤어·메이크업 쇼핑에 필요한 기능을 한곳에 모으고, 모든 기능이 하나의 개인 스타일 프로필을 공유한다. 기획 문서는 `docs/`에 있고 `docs/README.md`부터 읽는다.

## 기획과 찾기

그릴링, 찾기, 명세는 깔린 스킬(grill-with-docs, grill-me, to-spec, to-tickets)의 방식을 따른다.

## 문서 위치

- `docs/`는 GitBook 루트다. `docs/SUMMARY.md`에 있는 파일만 GitBook에 나온다.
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
| `size:m` | 한 구성 요소 안의 기능이나 버그 | Sonnet 5.5 (`claude-sonnet-5-5`) | medium |
| `size:l` | 계약, 여러 구성 요소에 걸치는 것, 설계 판단이 필요한 것 | Opus 5.5 (`claude-opus-5-5`) | medium |
| `size:x` | `size:l`보다 큰 것(긴 작업, 깊은 설계나 조사), 그릴링부터 PRD·티켓까지, 화면 시안, size 라벨이 없는 모든 것 | Fable 5.2 (`claude-fable-5-2`) | high |

- size 라벨이 없으면 `size:x`로 본다. 작은 모델로 띄우려면 라벨이 붙어 있어야 한다.
- 이슈가 아닌 일(그릴링, PRD, 티켓 만들기, 화면 시안)은 라벨이 없으니 `size:x`다.
- 메인 세션은 Fable 5.2로 연다. 하위 세션은 메인 세션보다 높은 모델로 띄울 수 없어서, 메인 세션이 Fable 5.2가 아니면 `size:x`와 Fable로 올리기를 못 한다. 그때는 낮은 모델로 대신 띄우지 말고 사람에게 알린다.
- `size:l`은 메인 세션의 모델이 아니라 Opus 5.5로 고정한다.
- 올릴지는 객관적 검사로 정한다: 포맷 검사, 타입 검사, 테스트, CI, 이슈의 완료 조건. 하위 세션이 "됐다"고 한 말이나 변경이 그럴듯해 보이는 것은 근거가 아니다.
- 검사에 떨어지면 같은 설정으로 다시 하지 않고 올려서 다시 띄운다. 먼저 effort를 한 칸 올리고, 그래도 떨어지면 모델을 한 단계 올린다: `size:s`는 Sonnet 5.5로, `size:m`은 Opus 5.5로, `size:l`은 Fable 5.2로. `size:x`는 더 높은 모델이 없으니 xhigh까지 올리고, 그래도 떨어지면 사람에게 알린다. 두 번 올려도 떨어지면 더 올리지 말고 사람에게 알린다(이슈가 잘못 쪼개졌거나 명세가 비어 있을 수 있다).
- low는 검색이나 확인을 건너뛰기 쉬워 쓰지 않는다.
- PR 본문에 한 줄로 기록한다: 크기, 실제로 돌린 모델과 effort, 시도 횟수, 올렸는지.
- 마일스톤이 끝나면 이 기록을 모아 표를 고칠지 제안한다. 바꾸는 것은 사람이 정한다.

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
| 범위 이름 | 구성 요소 이름. to-spec 뒤에 정해 여기에 적는다 |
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
| 라벨 | `type:*`(접두사마다), `ready-for-agent`. `size:s`·`size:m`·`size:l`·`size:x`(하위 세션의 모델을 정한다. 없으면 `size:x`). `area:*`와 `stage:*`는 to-spec 뒤에 만든다 |
| ready-for-agent | 사람 없이 에이전트가 바로 할 수 있는 이슈에만 붙인다 |
| 프로젝트 보드 | TrendFit: Todo, In Progress, In Review, Done |
| 브랜치 규칙 | `dev`: 삭제·강제 push 금지, PR 필수(승인 0), 한 줄 기록, `pr-title` 통과. `main`: 삭제·강제 push 금지, 한 줄 기록 |

- CI(포맷·타입·테스트)가 생기면 `dev` 브랜치 규칙의 필수 검사에 더한다.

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

### 화면

화면은 레포 루트의 `DESIGN.md`(잠긴 디자인 기준)를 따른다. 새 화면을 만들 때는 `hallmark` 스킬을 쓴다. 지금 단계의 방향은 `docs/idea.md`에 있다.

시안 흐름(ADR-0002):

- 디자인 페이지는 dev와 main 둘이다. 화면마다 시안 3~4개를 dev 디자인 페이지에 올리고, @Pancheble이 고른 하나만 main 디자인 페이지에 올린다.
- 시안은 데스크톱과 모바일 두 크기를 함께 낸다. 입력과 버튼은 샘플 데이터로 흉내 내고, 내부 동작은 만들지 않는다(ADR-0001).
- 상품 그림은 자체 일러스트나 스켈레톤만 쓴다. 레퍼런스 사이트에서는 화면 구성과 흐름만 참고하고 로고, 사진, 문구는 가져오지 않는다.
- 고르면 `docs/design-log.md`에 한 줄을 남긴다(화면, main 디자인 페이지 링크, 이유). 시안 HTML은 레포에 두지 않는다.
- 시안을 골라야 끝나는 이슈에는 `ready-for-agent`를 붙이지 않는다.
- main 디자인 페이지에 올라간 화면이 이후 개발의 화면 기준이다.

디자인 페이지(Claude 아티팩트의 Design 캔버스, 비공개로 시작하고 공유는 @Pancheble이 정한다):

- dev 디자인 페이지: https://claude.ai/artifact/ReDbmecTyv2qxL8CjEYaqQ (slug `c78d9cae-4f55-404a-a872-2e823e9c4cc3`). 화면마다 캔버스 페이지 하나, 시안마다 줄 하나(왼쪽 데스크톱, 오른쪽 모바일).
- main 디자인 페이지: https://claude.ai/artifact/MNjWYsLTjsagBMsQLiWANi (slug `a4ff96fa-bcd4-4813-ad1e-c7f1ea3d1ce7`). 고른 화면이 장면 순서로 위 줄(데스크톱), 아래 줄(모바일)에 있다.

시안 올리는 법(여러 세션이 같은 때에 올려도 서로 덮어쓰지 않는다):

1. 화면 id: `shell`(#8) `search`(#12) `coordi`(#13) `tryon`(#14) `feedback`(#15) `checkout`(#17) `home`(#10) `trend`(#18) `shop`(#11). 시작하기 전에 `describe_type`(slug `bcd2878f-a88d-4094-a616-8e39d8a5fd8a`)으로 Design 타입의 `artifact-type/reference/format.md`를 읽는다.
2. 자리는 미리 만들어 두었다. dev에는 `project/<화면 id>-<a|b|c|d>-<desktop|mobile>.dc.html`(데스크톱 1440 × 900, 모바일 390 × 844)이 빈 자리로 있으니 그 파일을 덮어쓴다. 시안은 a부터 채우고, 세 개면 d는 빈 자리로 둔다. 한 화면의 여러 상태(목록 → 상세, 입력 전 → 후)는 한 파일 안에서 `this.state`로 바꾼다.
3. `project/canvas.json`은 고치지 않는다(모든 세션이 같이 쓰는 파일이라 덮어쓰면 남의 자리가 사라진다). 시안 이름이 필요하면 파일의 `<title>`에 쓴다. 자리가 더 필요하면 메인 세션에 알린다.
4. 뼈대(헤더, 내비, 푸터, 자막 줄, "완성 예상 화면" 표시)는 main의 `project/shell-desktop.dc.html`, `shell-mobile.dc.html`에서 마크업과 `<style>`을 그대로 가져와 본문만 바꾼다. 글꼴은 `<helmet>`에 Pretendard 링크(뼈대 파일에 있다)를 둔다. 뼈대를 바꿀 게 있으면 메인 세션에 알린다.
5. 올릴 때는 `list_files`로 있는 파일을 본 뒤, `publish_files`에 dev slug, `mode: "patch"`, 자기 화면의 `.dc.html`만 넣는다. 충돌로 거절되면 `get_artifact`로 새 version을 받아 같은 파일을 그대로 다시 보낸다.
6. 올린 뒤 Chrome으로 `<dev 링크>#artboard-<파일 이름>`을 열어 두 크기가 깨지지 않는지 본다.
7. @Pancheble이 고르면 그 시안의 두 파일을 main의 `project/<화면 id>-desktop.dc.html`, `<화면 id>-mobile.dc.html`로 같은 방법(`mode: "patch"`, 그 두 파일만)으로 올리고, `docs/design-log.md`에 한 줄을 남긴다. main에서 다른 화면으로 가는 버튼은 `<a href="<화면 id>-desktop.dc.html">`(모바일은 `-mobile`)로 잇는다.

### Issue tracker

이슈와 PRD는 GitHub 이슈(`Pancheble/TrendFit`)에 둔다. See `docs/agents/issue-tracker.md`.

### Domain docs

single-context: 레포 루트의 `GLOSSARY.md`와 `docs/adr/`. See `docs/agents/domain.md`.
