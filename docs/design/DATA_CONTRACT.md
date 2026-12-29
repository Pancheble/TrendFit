# TrendFit — 모듈 간 데이터 계약서 (Data Contract)

> 기준: [dev @ 386d3f5010a1](https://github.com/Pancheble/TrendFit/tree/386d3f5010a1a90538e4982da576c7e7199a8f5f) · 2026-12-29 KST · 코드 정적 확인.
> 현재 계약과 향후 제안을 구분한다. 예시 값은 설명용이며 실데이터가 아니다.

## 1. 이 문서의 역할

ERD는 DB에 무엇을 어떻게 저장하는지, API 명세는 클라이언트가 어떤 요청/응답을 사용하는지, 데이터 계약은 **각 모듈이 어떤 형태와 의미의 데이터를 생산하고 소비하는지**를 정한다. 특히 상품 수집 → 태깅 → 검색/추천 → 코디 구성 → 가상 피팅이라는 흐름에서 필드 의미가 일치해야 한다.

| 데이터 | 생산자 (변경 책임) | 소비자 | 현재 계약 원본 |
|---|---|---|---|
| 상품 기본 정보·원본 출처 | catalog | search, reco, outfit, shop, cosmetics, tryon | `catalog/models.py`, `contract.py` |
| 공통 속성·임베딩 | catalog/tagging | search, reco, outfit | `contract.py`, `catalog/tagger.py` |
| 트렌드 키워드·점수 | trend | 홈·코디·트렌드 UI | `trend/keywords.py`, `trend/models.py` |
| 검색 조건·검색 문서 | search | web, agent | `search/reader.py`, `search/index.py` |
| 행동 로그·선호도 | shop/order/tryon → reco | 랭킹·홈 추천 | `reco/log.py`, `reco/models.py` |
| 개인화 추천 후보·근거 | reco | web | `reco/llm.py`, `reco/router.py` |
| 코디 구성·수정 | outfit | web, agent, tryon | `outfit/router.py`, `outfit/compose.py` |
| 자연어 조건 변경 | agent | search, outfit, web | `agent/change.py`, `agent/router.py` |
| 피팅 작업·결과 | tryon API → worker | web | `tryon/models.py`, `tryon/worker.py` |
| 성분·화장품 조건 | catalog/cosmetics | cosmetics, web | `cosmetics/models.py`, `cosmetics/conditions.py` |
| 결제·주문 상태 | order | web, reco | `order/models.py`, `order/payment.py` |

경로는 모두 `server/app/` 기준이다. 담당자는 모듈 책임을 기준으로 팀 내에서 지정한다. 현재 GitHub 담당자나 실제 운영 데이터의 SLA를 추정하지 않는다.

## 2. 공통 규칙 (현재)

| 항목 | 계약 |
|---|---|
| 식별자 | 상품·회원·코디·작업 등 내부 식별자는 UUID. JSON에서는 문자열. 공급처 상품 번호와 내부 product_id는 구분 |
| 날짜/시간 | 날짜는 YYYY-MM-DD, 시간은 시간대가 포함된 ISO 8601 사용. 행동 조회 중복 제거의 하루는 UTC 기준 |
| 금액 | KRW 정수. 가격 미확인은 null, 0원으로 대체하지 않음. 모델 비용은 USD(별도 필드) |
| 수량 | 개수 정수, 재고는 0 이상. 위치(position)는 1부터 |
| 측정 단위 | 신체·의류 측정 cm, 신발 mm, elapsed_ms는 밀리초, 이미지 바이너리 크기는 byte |
| 범주 | 정해진 enum의 영문 소문자 사용. 한글 표시명은 UI 변환 책임 |
| 미확인 값 | 모르는 단일 속성은 null, 복수 속성은 빈 목록. 추측한 값 또는 빈 문자열로 바꾸지 않음 |
| Pydantic 공용 모델 | ContractModel: extra=forbid, frozen=True. 미정의 키와 허용 enum 외 값은 거부. 모든 독립적인 API 모델에 똑같이 이 설정이 적용된다고 가정하지 않음 |
| 데이터 권위 | DB의 상품·재고·결제 상태가 권위값. OpenSearch는 파생 인덱스, 프론트의 입력 가격/상태는 신뢰하지 않음 |
| 파생 데이터 | 상품 원본과 태깅, 임베딩, 검색 인덱스, 추천 결과는 구분. 모델 ID·출처·계산 시점 보존 |
| 비밀정보 | 인증 쿠키·비밀번호·실사용자 사진·외부 API 키는 계약 예시나 로그, PR에 기록하지 않음 |

### 2.1 공통 enum (현재, contract.py)

| 타입 | 허용 값 |
|---|---|
| ProductKind | real, virtual_seller, synthetic |
| Category | outer, top, bottom, dress, shoes, bag, hat, lip, skincare, haircare |
| ColorName | black, white, gray, beige, brown, khaki, navy, blue, green, yellow, orange, red, pink, purple |
| Fit | slim, regular, oversized |
| Pattern | solid, stripe, check, dot, floral, graphic |
| Length | short, regular, long |
| Material | cotton, linen, wool, denim, leather, faux_leather, polyester, nylon, fleece |
| Mood | minimal, casual, street, formal, romantic, sporty, vintage |
| SkinType | dry, oily, combination, sensitive |

ProductKind: real = 실제 공급처 상품, virtual_seller = 가상 입점사 상품(구매 처리 대상), synthetic = 부하 테스트 데이터(서비스 화면/검색·추천 제외). 데이터 양과 성능을 발표할 때 종류별 수를 섞지 않는다. SkinType은 사용자 선택 및 화장품 추천 순서에만 사용하고 상품 속성이나 절대적인 필터로 쓰지 않는다.

### 2.2 StyleItem — 카탈로그 ↔ AI 모듈 공통 객체 (현재)

| 필드 | 타입 / 조건 | 의미 |
|---|---|---|
| product_id | UUID, 필수 | 정규화된 내부 상품 ID |
| attributes.category | Category, 필수 | 상품 분류 |
| attributes.color | Color 또는 null | 대표 색; name, l, a, b |
| attributes.fit/pattern/length | 각 enum 또는 null | 핏/패턴/길이 |
| attributes.materials/moods | enum 배열, 기본 [] | 소재/무드 |
| embeddings | Embedding 배열, 기본 [] | 아직 생성 전이면 [] |
| embeddings[].model | 길이 1 이상 문자열 | 임베딩 모델 식별자 |
| embeddings[].vector | 길이 1 이상 숫자 배열 | 모델이 만든 벡터 |

Color의 Lab 수치: L은 0~100, a/b는 -128~127. 벡터 비교는 **같은 모델과 같은 차원** 사이에서만 한다. 현재 공용 모델은 차원 고정이나 정규화를 강제하지 않으므로 실제 임베딩 모델 도입 전 별도 검증을 추가해야 한다.

```json
{
  "product_id": "11111111-1111-4111-8111-111111111111",
  "attributes": {
    "category": "outer",
    "color": {"name": "black", "l": 8.0, "a": 0.1, "b": -0.4},
    "fit": "regular",
    "pattern": "solid",
    "length": null,
    "materials": ["wool"],
    "moods": ["minimal"]
  },
  "embeddings": []
}
```

원본: [contract.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/contract.py)

## 3. 전체 데이터 흐름 (현재)

```mermaid
flowchart TD
  A[공급처 원본 파일 / 상품 등록] --> B[수집·정규화·중복 제거]
  B --> C[(products / 원본 상품 테이블)]
  C --> D[속성 태깅 및 임베딩]
  D --> C
  C --> E[OpenSearch 인덱스]
  Q[자연어 질의] --> F[SearchConditions / Change]
  F --> E
  E --> G[검색 결과 / DB 재확인]
  T[트렌드 글·키워드 수집] --> U[DataLab 검증 및 트렌드 판정]
  U --> V[(trends)]
  C --> R[랭킹·취향·홈 추천]
  L[(actions)] --> R
  V --> R
  V --> O[코디 조합]
  C --> O
  R --> W[웹]
  G --> W
  O --> W
  O --> J[(tryon_jobs)]
  P[사용자 사진·내 옷] --> J
  J --> K[가상 피팅 워커]
  K --> W
  C --> H[화장품 성분 정규화·추천]
  H --> W
  W --> L
```

이 그림은 코드의 데이터 의존 관계이지 별도 마이크로서비스나 메시지 큐의 배포 완료를 의미하지 않는다. 현재 PostgreSQL과 동일 앱 모듈 호출 중심이며, 피팅 워커는 DB 작업을 소비한다.

## 4. 상품 수집 → 정규화 → 태깅

### 4.1 원본 레코드 (현재)

생산자: 공급처별 reader / 수집 CLI. 소비자: 사진 작업·중복 제거·상품 등록.

| 필드 | 타입 | 규칙 |
|---|---|---|
| source_id | string, PK (공급처별 테이블) | 공급처 내부 ID. UUID product_id와 다름 |
| data | ItemData JSONB 또는 null | 폐기된 레코드는 null 가능 |
| dropped | string 또는 null | 제외/사라짐 사유 |
| source_url | string | 공급처 원본 링크 |
| fetched_on | date | 받아온 파일 기준 수집 일자 |
| signature | string 또는 null | 이미지 지문 |
| photo_error | string 또는 null | 사진 수집 실패 사유 |
| product_id | UUID 또는 null | 중복 통합 후 등록 상품 연결 |

ItemData: name, brand, description, category, color, materials, model, quantity, ingredients, photo, photo_url. nullable 및 기본값은 원본 Pydantic 모델에 따른다. 원본 공급처 상품에는 모르는 가격이나 사이즈를 만들어 넣지 않는다. 다른 수집 채널인 marketplace의 CatalogEntry 및 가상 상품 등록은 별도 공급처 모델을 사용한다.

수집 단계: collect → photos → register → tag. 공급처별 재실행, 변경된 레코드만 갱신, 사진 변경 시 signature 초기화. 수집 건수가 이전의 절반 미만이면 불완전 파일 가능성 때문에 실패 처리한다. 404 이미지 오류는 정보 변경 전 반복 다운로드하지 않는다.

### 4.2 정규 상품 (현재)

주요 저장 필드: products.id, kind, name, brand, description, attributes, source, license, source_url, fetched_on, price, list_price, seller_id, image_url, detail_image_urls. 전체 컬럼 및 nullability는 ERD 문서 참조.

- price는 양의 KRW 정수 또는 null, list_price가 있으면 정가와 판매가 관계를 유지한다. virtual_seller는 판매 가격이 있어야 한다.
- product_sizes는 (product_id, size) 복합 키이고 재고 stock은 0 이상이다.
- 상품 실측 JSON: length, shoulder, chest, sleeve, waist, hip, thigh, rise. 의류 실측의 chest/waist/hip/thigh는 단면 cm. 사용자 신체 둘레와 그대로 비교하지 않는다.
- 이미지 출처 및 이용 조건은 출처별로 보존한다. 문서화만으로 크롤링/상업 이용 허가를 확보한 것은 아니다.

### 4.3 태깅 입력·출력 (현재)

입력 Source = 상품명/설명 text + image bytes 또는 null. Meter는 누적 비용(cost_usd)을 전달. 모델 출력은 출처(image/text)별 Reading이며, 각 속성은 Guess(value, confidence 0~1) 또는 null.

```json
{
  "text": {
    "category": null,
    "color": {"value": "black", "confidence": 0.95},
    "fit": null,
    "pattern": null,
    "length": null,
    "materials": {"value": ["wool"], "confidence": 0.9},
    "moods": null
  }
}
```

병합: 수동 > 등록 값 > 자동, 소재는 텍스트 우선, 그 외 이미지 우선. 자동 결과는 비어 있는 속성만 채우며 confidence 0.7 미만 또는 출처 간 충돌은 검토 대상(tag_reviews)으로 남긴다. 태깅 작업 이력은 tag_runs에 모델/비용/소요 시간/실패 등을 남긴다. 모델과 입력 fingerprint가 같으면 재처리 비용을 줄인다.

현재 모델은 sample-1: 단어/대표 색 중심의 예시 로직, sample-text 64차원·sample-image 60차원 예시 임베딩. **의미 기반 학습 모델의 정확도나 실제 임베딩 성능을 나타내지 않는다.**

원본: `catalog/models.py`, `catalog/ingest.py`, `catalog/tagger.py`, `catalog/tagging.py`, `catalog/marketplace.py`.

## 5. 검색 인덱스 ↔ 검색 및 AI 대화

### 5.1 검색 조건 (현재)

SearchConditions:
- 배열: categories(Category), kinds(상품 종류 표현), colors(ColorName), fits, patterns, lengths, materials, moods. 기본 []는 해당 조건 없음.
- min_price / max_price: 정수 0~1,000,000,000 또는 null (min ≤ max).
- text: 문자열, 최대 200자.
- 자연어 해석 결과 Reading은 conditions 및 ignored를 반환한다. 실제 상품 ID나 이름을 만들어 반환하지 않는다.
- 해석 실패(3초 제한 등)는 원래 문장을 text로 사용하는 폴백이 있다.

```json
{
  "categories": ["outer"],
  "kinds": [],
  "colors": ["black"],
  "fits": [],
  "patterns": [],
  "lengths": [],
  "materials": [],
  "moods": [],
  "min_price": null,
  "max_price": 80000,
  "text": ""
}
```

주의: 검색 조건의 kinds는 상품의 ProductKind(real/virtual_seller/synthetic)가 아니라 검색 인덱스의 종류/세부 의류 유형이다. 소비자는 `search/reader.py`와 `outfit/listen.py`의 타입을 확인한다.

### 5.2 검색 인덱스 (현재)

OpenSearch 문서의 _id = product UUID. 이름/브랜드/설명/가격/카테고리/kinds/color/fit/pattern/length/materials/moods를 색인한다. 동적 필드는 strict, Nori 분석기를 사용하며 인덱스 설정 fingerprint 및 alias 전환을 적용한다. 임베딩 모델을 지정한 경우에만 벡터 필드를 사용하도록 설계되어 있으나 현재 `EMBEDDING=None`이다.

- hard 조건: 종류, 카테고리, 색상, 가격 및 적용되는 경우 재고. 결과의 실제 DB 상태를 다시 확인.
- soft 조건: 핏/패턴/길이/소재/무드는 순위에 반영.
- 검색은 최대 1,000건 범위, 페이지 48개. 응답 items, total, real_total, capped, brands, loose를 이용한다.
- 합성 상품은 일반 검색 인덱스에서 제외. DB가 권위값이고 인덱스 장애/갱신 지연을 실제 재고의 변화로 해석하지 않는다.

원본: `search/reader.py`, `search/index.py`, `search/engine.py`, `search/router.py`.

## 6. 트렌드 수집 → 트렌드 판정 → 추천

| 데이터 | 타입/의미 |
|---|---|
| Post | body(최대 5000자), hashtags 배열, posted_at. DB에 source와 해시 기반 중복 식별 추가 |
| Keyword | name(길이 1~50), words(1~5개), products(상품 검색 표현 배열) |
| FoundKeyword | name, found_at. 발견된 후보 키워드 |
| Trend.keyword | 정규 트렌드 키워드 |
| Trend.type | steady, flash, season, none |
| Trend.score | 0~100 |
| Trend.reason | 판정 사유 |
| Trend.year_on_year | 전년 대비 값 또는 null |
| Trend.week | date, 주 기준 |
| Trend.judged_at | 판정 시각 |

소비자 계약:
- 최근 게시물에서 후보를 찾고 DataLab을 사용하여 검증한다. 최근 14일 후보 집계; Bluesky/RSS 게시물 30일 보존. Instagram/TikTok은 기본 비활성(활성 전 공급처 권한/보존 규칙 확인).
- 글 원문/해시 기반 중복 제거 및 광고 제외; 개인 작성자 식별을 저장하는 계약이 아니다.
- DataLab 원시 검색량 시계열은 영구 저장하지 않는다. 요청 실패 시 이전 판정을 유지할 수 있다. 그래프 points는 week, value이며 계절 영향을 조정한 평균 100 기준 상대값이지 절대 검색량이 아니다.
- 홈 및 코디는 steady/flash를 활용. 트렌드 목록에는 season도 들어가며 none 제외.
- 현재 상품 연결은 키워드·상품명 및 검색 표현 중심이다. **트렌드 특징 벡터를 학습해 자동 매칭하는 계약은 아직 구현된 것으로 볼 수 없다.**

```json
{
  "keyword": "롱코트",
  "type": "steady",
  "score": 78,
  "reason": "설명용 예시",
  "year_on_year": null,
  "week": "2026-12-28",
  "judged_at": "2026-12-28T12:00:00Z"
}
```

원본: `trend/collect.py`, `trend/found.py`, `trend/keywords.py`, `trend/judge.py`, `trend/models.py`, `trend/router.py`, `trend/related.py`.

## 7. 행동 로그 → 취향 및 개인화 추천

### 7.1 Action(현재 DB append-only)

```json
{
  "user_id": "22222222-2222-4222-8222-222222222222",
  "kind": "view",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "detail": {"from": "search", "position": 1},
  "dedup_key": "view:11111111-1111-4111-8111-111111111111:2026-12-28:search",
  "created_at": "2026-12-28T12:00:00Z"
}
```

| kind | detail |
|---|---|
| view | from(화면), position(1부터) 선택 |
| wish / unwish | 추가 데이터 필수 아님 |
| cart_add / cart_change / cart_remove | size, quantity(추가·변경 후 줄의 수량, 삭제는 삭제한 수량) |
| purchase / purchase_cancel | order_id, size, quantity |
| swap | swap_id, slot, before(선택/null), after, kept(다른 슬롯 map), elapsed_ms(선택); before_sold_out 가능 |
| only_this_time / awkward_revert | swap_id로 참조 |

ViewFrom: home_popular, home, search, chat, list, ranking, trend, outfit, tryon, cosmetics, wishlist.

- product_id는 논리 상품 참조(삭제/행동 의미 보존, 물리 FK 없음).
- dedup: (user_id, dedup_key) unique; view는 사용자/상품/UTC 날짜/출처. 구매/취소는 kind:order_id:product_id:size.
- 로그는 본 작업 트랜잭션의 savepoint로 시도하고 로그 기록 실패가 찜/장바구니/주문 성공을 뒤집지 않도록 한다. DB trigger로 UPDATE를 거부한다. 따라서 로그의 완전한 무손실 전송을 보장하는 계약은 아니다.
- slot: outer, top, bottom, dress, shoes, bag, hair, lip. after/before는 상품/내 옷 UUID 문자열 또는 헤어 값 등 슬롯에 따라 의미가 다르다.
- 옷 교체에서 사용자가 그대로 둔 슬롯은 취향으로 학습하지 않으며 일회성/어색함 되돌리기를 반영한다.

### 7.2 취향 및 랭킹 (현재)

slot_preferences 키 = user_id, slot, attribute, value. score -1~1, confidence 0~1. 주의: preference의 특징 키 material/mood는 단수이고 Attributes.materials/moods는 복수 컬렉션이다.

취향 증거의 시간 감쇠 반감기는 30일. 랭킹의 인기 점수는 각 행동을 가중 합산하고 prior를 사용한다. 현재 추천 코드의 가중치는 실험 기준선이며 모델 평가 결과가 아니다. forgotten_evidence는 product:, swap:, owned: 등 근거 식별자로 개인화에서 잊을 증거를 지정한다.

### 7.3 추천 후보 → LLM → 홈 UI (현재)

LLM 순서 결정 입력은 후보 번호, 공통 속성, 슬롯, 인기도·소유 옷 유사도, 번호가 붙은 취향 단서(행동/슬롯/강도/선택·제외 속성). 상품 ID·실제 이름·이메일·사진·원문은 넘기지 않는 구조다.

출력 계약 예시, 번호는 1부터:

```json
{"order": [{"candidate": 3, "evidence": [1, 2]}, {"candidate": 1, "evidence": []}]}
```

서버가 번호를 실제 후보/근거와 매핑하고 범위·중복 등 검증. 현재 llm.py는 sample-1 구현이며 외부 LLM 평가를 완료했다는 뜻이 아니다. 홈 응답은 popular/tabs 및 Pick(product, reasons, trend) 중심; 근거는 UI용 Evidence로 변환한다. homes/home_items/home_orders에 추천 결과/모델·비용·토큰 등을 기록한다.

원본: `reco/log.py`, `reco/models.py`, `reco/preference.py`, `reco/ranking.py`, `reco/home.py`, `reco/llm.py`, `reco/router.py`.

## 8. 코디 조합 및 대화형 AI

### 8.1 코디 조합 (현재)

Compose 입력: pinned(고정 상품 UUID 목록), budget(총액 KRW 또는 null), seen(이미 본 구성). 출력 ComposedOut: items, total, available_total. 생성한 미저장 코디에 DB ID나 모델 호환성 점수가 있다고 가정하지 않는다.

조합 슬롯: outer, dress, top, bottom, shoes, bag, lip. dress와 top/bottom은 함께 배치하지 않는다. 현재 후보 100, beam width 20, 결과 5를 사용하는 규칙 기반 조합 코드다. 학습된 호환성 모델(OutfitTransformer 등)은 별도 후속 평가 대상으로 본다.

코디 수정 Talk: items, pinned, budget, seen, said, wants. 응답에는 items, pinned, budget, total, available_total, changed, reply, options가 포함된다. 저장 시 실제 저장 ID를 사용하며 Edited에는 클라이언트가 제시한 UUID와 items가 있다.

### 8.2 AI 대화 → 조건 변경 (현재)

클라이언트 ChatIn에 이전 conditions, outfit, tool을 전달하며 said, offset, shown(최대 500개), pick(선택 UUID) 등으로 이어간다. 서버에 대화 이력을 저장하는 테이블은 없다. Tool은 products/outfit만 지원하고 화장품은 별도 cosmetics 경로다.

LLM 해석기가 반환하는 Change의 형태:
- tool: products 또는 outfit
- 상품 변경: reset, clear(조건 그룹), remove, replace, add(각 SearchConditions), unused
- 코디 변경: outfit.reset, release(카테고리), pin(Thing의 part/kind/color), unlimited, budget
- Group: type,color,price,fit,pattern,length,material,mood,text

```json
{"tool": "products", "replace": {"max_price": 30000}}
```

예시는 이전 조건에 3만원 이하 조건을 추가/갱신하는 변경 명령이다. 기존 조건에서 reset → clear → remove → replace → add 순서로 반영, 모순/형식 오류면 기존 상태 유지. 해석 모델은 사용자의 문장과 기존 조건만 참조하며 특정 상품 UUID를 생성하지 않는다. 실제 shown/pick와 매칭·권한 점검은 서버 담당이다. ChatOut의 conditions, outfit, pinned, unused, sample, failed, tool, products, options, composed로 UI가 상태를 유지한다.

원본: `outfit/compose.py`, `outfit/edit.py`, `outfit/router.py`, `agent/change.py`, `agent/router.py`.

## 9. 가상 피팅 API ↔ 이미지 워커

### 9.1 현재 큐: tryon_jobs (PostgreSQL)

| 필드 | 역할 |
|---|---|
| id | UUID, 작업의 중복 처리 식별자 |
| tryon_id | UUID, 피팅 세션 |
| slot | 바꾼 슬롯 또는 null(처음 생성) |
| slots | 작업 당시 스냅샷 (slot → 상품/내 옷 UUID 문자열 또는 헤어 스타일) |
| status | queued, running, done, failed, canceled |
| attempts / lease_until | 시도 횟수 및 lease 만료 |
| photo_id / face | 사용자 사진 참조 또는 가상 얼굴 |
| image / sealed / media_type | 이미지 bytes, 암호화 여부, 응답 MIME |
| sample | 예시 생성 여부 |
| choice / elapsed_ms | keep, only_this_time, awkward 또는 null; 선택 소요 시간 |
| created_at | 작업 생성 시각 |

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: 조건부 선점
    running --> done: 결과 저장
    running --> queued: 재시도 가능 실패
    running --> failed: 재시도 소진
    running --> running: lease 만료 후 재선점
    running --> canceled: 작업 취소
    queued --> canceled: 작업 취소
```

워커와 서버 분리 실행. 현재 최대 3회, lease 5분, 폴링 0.5초. 작업 상태·attempts를 조건부 갱신하여 중복 작업 선점 방지. 늦은 결과는 현재 attempts와 불일치하면 폐기. 외부 모델의 호출 자체가 정확히 한 번 실행된다고 보장하지는 않는다. 현재 이미지와 교체 중 candidate를 구분하며 tryons.image_job_id/candidate_job_id는 물리 FK가 없는 논리 작업 ID다.

### 9.2 편집기·사진·사용자 입력 (현재)

Look: products, hair, clothes, photos, model. 편집 결과 Edited: image bytes, media_type, sample. 현재 editor는 실제 가상 피팅 생성 모델이 아닌 예시 SVG 출력이며 lens도 예시 슬롯/색상 결과를 반환한다.

Person: photo, face_round, face_long, face_square. HairStyle: long_straight, long_wave, medium, bob.

사진 API: raw JPEG/PNG/WEBP 바이너리, 최대 10 MiB. 이미지 디코딩 검증(최대 40M pixels, 최대 변 2048로 정리). 개인 정보가 포함된 이미지 bytes 암호화, 만료 30일 및 사용자 삭제 즉시 처리, 응답 private, no-store. 실제 사진/내 옷 접근은 소유자 검증. 동의 버전 및 문구를 관리한다. 신체 기본값 범위 키 100~250 cm, 몸무게 25~300 kg, 신발 200~330 mm.

현재 SQS·S3 메시지/객체 계약은 존재하지 않는다. 향후 전환 시에도 사용자 사진 원문이나 인증 쿠키를 큐 메시지에 담지 않는다.

원본: `tryon/models.py`, `tryon/router.py`, `tryon/worker.py`, `tryon/editor.py`, `tryon/lens.py`, `tryon/storage.py`, `tryon/person.py`.

## 10. 화장품 수집·성분 정규화·추천

IngredientList는 전성분 원본과 complete(완전성), source 등을 보존한다. ProductIngredient는 product_id, position, raw_name, ingredient(정규화 INCI 이름 또는 null), may_contain을 저장한다. 정규화 실패 시 원문만 남기고 성분을 단정하지 않는다.

Conditions:
- category: skincare/lip/haircare 또는 null
- skin_type: SkinType 또는 null
- include/exclude: 성분/용도 검색 키 배열, 각 최대 20개
- Change: op(include/exclude/forget/category/skin_type/reset), value(최대 100자 또는 null)
- Turn: conditions, changes(최대 20), said(최대 200자), offset

추천에서 포함/제외 조건 적용 시 전성분 완전성을 확인하고, 제외 성분 검증에서 모르는 성분이 있으면 결과에서 제외한다. may_contain은 제외에는 반영하지만 포함을 확인하는 근거로 쓰지 않는다. 피부 타입은 순서 결정용. 페이지 24개. 응답 TurnOut.conditions/terms/items/total/unverified/unknown, 각 Recommended는 product/reasons/research/ingredients/source. 연구 출처는 근거 설명이지 치료 효능 보증이 아니다.

Open Beauty Facts 공개 NDJSON:
- 첫째 줄: source, source_url, license, license_url, changes
- 이후 줄: code, url, fetched_on, group, ItemData 필드(photo/model 제외), attributes, read_ingredients(원본 이름과 INCI 이름 쌍 배열)
- group은 동일 상품으로 묶인 내부 ID. OBF 데이터만 내보내며 다른 출처를 혼합하지 않는다.

원본: `cosmetics/models.py`, `cosmetics/conditions.py`, `cosmetics/store.py`, `cosmetics/recommend.py`, `cosmetics/router.py`, `catalog/open_data.py`.

## 11. 결제·주문 상태와 데이터 권위

- Checkout: 상품/사이즈/수량, 서버 DB에서 가격·재고를 조회한다. 결제 가능한 상품은 virtual_seller. 10분 재고 홀드. 결제 확인 시 client amount와 서버값 불일치를 거부한다.
- Payment 상태: pending, confirming, paid, failed. 서버가 확인 전에는 성공으로 표기하지 않는다. 외부 결제 상태 불명이면 confirming 상태에서 검증이 필요하다.
- Order 상태: paid, canceling, canceled. 취소 거절 시 paid로 돌아갈 수 있다.
- seller별로 주문을 나누고 order_lines에는 주문 시점 이름·금액·수량 등을 저장한다. 현재 상품 정보가 바뀌어도 주문 내역을 재계산하지 않는다.
- 결제 확정 및 취소는 조건부 상태 갱신·락으로 중복 요청을 처리한다. purchase/purchase_cancel 행동 로그는 주문 줄 단위로 기록한다.

원본: `order/models.py`, `order/payment.py`, `order/orders.py`, `order/router.py`.

## 12. 앞으로 변경하기 전 팀이 합의할 계약 (제안; 미구현)

아래는 기존 코드를 변경하라는 의미가 아니라, MVP 다음 iteration에서 생산자/소비자가 함께 검토할 항목이다.

| 결정 항목 | 제안 | 필요 이유 |
|---|---|---|
| 트렌드 → AI 추천 특징 | keyword + 정량 판정 + Attributes에 매핑 가능한 선택 특징 + 명시적 근거/출처 | 키워드 문자열의 유사성만으로 부족할 때 모듈 간 일관성 확보 |
| 모델 임베딩 | model ID/version, dimension, 정규화 여부, 거리 척도 명문화. 모델 버전별 분리 저장·인덱싱 | 차원/모델 불일치 방지, 재색인 및 실험 재현 |
| 학습 데이터 | 샘플 ID, 상품 UUID, features 버전, label 의미, split/seed, 모델 artifact 버전 | 가중치·호환성 모델 비교 재현 |
| AI 결과 | 구조화된 Pydantic 출력, 후보 ID/번호 검증, model version, latency_ms 및 비용 | 샘플 구현을 실제 모델로 교체하고 성능/정확도 비교 |
| 워커 메시지 | 전환 시 schema_version, job_id, trace_id(선택), type 등 최소 메타데이터. 실제 payload는 저장소 참조 | SQS/S3 전환에서 중복/재처리/개인정보 관리 |
| 실패·품질 | 필수값 비율, enum 오류, 중복률, 수집 최신성, 벡터 차원, 인덱스 갱신 지연 측정 | 대규모 데이터 구축 품질 및 병목 확인 |

예: 향후 SQS 전환을 결정했을 때만 합의할 메시지(현재 API/DB에 그대로 추가하지 말 것).

```json
{"schema_version": 1, "type": "tryon.generate", "job_id": "33333333-3333-4333-8333-333333333333"}
```

## 13. 계약 변경 절차 / Definition of Done (제안)

1. 변경 이슈에 생산자·소비자·입력/출력 필드, 기존 값/신규 값, 실패 처리와 예시를 기록한다.
2. 공통 enum/model을 변경하기 전에 프론트·검색·추천·워커 소비자와 합의한다. 필드 제거/이름 변경/타입 변경/필수화/enum 값 추가(엄격 소비자)는 호환성 위험으로 분류한다.
3. DB 변경이면 Alembic migration을 제시하고 새 DB/기존 DB migration 경로와 backfill을 검토한다. 인덱스나 파생 값 변경이면 재생성 계획 포함.
4. 실제 코드를 먼저 계약 원본에 반영하고 이 문서, ERD, Swagger API 타입을 같은 PR에서 갱신한다.
5. 정상·null·빈 배열·enum 오류·필수값 누락·중복/재시도·권한 없는 요청·외부 실패 테스트를 추가한다. 변경된 모듈의 통합 테스트 및 소비자 타입 검사까지 통과해야 완료.
6. 모델 변경이면 데이터/모델 버전과 동일 조건으로 비교 측정한 결과(품질, 지연, 비용)를 남긴다. 실측 전 목표 수치를 실적처럼 쓰지 않는다.

권장 PR 체크리스트:

- [ ] 이 계약의 변경 대상 및 영향 모듈 명시
- [ ] producer/consumer 데이터 타입·null/default·단위 합의
- [ ] migration/backfill 또는 재색인 필요 여부 확인
- [ ] 실패/재시도/중복/접근 권한 검증
- [ ] API 변경 시 web에서 npm run api:gen, npm run api:check, npm run typecheck
- [ ] 계약·ERD·API 명세 갱신

## 14. 원본과 문서 동기화

- 모델과 실제 서비스 로직: [server/app](https://github.com/Pancheble/TrendFit/tree/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app)
- DB migration: [server/migrations](https://github.com/Pancheble/TrendFit/tree/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/migrations)
- 프론트 API 생성 타입: [web/src/api/schema.d.ts](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/web/src/api/schema.d.ts)
- 협업 규칙: [AGENTS.md](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/AGENTS.md)

문서가 코드와 불일치하면 원본 코드/마이그레이션/OpenAPI를 우선 확인하고, 같은 변경 PR에서 문서를 갱신한다. 이 문서는 실행한 시스템의 데이터 건수, SLA, 보안 감사, 품질 측정, 외부 모델 연동 성공 여부를 인증하는 결과물이 아니다.
