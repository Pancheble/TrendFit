# Table of contents

* [TrendFit 문서 홈](README.md)

## 아키텍처

* [시스템 아키텍처](architecture/SYSTEM.md)
* [데이터 파이프라인](architecture/DATA_PIPELINE.md)
  * [공급처 및 수집 경로](architecture/reference/DATA_SOURCES.md)
  * [상품 수집 검증](architecture/reference/catalog-import.md)
* [배포·운영](architecture/DEPLOY.md)

## 알고리즘

* [개인화 엔진](algorithms/PERSONALIZATION.md)
  * [가상 사용자 실험](algorithms/validation/virtual-users.md)
* [코디 조합](algorithms/OUTFIT.md)
  * [Beam Search 실험](algorithms/validation/outfit-beam.md)
* [트렌드 판정](algorithms/TREND.md)
  * [트렌드 백테스트](algorithms/validation/trend-backtest.md)
* [화장품 성분 추천](algorithms/COSMETICS.md)
  * [논문 근거 대조](algorithms/validation/cosmetic-papers.md)
* [LLM 입력·대화 조건](algorithms/LLM_INPUTS.md)
  * [대화 조건 정확도](algorithms/validation/chat.md)

## 설계

* [제품 기획·기능 명세](design/PRODUCT.md)
* [ERD](design/ERD.md)
* [API 명세](design/API.md)
* [데이터 계약](design/DATA_CONTRACT.md)
* [MVP 일정·검증 목표](design/ROADMAP.md)
  * [기획 결정·리뷰 이력](design/reference/PROJECT_HISTORY.md)
  * [발표 구성안](design/reference/PRESENTATION.md)
