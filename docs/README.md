# TrendFit 문서

TrendFit은 옷·헤어·메이크업 쇼핑과 AI 스타일링을 하나의 상품 카탈로그 및 개인 스타일 프로필로 연결하는 서비스다. 입어 보기에서 무엇을 남기고 바꿨는지 기억해 다음 추천에 반영하고, 사용자가 추천 근거를 고치거나 지울 수 있게 한다.

## 핵심 문서

| 분류 | 문서 | 쓰는 때 |
| --- | --- | --- |
| 아키텍처 | [시스템 아키텍처](architecture/SYSTEM.md) | 구성 요소·실행 환경·장애 대응 확인 |
| | [데이터 파이프라인](architecture/DATA_PIPELINE.md) | 수집·태깅·색인·데이터 규모 확인 |
| | [배포·운영](architecture/DEPLOY.md) | 배포·복구·비용 확인 |
| 알고리즘 | [개인화](algorithms/PERSONALIZATION.md) · [코디](algorithms/OUTFIT.md) · [트렌드](algorithms/TREND.md) · [화장품](algorithms/COSMETICS.md) · [LLM 입력](algorithms/LLM_INPUTS.md) | 알고리즘 설계와 실험 |
| 설계 | [제품 기획·기능 명세](design/PRODUCT.md) | 기능 범위 및 사용자 흐름 합의 |
| | [ERD](design/ERD.md) / [전체 그림](design/ERD.svg) | DB 관계·스키마 확인 |
| | [API 명세](design/API.md) | FE/BE 요청·응답·인증 합의 |
| | [데이터 계약](design/DATA_CONTRACT.md) | AI·데이터·서버 모듈 입출력 합의 |
| | [MVP 일정·검증 목표](design/ROADMAP.md) | 우선순위·담당 제안·측정 계획 |

세부 자료는 각 상위 문서 아래에 있다. [목차](SUMMARY.md)에서 찾거나, 다음 링크를 사용한다.

- [데이터 이용 조건 및 SNS 조사](architecture/reference/DATA_SOURCES.md), [상품 수집 실험](architecture/reference/catalog-import.md)
- 알고리즘별 검증: [가상 사용자](algorithms/validation/virtual-users.md), [코디](algorithms/validation/outfit-beam.md), [트렌드](algorithms/validation/trend-backtest.md), [대화](algorithms/validation/chat.md), [화장품 논문](algorithms/validation/cosmetic-papers.md)
- [기획 결정·리뷰·변경 기록](design/reference/PROJECT_HISTORY.md), [발표 구성안](design/reference/PRESENTATION.md)

## 협업 시 읽는 순서

1. [제품 기획·기능 명세](design/PRODUCT.md)와 [MVP 일정](design/ROADMAP.md)에서 이번 작업 범위를 확인한다.
2. 구현 이슈에서 변경될 데이터 모델, API, 모듈 간 입출력을 확인한다.
3. 코드와 관련 문서를 같은 PR에서 갱신하고 테스트한다. 전체 문서를 먼저 다시 설계할 필요는 없다.

현행 구현은 코드·마이그레이션·FastAPI OpenAPI가 기준이다. ERD/API/데이터 계약은 2026-12-29 KST 확인 시점의 코드 스냅샷이며, 이후 관련 변경에서 같이 갱신한다.

## 문서 표기

- [결정] 팀 합의 / [제안] 팀 합의 전 / [미정] 아직 미결정 (표기 없으면 제안)
- P0 MVP·발표 필수 / P1 추가 희망 / P2 확장
- S 하루 이내 / M 2~3일 / L 1주 / XL 1주 이상 (공수 추정)
- 측정 전 수치와 목표는 가설이다. 샘플 구현, 목표 구성, 실제 검증을 구분한다.

개발 절차와 용어는 [AGENTS.md](../AGENTS.md), [GLOSSARY.md](../GLOSSARY.md), [NEXT.md](NEXT.md), [ADR](adr/)에 유지한다. GitBook에는 개발 전용 파일을 노출하지 않는다.

기존 링크나 이슈의 이전 문서 경로는 [재정리 전 문서](https://github.com/Pancheble/TrendFit/tree/386d3f5010a1a90538e4982da576c7e7199a8f5f/docs)에서도 확인할 수 있다.
