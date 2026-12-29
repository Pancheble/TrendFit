# TrendFit — API 명세서

> **기준:** [dev @ 386d3f5010a1](https://github.com/Pancheble/TrendFit/tree/386d3f5010a1a90538e4982da576c7e7199a8f5f) (2026-12-29 KST 확인) · 코드 기반 스냅샷 · 배포 DB/실행 환경에서 직접 테스트하지 않음.

관련 문서: [ERD](ERD.md) · [데이터 계약](DATA_CONTRACT.md).

## 범위

현재 커밋의 모든 비정적 HTTP operation **67개**를 FastAPI 라우터 14개 파일과 자동 생성된 TypeScript 경로/작업 정의와 대조했다. 아래는 사람이 검토할 수 있는 스냅샷이며, 실시간 계약의 기준은 FastAPI OpenAPI이다.

- Base URL(로컬): `http://localhost:8000` · 모든 기능 API의 접두사: `/api`
- Swagger UI: `http://localhost:8000/docs` · 원본 JSON: `http://localhost:8000/openapi.json`
- 인증: `session` HttpOnly 쿠키(세션 14일, SameSite=Lax, 로컬 외 Secure). `필수`는 CurrentUser가 없으면 401, `선택`은 비로그인 허용. 회원 데이터는 로그인 세션으로 식별한다.
- 일반 요청은 application/json, 사진 업로드는 **multipart가 아니라 raw binary**. HTTP 204는 응답 본문 없음.
- HTTPException의 기본 응답은 `{"detail":"메시지"}`; 요청 검증 422는 `{"detail":[{"type":"…","loc":[…],"msg":"…"}]}` (보낸 입력 값 제외). 일부 직접 발생시킨 422는 문자열 detail.
- 표에서 `?`는 generated TS의 선택 필드, `null`은 명시적 null 허용. OpenAPI 생성기가 기본값 있는 필드를 필수 TS로 표기할 수 있으므로 실제 요청의 생략 가능 여부/제약은 Pydantic/Swagger 기준으로 확인한다.
- 4xx/5xx는 OpenAPI에 선언된 상태와 라우터에서 직접 확인한 예외를 기재했다. 하위 서비스/공통 의존성에서 발생할 수 있는 오류까지 전부 포괄하는 보장은 없다.

## 1. Endpoint 목록

### 상품·공개 데이터 (3개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| GET | `/api/products` | 상품 목록 조회 | 공개 | `200` `ProductList` |
| GET | `/api/products/{product_id}` | 상품 상세 조회 및 로그인 사용자의 조회 기록 | 선택 | `200` `ProductDetail` |
| GET | `/api/open-data/open-beauty-facts.jsonl` | Open Beauty Facts 출처 데이터 NDJSON 다운로드 | 공개 | `200` `unknown` |

### 검색 (2개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| GET | `/api/search/conditions` | 자연어를 검색 조건으로 해석 | 공개 | `200` `ReadOut` |
| GET | `/api/search` | 조건과 단어 기반 상품 검색 | 공개 | `200` `SearchOut` |

### AI 대화 (1개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| POST | `/api/agent/chat` | 대화형 상품 검색/코디 추천 | 선택 | `200` `ChatOut` |

### 회원·프로필·찜 (13개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| POST | `/api/signup` | 회원 가입 및 로그인 세션 생성 | 세션 쿠키 처리 | `201` `Me` |
| POST | `/api/login` | 로그인 및 세션 생성 | 세션 쿠키 처리 | `200` `Me` |
| POST | `/api/logout` | 로그아웃 | 세션 쿠키 처리 | `204` `본문 없음` |
| GET | `/api/me` | 내 계정 조회 | 필수 | `200` `Me` |
| GET | `/api/me/measurements` | 내 상세 신체 치수 조회 | 필수 | `200` `MyMeasurements` |
| PUT | `/api/me/measurements` | 내 상세 신체 치수 변경 | 필수 | `200` `MyMeasurements` |
| DELETE | `/api/me/measurements` | 내 치수 삭제 | 필수 | `204` `본문 없음` |
| GET | `/api/me/skin-type` | 피부 타입 조회 | 필수 | `200` `MySkinType` |
| PUT | `/api/me/skin-type` | 피부 타입 설정 | 필수 | `200` `MySkinType` |
| DELETE | `/api/me/skin-type` | 피부 타입 삭제 | 필수 | `204` `본문 없음` |
| GET | `/api/me/wishlist` | 찜 목록 | 필수 | `200` `ProductOut[]` |
| PUT | `/api/me/wishlist/{product_id}` | 상품 찜 | 필수 | `204` `본문 없음` |
| DELETE | `/api/me/wishlist/{product_id}` | 상품 찜 취소 | 필수 | `204` `본문 없음` |

### 장바구니·주문·결제 (11개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| GET | `/api/me/cart` | 장바구니 조회 | 필수 | `200` `Cart` |
| POST | `/api/me/cart` | 상품 담기 | 필수 | `200` `Cart` |
| DELETE | `/api/me/cart/{product_id}` | 장바구니 상품 삭제 | 필수 | `200` `Cart` |
| PATCH | `/api/me/cart/{product_id}` | 수량 또는 선택 상태 변경 | 필수 | `200` `Cart` |
| GET | `/api/payments/config` | 결제 설정 확인 | 공개 | `200` `PaymentConfig` |
| POST | `/api/me/payments` | 서버 가격으로 결제 준비 및 재고 예약 | 필수 | `201` `PaymentOut` |
| POST | `/api/me/payments/{payment_id}/confirm` | 테스트 결제 승인 확인 | 필수 | `200` `PaymentOut` |
| POST | `/api/me/payments/{payment_id}/release` | 결제 포기 및 재고 해제 | 필수 | `204` `본문 없음` |
| GET | `/api/me/orders` | 내 주문 목록 | 필수 | `200` `OrderOut[]` |
| POST | `/api/me/orders/{order_id}/cancel` | 판매자별 주문 취소 | 필수 | `200` `OrderOut` |
| GET | `/api/me/owned` | 구매한 보유 상품 | 필수 | `200` `OwnedItem[]` |

### 코디 (9개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| GET | `/api/outfits` | 공용 코디 목록 | 공개 | `200` `OutfitOut[]` |
| POST | `/api/outfits/compose` | 조건 기반 코디 조합 추천 | 선택 | `200` `ComposedOut[]` |
| GET | `/api/outfits/{outfit_id}` | 코디 상세 | 선택 | `200` `OutfitOut` |
| POST | `/api/outfits/{outfit_id}/talk` | 대화로 코디 수정 제안 | 선택 | `200` `TalkOut` |
| POST | `/api/outfits/{outfit_id}/edits` | 편집 코디 저장 | 필수 | `201` `OutfitOut` |
| POST | `/api/outfits/{outfit_id}/cart` | 코디 구성품 장바구니 담기 | 필수 | `200` `Cart` |
| GET | `/api/me/outfits` | 내 저장 코디 목록 | 필수 | `200` `OutfitOut[]` |
| PUT | `/api/me/outfits/{outfit_id}` | 코디 저장 | 필수 | `204` `본문 없음` |
| DELETE | `/api/me/outfits/{outfit_id}` | 코디 저장 취소 | 필수 | `204` `본문 없음` |

### 홈·개인화 (4개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| GET | `/api/home` | 공용/개인화 홈 추천 조회 | 선택 | `200` `HomeOut` |
| GET | `/api/me/memory` | 내 추천 근거 조회 | 필수 | `200` `Memory` |
| PUT | `/api/me/memory/{source}` | 삭제한 근거 복구 | 필수 | `204` `본문 없음` |
| DELETE | `/api/me/memory/{source}` | 추천 근거 삭제(배치 재계산) | 필수 | `204` `본문 없음` |

### 가상 피팅·보유 옷 (20개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| POST | `/api/tryons` | 가상 피팅 세션 생성 | 필수 | `201` `TryonOut` |
| GET | `/api/tryons/{tryon_id}` | 가상 피팅 상태 조회 | 필수 | `200` `TryonOut` |
| POST | `/api/tryons/{tryon_id}/cart` | 현재 피팅 구성품 담기 | 필수 | `200` `Cart` |
| PUT | `/api/tryons/{tryon_id}/locks` | 고정 슬롯 변경 | 필수 | `200` `TryonOut` |
| POST | `/api/tryons/{tryon_id}/swaps` | 칸 변경 이미지 작업 접수 | 필수 | `202` `TryonOut` |
| POST | `/api/tryons/{tryon_id}/clothes` | 보유 옷을 칸에 적용 | 필수 | `202` `TryonOut` |
| PUT | `/api/tryons/{tryon_id}/person` | 사진 또는 가상 얼굴 선택 | 필수 | `200` `TryonOut` |
| POST | `/api/tryons/{tryon_id}/swaps/{job_id}/decision` | 이미지 후보 채택/이번만/되돌리기 | 필수 | `200` `TryonOut` |
| GET | `/api/tryons/{tryon_id}/images/{job_id}` | 생성 이미지 조회 | 필수 | `200` `binary bytes` |
| GET | `/api/me/tryon-setup` | 피팅 준비 상태 및 동의 조회 | 필수 | `200` `Setup` |
| POST | `/api/me/consents` | 동의 등록 | 필수 | `204` `본문 없음` |
| PUT | `/api/me/body-profile` | 필수 신체 프로필 설정 | 필수 | `200` `BodyProfile` |
| GET | `/api/me/photo` | 내 사진 조회 | 필수 | `200` `binary bytes` |
| PUT | `/api/me/photo` | 내 사진 원시 바이트 업로드 및 교체 | 필수 | `204` `본문 없음` |
| DELETE | `/api/me/photo` | 내 사진 및 관련 결과 삭제 | 필수 | `204` `본문 없음` |
| POST | `/api/me/clothes/read` | 사진에서 옷 종류·색 인식 | 필수 | `200` `LensReading` |
| GET | `/api/me/clothes` | 내 옷 목록 | 필수 | `200` `ClothingOut[]` |
| POST | `/api/me/clothes` | 내 옷 사진 등록 | 필수 | `201` `ClothingOut` |
| GET | `/api/me/clothes/{clothing_id}/photo` | 내 옷 사진 조회 | 필수 | `200` `binary bytes` |
| DELETE | `/api/me/clothes/{clothing_id}` | 내 옷 삭제 | 필수 | `204` `본문 없음` |

### 트렌드 (2개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| GET | `/api/trends` | 트렌드 판정 목록 | 공개 | `200` `TrendList` |
| GET | `/api/trends/{keyword}/graph` | 키워드 검색량 그래프 조회 | 공개 | `200` `TrendGraph` |

### 화장품 (2개)

| Method | URL | 기능 | 인증 | 성공 응답 |
|---|---|---|---|---|
| GET | `/api/cosmetics/ingredients` | 성분 검색 | 공개 | `200` `TermOut[]` |
| POST | `/api/cosmetics/recommendations` | 성분/피부 타입 조건 기반 화장품 추천 | 공개 | `200` `TurnOut` |

## 2. Endpoint별 요청·응답 상세

### 상품·공개 데이터

#### GET /api/products

상품 목록 조회 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/router.py#L97)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| query | `category` | 선택 | `Category \| null` |
| query | `brand` | 선택 | `string \| null` |
| query | `color` | 선택 | `ColorName \| null` |
| query | `min_price` | 선택 | `number \| null` |
| query | `max_price` | 선택 | `number \| null` |
| query | `in_stock` | 선택 | `boolean` |
| query | `sale` | 선택 | `boolean` |
| query | `ranked` | 선택 | `boolean` |
| query | `sort` | 선택 | `Sort` |
| query | `offset` | 선택 | `number` |

- Request body: 없음
- Response: 200 — `application/json` `ProductList` / 422 — `application/json` `HTTPValidationError`

#### GET /api/products/{product_id}

상품 상세 조회 및 로그인 사용자의 조회 기록 · 인증: **선택** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/router.py#L169)

from과 position은 어디서 몇 번째를 눌렀는지다. 조회 기록에만 쓴다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `product_id` | 필수 | `string` |
| query | `from` | 선택 | `ViewFrom \| null` |
| query | `position` | 선택 | `number \| null` |

- Request body: 없음
- Response: 200 — `application/json` `ProductDetail` / 404 — OpenAPI 본문 타입 미선언 / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 404: 없는 상품이에요

#### GET /api/open-data/open-beauty-facts.jsonl

Open Beauty Facts 출처 데이터 NDJSON 다운로드 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/open_data.py#L28)

- Request body: 없음
- Response: 200 — `application/x-ndjson` `unknown`

### 검색

#### GET /api/search/conditions

자연어를 검색 조건으로 해석 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/search/router.py#L70)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| query | `q` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `application/json` `ReadOut` / 422 — `application/json` `HTTPValidationError`

#### GET /api/search

조건과 단어 기반 상품 검색 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/search/router.py#L83)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| query | `categories` | 선택 | `Category[]` |
| query | `kinds` | 선택 | `Kind[]` |
| query | `colors` | 선택 | `ColorName[]` |
| query | `min_price` | 선택 | `number \| null` |
| query | `max_price` | 선택 | `number \| null` |
| query | `fits` | 선택 | `Fit[]` |
| query | `patterns` | 선택 | `Pattern[]` |
| query | `lengths` | 선택 | `Length[]` |
| query | `materials` | 선택 | `Material[]` |
| query | `moods` | 선택 | `Mood[]` |
| query | `text` | 선택 | `string` |
| query | `brand` | 선택 | `string \| null` |
| query | `in_stock` | 선택 | `boolean` |
| query | `sort` | 선택 | `SearchSort` |
| query | `offset` | 선택 | `number` |

- Request body: 없음
- Response: 200 — `application/json` `SearchOut` / 422 — `application/json` `HTTPValidationError` / 503 — OpenAPI 본문 타입 미선언
- 직접 발생 예외: 503: 지금은 검색할 수 없어요

### AI 대화

#### POST /api/agent/chat

대화형 상품 검색/코디 추천 · 인증: **선택** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/agent/router.py#L96)

- Request body: `application/json` → `ChatIn`
- Response: 200 — `application/json` `ChatOut` / 422 — `application/json` `HTTPValidationError` / 503 — OpenAPI 본문 타입 미선언

### 회원·프로필·찜

#### POST /api/signup

회원 가입 및 로그인 세션 생성 · 인증: **세션 쿠키 처리** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L72)

- Request body: `application/json` → `Signup`
- Response: 201 — `application/json` `Me` / 400 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 400: 가입할 수 없어요. 입력한 내용을 확인해 주세요

#### POST /api/login

로그인 및 세션 생성 · 인증: **세션 쿠키 처리** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L96)

- Request body: `application/json` → `Login`
- Response: 200 — `application/json` `Me` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError` / 429 — `application/json` `Error`
- 직접 발생 예외: 429: 여러 번 틀려서 잠시 막혔어요. 10분 뒤에 다시 해 주세요; 401: 이메일이나 비밀번호가 맞지 않아요

#### POST /api/logout

로그아웃 · 인증: **세션 쿠키 처리** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L115)

- Request body: 없음
- Response: 204 — 본문 없음 / 422 — `application/json` `HTTPValidationError`

#### GET /api/me

내 계정 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L122)

- Request body: 없음
- Response: 200 — `application/json` `Me` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/measurements

내 상세 신체 치수 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L143)

- Request body: 없음
- Response: 200 — `application/json` `MyMeasurements` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### PUT /api/me/measurements

내 상세 신체 치수 변경 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L150)

- Request body: `application/json` → `MyMeasurements`
- Response: 200 — `application/json` `MyMeasurements` / 401 — `application/json` `Error` / 403 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### DELETE /api/me/measurements

내 치수 삭제 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L165)

keep_body면 상품 화면의 치수(cm)만 지운다. 키, 몸무게, 신발은 남긴다.  피부 타입은 치수가 아니라서 어느 쪽이든 남긴다. DELETE /me/skin-type이 지운다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| query | `keep_body` | 선택 | `boolean` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/skin-type

피부 타입 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L195)

- Request body: 없음
- Response: 200 — `application/json` `MySkinType` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### PUT /api/me/skin-type

피부 타입 설정 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L201)

- Request body: `application/json` → `PickSkinType`
- Response: 200 — `application/json` `MySkinType` / 401 — `application/json` `Error` / 403 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### DELETE /api/me/skin-type

피부 타입 삭제 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L216)

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/wishlist

찜 목록 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L227)

- Request body: 없음
- Response: 200 — `application/json` `ProductOut[]` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### PUT /api/me/wishlist/{product_id}

상품 찜 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L239)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `product_id` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 404: 없는 상품이에요

#### DELETE /api/me/wishlist/{product_id}

상품 찜 취소 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py#L255)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `product_id` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

### 장바구니·주문·결제

#### GET /api/me/cart

장바구니 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/router.py#L170)

- Request body: 없음
- Response: 200 — `application/json` `Cart` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/me/cart

상품 담기 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/router.py#L238)

같은 상품과 사이즈를 다시 담으면 수량을 더한다.

- Request body: `application/json` → `AddToCart`
- Response: 200 — `application/json` `Cart` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### DELETE /api/me/cart/{product_id}

장바구니 상품 삭제 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/router.py#L276)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `product_id` | 필수 | `string` |
| query | `size` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `application/json` `Cart` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### PATCH /api/me/cart/{product_id}

수량 또는 선택 상태 변경 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/router.py#L246)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `product_id` | 필수 | `string` |
| query | `size` | 필수 | `string` |

- Request body: `application/json` → `ChangeLine`
- Response: 200 — `application/json` `Cart` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 404: 장바구니에 없는 상품이에요

#### GET /api/payments/config

결제 설정 확인 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py#L124)

- Request body: 없음
- Response: 200 — `application/json` `PaymentConfig`

#### POST /api/me/payments

서버 가격으로 결제 준비 및 재고 예약 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py#L129)

장바구니에서 고른 상품의 재고를 잡는다. 결제창은 이 뒤에 연다.

- Request body: `application/json` → `StartPayment`
- Response: 201 — `application/json` `PaymentOut` / 401 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError` / 503 — `application/json` `Error`
- 직접 발생 예외: 503: 결제 키가 없어 지금은 결제할 수 없어요

#### POST /api/me/payments/{payment_id}/confirm

테스트 결제 승인 확인 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py#L139)

결제창에서 돌아온 뒤 승인한다. 같은 요청을 여러 번 보내도 된다.  `confirming`이면 결과를 아직 모르는 것이니 잠시 뒤 같은 요청을 다시 보낸다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `payment_id` | 필수 | `string` |

- Request body: `application/json` → `ConfirmPayment`
- Response: 200 — `application/json` `PaymentOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 404: 없는 결제예요; 409: payment.failure or '결제하지 못했어요'; 409: 이미 다른 결제로 처리한 주문이에요; 409: 다른 주문에 쓴 결제예요

#### POST /api/me/payments/{payment_id}/release

결제 포기 및 재고 해제 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py#L191)

결제창을 닫거나 실패했을 때 잡아 둔 재고를 바로 돌려놓는다.  이미 승인을 요청했거나 끝난 결제, 남의 결제는 건드리지 않는다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `payment_id` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/orders

내 주문 목록 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py#L204)

- Request body: 없음
- Response: 200 — `application/json` `OrderOut[]` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/me/orders/{order_id}/cancel

판매자별 주문 취소 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py#L209)

판매자 한 곳의 주문을 취소한다. `canceling`이면 결과를 확인하는 중이다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `order_id` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `application/json` `OrderOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 404: 없는 주문이에요

#### GET /api/me/owned

구매한 보유 상품 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py#L218)

산 상품이 곧 가진 상품이다. 따로 저장하지 않아 주문과 어긋날 수 없다.

- Request body: 없음
- Response: 200 — `application/json` `OwnedItem[]` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

### 코디

#### GET /api/outfits

공용 코디 목록 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L135)

미리 묶은 코디. 회원이 고쳐 저장한 것은 저장한 코디에만 나온다.

- Request body: 없음
- Response: 200 — `application/json` `OutfitOut[]`

#### POST /api/outfits/compose

조건 기반 코디 조합 추천 · 인증: **선택** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L146)

고정한 상품은 그대로 두고 나머지 부위를 채운 코디를 좋은 것부터 준다.  점수는 고르는 데만 쓰고 돌려주지 않는다.

- Request body: `application/json` → `Compose`
- Response: 200 — `application/json` `ComposedOut[]` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 409: error.message

#### GET /api/outfits/{outfit_id}

코디 상세 · 인증: **선택** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L190)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `outfit_id` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `application/json` `OutfitOut` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/outfits/{outfit_id}/talk

대화로 코디 수정 제안 · 인증: **선택** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L201)

말로 코디를 고친다. 말한 칸만 바꾸고 고정한 상품은 바꾸지 않는다.  저장하지 않고 행동도 남기지 않는다. 마음에 들면 `/edits`로 저장한다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `outfit_id` | 필수 | `string` |

- Request body: `application/json` → `Talk`
- Response: 200 — `application/json` `TalkOut` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 409: 코디에 없는 상품은 고정할 수 없어요

#### POST /api/outfits/{outfit_id}/edits

편집 코디 저장 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L238)

고친 코디를 새 코디로 저장한다. 바꾼 칸은 이때 행동으로 남는다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `outfit_id` | 필수 | `string` |

- Request body: `application/json` → `Edited`
- Response: 201 — `application/json` `OutfitOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 409: 바꾼 상품이 없어요; 409: 이미 쓴 코디 번호예요

#### POST /api/outfits/{outfit_id}/cart

코디 구성품 장바구니 담기 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L252)

상품마다 하나씩 담는다. 하나라도 담을 수 없으면 아무것도 담지 않는다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `outfit_id` | 필수 | `string` |

- Request body: `application/json` → `AddLook`
- Response: 200 — `application/json` `Cart` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/outfits

내 저장 코디 목록 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L262)

- Request body: 없음
- Response: 200 — `application/json` `OutfitOut[]` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### PUT /api/me/outfits/{outfit_id}

코디 저장 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L273)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `outfit_id` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### DELETE /api/me/outfits/{outfit_id}

코디 저장 취소 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py#L284)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `outfit_id` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

### 홈·개인화

#### GET /api/home

공용/개인화 홈 추천 조회 · 인증: **선택** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/router.py#L244)

품절된 상품도 랭킹처럼 그대로 보인다. 지워진 상품은 저절로 빠진다.  위쪽은 누가 봐도 같다. 유행하는 상품이 먼저고, 산 것과 찜한 것도 빼지 않는다. 내 기록으로 만든 추천이 없으면 아래쪽도 유행하는 상품을 앞에 놓고 인기순으로 채운다. 기록은 있는데 추천이 비면 인기순으로만 채운다. 둘 다 산 것과 찜한 것은 뺀다.

- Request body: 없음
- Response: 200 — `application/json` `HomeOut` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/memory

내 추천 근거 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/router.py#L394)

- Request body: 없음
- Response: 200 — `application/json` `Memory` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### PUT /api/me/memory/{source}

삭제한 근거 복구 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/router.py#L437)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `source` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### DELETE /api/me/memory/{source}

추천 근거 삭제(배치 재계산) · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/router.py#L422)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `source` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

### 가상 피팅·보유 옷

#### POST /api/tryons

가상 피팅 세션 생성 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L229)

코디의 옷을 칸마다 넣는다. 스킨케어처럼 칸이 없는 상품은 뺀다.

- Request body: `application/json` → `Start`
- Response: 201 — `application/json` `TryonOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/tryons/{tryon_id}

가상 피팅 상태 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L247)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `application/json` `TryonOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/tryons/{tryon_id}/cart

현재 피팅 구성품 담기 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L252)

지금 모습의 상품을 담는다. 고르기 전인 바꾼 뒤는 담지 않는다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |

- Request body: `application/json` → `AddLook`
- Response: 200 — `application/json` `Cart` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 409: 그 사이에 칸이 바뀌었어요. 다시 확인해 주세요

#### PUT /api/tryons/{tryon_id}/locks

고정 슬롯 변경 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L267)

고정할 칸 전체를 받는다. 바꿔 보던 칸을 고정하면 바꾼 뒤를 버린다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |

- Request body: `application/json` → `Locks`
- Response: 200 — `application/json` `TryonOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/tryons/{tryon_id}/swaps

칸 변경 이미지 작업 접수 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L282)

지금 모습에서 칸 하나를 바꾼 이미지를 부탁하고 바로 답한다.  작업 번호는 candidate.job_id다. 앞서 부탁한 것은 새것으로 바뀐다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |

- Request body: `application/json` → `SwapIn`
- Response: 202 — `application/json` `TryonOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/tryons/{tryon_id}/clothes

보유 옷을 칸에 적용 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L303)

렌즈로 넣은 내 옷을 종류에 맞는 칸에 넣어 본다. 그 뒤는 칸 바꾸기와 같다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |

- Request body: `application/json` → `Wear`
- Response: 202 — `application/json` `TryonOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### PUT /api/tryons/{tryon_id}/person

사진 또는 가상 얼굴 선택 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L365)

내 사진이나 가상 얼굴을 고르고 지금 모습을 다시 만든다. 칸은 그대로다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |

- Request body: `application/json` → `PersonIn`
- Response: 200 — `application/json` `TryonOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 409: 사진을 먼저 올려 주세요

#### POST /api/tryons/{tryon_id}/swaps/{job_id}/decision

이미지 후보 채택/이번만/되돌리기 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L407)

바꾼 결과를 보고 고른다. 행동은 이때 한 번 남는다.  고르지 않고 지나친 것은 좋아서 바꾼 것인지 알 수 없어 남기지 않는다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |
| path | `job_id` | 필수 | `string` |

- Request body: `application/json` → `Decision`
- Response: 200 — `application/json` `TryonOut` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 409: 그 사이에 다른 것으로 바뀌었어요; 409: 이미지가 아직 없어요

#### GET /api/tryons/{tryon_id}/images/{job_id}

생성 이미지 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py#L458)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `tryon_id` | 필수 | `string` |
| path | `job_id` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `image/*` `binary bytes` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 404: 없는 이미지예요

#### GET /api/me/tryon-setup

피팅 준비 상태 및 동의 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/person.py#L66)

- Request body: 없음
- Response: 200 — `application/json` `Setup` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/me/consents

동의 등록 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/person.py#L87)

- Request body: `application/json` → `Agree`
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 409 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 409: 동의 내용이 바뀌었어요. 다시 확인해 주세요

#### PUT /api/me/body-profile

필수 신체 프로필 설정 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/person.py#L100)

- Request body: `application/json` → `BodyProfile`
- Response: 200 — `application/json` `BodyProfile` / 401 — `application/json` `Error` / 403 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/photo

내 사진 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/person.py#L148)

- Request body: 없음
- Response: 200 — `image/jpeg` `binary bytes` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`
- 직접 발생 예외: 404: 올린 사진이 없어요

#### PUT /api/me/photo

내 사진 원시 바이트 업로드 및 교체 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/person.py#L134)

사진은 한 장이다. 새로 올리면 앞의 사진과 그 결과는 지운다.

- Request body: `image bytes (raw)` → `JPG / PNG / WEBP, <= 10 MB`
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 403 — `application/json` `Error` / 413 — `application/json` `Error` / 415 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### DELETE /api/me/photo

내 사진 및 관련 결과 삭제 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/person.py#L156)

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/me/clothes/read

사진에서 옷 종류·색 인식 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/clothes.py#L69)

사진에서 옷을 알아본다. 사진은 저장하지 않는다.

- Request body: `image bytes (raw)` → `JPG / PNG / WEBP, <= 10 MB`
- Response: 200 — `application/json` `LensReading` / 401 — `application/json` `Error` / 403 — `application/json` `Error` / 413 — `application/json` `Error` / 415 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/clothes

내 옷 목록 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/clothes.py#L91)

마지막에 넣은 것부터.

- Request body: 없음
- Response: 200 — `application/json` `ClothingOut[]` / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### POST /api/me/clothes

내 옷 사진 등록 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/clothes.py#L75)

사용자가 확인하고 고친 종류와 색으로 등록한다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| query | `slot` | 필수 | `"outer" \| "top" \| "bottom" \| "dress" \| "shoes" \| "bag"` |
| query | `color` | 선택 | `ColorName \| null` |

- Request body: `image bytes (raw)` → `JPG / PNG / WEBP, <= 10 MB`
- Response: 201 — `application/json` `ClothingOut` / 401 — `application/json` `Error` / 403 — `application/json` `Error` / 413 — `application/json` `Error` / 415 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### GET /api/me/clothes/{clothing_id}/photo

내 옷 사진 조회 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/clothes.py#L102)

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `clothing_id` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `image/jpeg` `binary bytes` / 401 — `application/json` `Error` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

#### DELETE /api/me/clothes/{clothing_id}

내 옷 삭제 · 인증: **필수** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/clothes.py#L110)

옷과 사진, 그 옷을 입혀 만든 결과를 바로 지운다. 이미 없으면 그대로 둔다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `clothing_id` | 필수 | `string` |

- Request body: 없음
- Response: 204 — 본문 없음 / 401 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError`

### 트렌드

#### GET /api/trends

트렌드 판정 목록 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/trend/router.py#L64)

- Request body: 없음
- Response: 200 — `application/json` `TrendList`

#### GET /api/trends/{keyword}/graph

키워드 검색량 그래프 조회 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/trend/router.py#L86)

검색량을 저장하지 않아서 볼 때마다 다시 받아 계산하고 버린다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| path | `keyword` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `application/json` `TrendGraph` / 404 — `application/json` `Error` / 422 — `application/json` `HTTPValidationError` / 503 — `application/json` `Error`
- 직접 발생 예외: 404: 없는 키워드예요; 503: 오늘은 그래프를 더 보여 드릴 수 없어요; 503: 지금은 그래프를 불러오지 못했어요

### 화장품

#### GET /api/cosmetics/ingredients

성분 검색 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/cosmetics/router.py#L240)

조건에 넣을 성분을 이름으로 찾는다. 다른 이름이나 옛 이름으로도 찾는다.

| 위치 | 파라미터 | 요구 | 타입 |
|---|---|---|---|
| query | `q` | 필수 | `string` |

- Request body: 없음
- Response: 200 — `application/json` `TermOut[]` / 422 — `application/json` `HTTPValidationError`

#### POST /api/cosmetics/recommendations

성분/피부 타입 조건 기반 화장품 추천 · 인증: **공개** · [소스](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/cosmetics/router.py#L248)

조건을 고치고 추천한다. 모르는 성분 열쇠가 든 조건은 거절한다.

- Request body: `application/json` → `Turn`
- Response: 200 — `application/json` `TurnOut` / 422 — `application/json` `Error`
- 직접 발생 예외: 422: 모르는 성분이에요: missing[0]

## 3. 통합 시 꼭 지켜야 할 규칙

| 기능 | 규칙 |
|---|---|
| 상품 가격·재고 | 정수 KRW. 가격 없는 상품은 null. 합성 상품은 실제 화면·추천·검색 인덱스 제외 |
| 목록 | offset 기반. products/search는 48개, 화장품 추천은 24개(서버 상수), 응답의 total/real_total/capped 등으로 더 보기 판단 |
| 로그인 | 로그인/가입 응답이 쿠키를 설정. 개인화·장바구니 등 세션 기반 기능에서 사용자 ID를 임의 입력하지 않음 |
| 결제 | 서버가 재고와 금액 계산. 결제사 테스트 모드. 클라이언트의 가격을 권위값으로 쓰지 않음 |
| 자연어 검색 | /search/conditions로 파싱 후 /search에서 검색. 수정한 칩을 다시 자연어로 파싱하지 않음 |
| 대화형 AI | /agent/chat은 이전 conditions/outfit/tool을 클라이언트가 재전송. 대화 내용을 서버 DB에 저장하지 않음 |
| 가상 피팅 | 이미지 작업은 비동기; 세션 조회와 작업 ID를 사용해 상태 확인. 현재 이미지와 candidate를 구분 |
| 이미지 API | raw bytes 업로드(10MB 제한) 및 응답은 실제 이미지 Media Type. 개인 이미지 응답 private, no-store |
| 트렌드 | 조회 API가 원시 검색량을 영구 저장하는 계약은 아님. 키 없이 그래프 실패 가능 |
| 화장품 | 필수 포함·제외 성분에 따라 결과 검증. 성분을 모르면 임의 단정하지 않음 |

### 정적 경로 및 자동 문서 (operation 개수에 미포함)

| 경로 | 유형 |
|---|---|
| /api/faces/* | 가상 얼굴 정적 이미지 |
| /api/product-images/* | 가상 상품 정적 이미지 |
| /api/product-photos/* | 공급처 상품 사진 정적 파일 |
| /docs, /redoc, /openapi.json | FastAPI 기본 자동 문서 |

### 대표 요청 예시

```http
GET /api/products?category=outer&offset=0
GET /api/search/conditions?q=%EA%B2%80%EC%A0%95%20%EC%BD%94%ED%8A%B8
GET /api/search?categories=outer&colors=black&max_price=80000&offset=0
```

가상 피팅·결제와 같이 ID 및 로그인 상태가 필요한 요청은 Swagger에서 로그인한 후 실제 발급된 ID로 수행한다. 사용자 사진과 쿠키를 문서에 복사하지 않는다.

## 4. 모든 공유 API 스키마

아래는 `schema.d.ts`의 components.schemas 정의를 사람이 읽을 수 있는 축약 TypeScript 형태로 보존한 것이다. `string`으로 표현된 UUID, 날짜, enum 등 런타임 포맷 및 필드 범위는 Swagger/Pydantic 모델이 더 정확하다. `?`와 `null`은 원본의 표기를 유지한다. 기본값·범위는 타입 선언만으로 완전히 표현되지 않으므로 실제 API를 사용할 때 Swagger를 확인한다.

### AddLook

```ts
type AddLook = {

    sizes: {
        [key: string]: string;
    };

    skip_sold_out: boolean;
};
```

### AddToCart

```ts
type AddToCart = {

    product_id: string;

    size: string;

    quantity: number;
};
```

### Agree

```ts
type Agree = {
    kind: ConsentKind;

    version: string;
};
```

### Attributes

```ts
type Attributes = {
    category: Category;
    color?: Color | null;
    fit?: Fit | null;
    pattern?: Pattern | null;
    length?: Length | null;

    materials: Material[];

    moods: Mood[];
};
```

### BodyProfile

```ts
type BodyProfile = {

    height_cm: number;

    weight_kg: number;

    shoe_mm: number;
};
```

### Candidate

```ts
type Candidate = {
    slot: Slot;
    product: ProductOut | null;
    hair: HairStyle | null;
    mine: ClothingOut | null;

    job_id: string;
    status: JobStatus;
    image: Image | null;
};
```

### Cart

```ts
type Cart = {

    groups: CartGroup[];

    count: number;

    list_total: number;

    discount: number;

    total: number;
};
```

### CartGroup

```ts
type CartGroup = {

    seller_name: string | null;

    items: CartLine[];

    total: number;
};
```

### CartLine

```ts
type CartLine = {

    product_id: string;

    size: string;

    quantity: number;

    selected: boolean;

    name: string;

    brand: string | null;

    image_url: string | null;

    price: number | null;

    stock: number;
    status: CartStatus;

    amount: number;
};
```

### CartStatus

```ts
type CartStatus = "ok" | "sold_out" | "short" | "no_price";
```

### Category

```ts
type Category = "outer" | "top" | "bottom" | "dress" | "shoes" | "bag" | "hat" | "lip" | "skincare" | "haircare";
```

### Change

```ts
type Change = {
    op: Op;

    value?: string | null;
};
```

### ChangeLine

```ts
type ChangeLine = {

    quantity?: number | null;

    selected?: boolean | null;
};
```

### Changed

```ts
type Changed = {
    before: OutfitProduct;

    after: string;
};
```

### ChatIn

```ts
type ChatIn = {

    said: string;

    conditions: SearchConditions;

    outfit: OutfitConditions;

    tool: Tool;

    offset: number;

    shown: string[];

    pick?: string | null;
};
```

### ChatOption

```ts
type ChatOption = {
    group: Group;
    conditions: SearchConditions;

    total: number;
};
```

### ChatOut

```ts
type ChatOut = {
    conditions: SearchConditions;
    outfit: OutfitConditions;

    pinned: ProductOut[];

    unused: string[];

    sample: boolean;

    failed: boolean;
    tool: Tool;
    products: SearchOut | null;

    options: ChatOption[];
    composed: ChatOutfit | null;
};
```

### ChatOutfit

```ts
type ChatOutfit = {

    looks: ComposedOut[];

    unclear: boolean;

    reason: string;

    options: OutfitConditions[];
};
```

### Choice

```ts
type Choice = "keep" | "only_this_time" | "awkward";
```

### ClothingOut

```ts
type ClothingOut = {

    id: string;

    slot: "outer" | "top" | "bottom" | "dress" | "shoes" | "bag";
    color: ColorName | null;

    photo_url: string;

    expires_at: string;
};
```

### Color

```ts
type Color = {
    name: ColorName;

    l: number;

    a: number;

    b: number;
};
```

### ColorName

```ts
type ColorName = "black" | "white" | "gray" | "beige" | "brown" | "khaki" | "navy" | "blue" | "green" | "yellow" | "orange" | "red" | "pink" | "purple";
```

### Compose

```ts
type Compose = {

    pinned: string[];

    budget?: number | null;

    seen: string[];
};
```

### ComposedOut

```ts
type ComposedOut = {

    items: ComposedProduct[];

    total: number;

    available_total: number;
};
```

### ComposedProduct

```ts
type ComposedProduct = {

    id: string;
    kind: ProductKind;

    name: string;

    price: number | null;

    list_price: number | null;

    brand: string | null;

    image_url: string | null;
    attributes: Attributes;

    stock: number;

    sizes: SizeOut[];

    trend: string | null;
};
```

### Conditions

```ts
type Conditions = {

    category?: ("skincare" | "lip" | "haircare") | null;
    skin_type?: SkinType | null;

    include: string[];

    exclude: string[];
};
```

### ConfirmPayment

```ts
type ConfirmPayment = {

    payment_key: string;

    amount: number;
};
```

### ConsentKind

```ts
type ConsentKind = "body" | "photo";
```

### ConsentOut

```ts
type ConsentOut = {
    kind: ConsentKind;

    version: string;

    text: string;

    agreed: boolean;
};
```

### Decision

```ts
type Decision = {
    choice: Choice;
};
```

### Edited

```ts
type Edited = {

    id: string;

    items: string[];
};
```

### Error

```ts
type Error = {

    detail: string;
};
```

### Fit

```ts
type Fit = "slim" | "regular" | "oversized";
```

### Found

```ts
type Found = {

    slot: "outer" | "top" | "bottom" | "dress" | "shoes" | "bag";
    color: ColorName | null;
};
```

### GraphPoint

```ts
type GraphPoint = {

    week: string;

    value: number;
};
```

### Group

```ts
type Group = "type" | "color" | "price" | "fit" | "pattern" | "length" | "material" | "mood" | "text";
```

### HTTPValidationError

```ts
type HTTPValidationError = {

    detail?: ValidationError[];
};
```

### HairStyle

```ts
type HairStyle = "long_straight" | "long_wave" | "medium" | "bob";
```

### HomeOut

```ts
type HomeOut = {
    popular: Popular;

    tabs: HomeTab[];
};
```

### HomeTab

```ts
type HomeTab = {
    tab: Tab;

    items: Pick[];

    personal: boolean;

    computed_at: string | null;
};
```

### Image

```ts
type Image = {

    url: string;

    sample: boolean;
};
```

### IngredientOut

```ts
type IngredientOut = {

    raw_name: string;

    name: string | null;

    may_contain: boolean;
};
```

### IngredientSourceOut

```ts
type IngredientSourceOut = {

    label: string;

    sample: boolean;

    url: string | null;

    license: string | null;

    license_url: string | null;

    fetched_on: string | null;
};
```

### JobStatus

```ts
type JobStatus = "queued" | "running" | "done" | "failed" | "canceled";
```

### Kind

```ts
type Kind = "jacket" | "coat" | "puffer" | "fleece" | "tshirt" | "shirt" | "knit" | "hoodie" | "pants" | "jeans" | "slacks" | "shorts" | "skirt" | "mini_skirt" | "long_skirt" | "sneakers" | "loafers" | "boots" | "tint" | "lipstick";
```

### Length

```ts
type Length = "short" | "regular" | "long";
```

### LensReading

```ts
type LensReading = {

    found: Found[];

    sample: boolean;
};
```

### LineOut

```ts
type LineOut = {

    product_id: string;

    size: string;

    quantity: number;

    price: number;

    name: string;

    brand: string | null;

    image_url: string | null;
};
```

### Locks

```ts
type Locks = {

    slots: Slot[];
};
```

### Login

```ts
type Login = {

    email: string;

    password: string;
};
```

### Material

```ts
type Material = "cotton" | "linen" | "wool" | "denim" | "leather" | "faux_leather" | "polyester" | "nylon" | "fleece";
```

### Me

```ts
type Me = {

    id: string;

    email: string;
};
```

### Measurements

```ts
type Measurements = {

    length?: number | null;

    shoulder?: number | null;

    chest?: number | null;

    sleeve?: number | null;

    waist?: number | null;

    hip?: number | null;

    thigh?: number | null;

    rise?: number | null;
};
```

### Memory

```ts
type Memory = {

    remembered: Remembered[];

    owned: Owned[];
};
```

### Mood

```ts
type Mood = "minimal" | "casual" | "street" | "formal" | "romantic" | "sporty" | "vintage";
```

### MyMeasurements

```ts
type MyMeasurements = {

    shoulder?: number | null;

    chest?: number | null;

    waist?: number | null;

    hip?: number | null;

    thigh?: number | null;
};
```

### MySkinType

```ts
type MySkinType = {
    skin_type: SkinType | null;
};
```

### Op

```ts
type Op = "include" | "exclude" | "forget" | "category" | "skin_type" | "reset";
```

### Option

```ts
type Option = {

    label: string;

    wants: Want[];

    pinned: string[];

    budget: number | null;
};
```

### OrderOut

```ts
type OrderOut = {

    id: string;

    seller_name: string | null;
    status: OrderStatus;

    total: number;

    created_at: string;

    lines: LineOut[];
};
```

### OrderStatus

```ts
type OrderStatus = "paid" | "canceling" | "canceled";
```

### Outcome

```ts
type Outcome = "none" | "mixed" | "difference" | "rate";
```

### OutfitConditions

```ts
type OutfitConditions = {

    pinned: string[];

    budget?: number | null;
};
```

### OutfitOut

```ts
type OutfitOut = {

    id: string;

    name: string;

    items: OutfitProduct[];

    total: number;

    available_total: number;
};
```

### OutfitProduct

```ts
type OutfitProduct = {

    id: string;
    kind: ProductKind;

    name: string;

    price: number | null;

    list_price: number | null;

    brand: string | null;

    image_url: string | null;
    attributes: Attributes;

    stock: number;

    sizes: SizeOut[];
};
```

### Owned

```ts
type Owned = {

    source: string;
    product: ProductOut;
};
```

### OwnedItem

```ts
type OwnedItem = {

    product_id: string;

    size: string;

    name: string;

    brand: string | null;

    image_url: string | null;
};
```

### Pattern

```ts
type Pattern = "solid" | "stripe" | "check" | "dot" | "floral" | "graphic";
```

### PaymentConfig

```ts
type PaymentConfig = {

    client_key: string | null;
};
```

### PaymentOut

```ts
type PaymentOut = {

    id: string;

    name: string;

    amount: number;
    status: PaymentStatus;

    orders: OrderOut[];
};
```

### PaymentStatus

```ts
type PaymentStatus = "pending" | "confirming" | "paid" | "failed";
```

### Person

```ts
type Person = "photo" | "face_round" | "face_long" | "face_square";
```

### PersonIn

```ts
type PersonIn = {
    person: Person;
};
```

### Pick

```ts
type Pick = {
    product: ProductOut;

    reasons: Reason[];

    trend: string | null;
};
```

### PickSkinType

```ts
type PickSkinType = {
    skin_type: SkinType;
};
```

### Popular

```ts
type Popular = {

    items: PopularProduct[];

    ranked_at: string | null;

    judged_at: string | null;
};
```

### PopularProduct

```ts
type PopularProduct = {

    id: string;
    kind: ProductKind;

    name: string;

    price: number | null;

    list_price: number | null;

    brand: string | null;

    image_url: string | null;
    attributes: Attributes;

    stock: number;

    trend: string | null;
};
```

### ProductDetail

```ts
type ProductDetail = {

    id: string;
    kind: ProductKind;

    name: string;

    price: number | null;

    list_price: number | null;

    brand: string | null;

    image_url: string | null;
    attributes: Attributes;

    stock: number;

    description: string;

    detail_image_urls: string[];
    source: SourceOut | null;

    seller_name: string | null;

    sizes: SizeOut[];
};
```

### ProductKind

```ts
type ProductKind = "real" | "virtual_seller" | "synthetic";
```

### ProductList

```ts
type ProductList = {

    items: ProductOut[];

    total: number;

    real_total: number;

    brands: string[];

    ranked_at: string | null;
};
```

### ProductOut

```ts
type ProductOut = {

    id: string;
    kind: ProductKind;

    name: string;

    price: number | null;

    list_price: number | null;

    brand: string | null;

    image_url: string | null;
    attributes: Attributes;

    stock: number;
};
```

### ReadOut

```ts
type ReadOut = {
    conditions: SearchConditions;

    ignored: string[];

    sample: boolean;

    failed: boolean;
};
```

### Reason

```ts
type Reason = {

    source: string;

    kind: "view" | "wish" | "cart_add" | "purchase" | "swap" | "jacket";
    slot: Slot;

    after: string;

    before: string | null;

    attributes: ("color" | "fit" | "pattern" | "length" | "material" | "mood" | "style")[];
};
```

### Recommended

```ts
type Recommended = {
    product: ProductOut;

    reasons: string[];

    research: ResearchOut[];

    ingredients: IngredientOut[];
    source: IngredientSourceOut;
};
```

### Remembered

```ts
type Remembered = {

    source: string;

    kind: "view" | "wish" | "cart_add" | "purchase" | "swap" | "jacket";
    slot: Slot;

    after: string;

    before: string | null;

    at: string;

    chosen: Taste[];

    dropped: Taste[];
};
```

### ResearchOut

```ts
type ResearchOut = {

    name: string;

    note: string;

    studies: StudyOut[];
};
```

### SearchConditions

```ts
type SearchConditions = {

    categories: Category[];

    kinds: Kind[];

    colors: ColorName[];

    min_price?: number | null;

    max_price?: number | null;

    fits: Fit[];

    patterns: Pattern[];

    lengths: Length[];

    materials: Material[];

    moods: Mood[];

    text: string;
};
```

### SearchOut

```ts
type SearchOut = {

    items: ProductOut[];

    total: number;

    real_total: number;

    capped: boolean;

    brands: string[];

    loose: boolean;
};
```

### SearchSort

```ts
type SearchSort = "relevance" | "popular" | "price_asc" | "discount" | "price_desc";
```

### Setup

```ts
type Setup = {

    consents: ConsentOut[];
    body: BodyProfile | null;
    person: Person | null;

    photo_expires_at: string | null;
};
```

### Signup

```ts
type Signup = {

    email: string;

    password: string;
};
```

### SizeOut

```ts
type SizeOut = {

    size: string;

    stock: number;
    measurements: Measurements | null;
};
```

### SkinType

```ts
type SkinType = "dry" | "oily" | "combination" | "sensitive";
```

### Slot

```ts
type Slot = "outer" | "top" | "bottom" | "dress" | "shoes" | "bag" | "hair" | "lip";
```

### SlotOut

```ts
type SlotOut = {
    slot: Slot;
    product: OutfitProduct | null;
    hair: HairStyle | null;
    mine: ClothingOut | null;

    locked: boolean;
};
```

### Sort

```ts
type Sort = "popular" | "new" | "price_asc" | "discount";
```

### SourceOut

```ts
type SourceOut = {

    label: string;

    license: string;

    license_url: string;

    url: string;

    fetched_on: string;

    changes: string;
};
```

### Start

```ts
type Start = {

    outfit_id: string;
};
```

### StartPayment

```ts
type StartPayment = {

    amount: number;
};
```

### StudyOut

```ts
type StudyOut = {

    title: string;

    url: string;

    authors: string;

    journal: string;

    year: number;
    outcome: Outcome;

    outcome_name: string;

    finding: string;

    amount: string | null;

    form: string | null;

    who: string;

    people: string | null;

    control: string | null;

    cautions: string[];
};
```

### SwapIn

```ts
type SwapIn = {

    job_id: string;

    slot: "bottom" | "hair" | "lip";

    value: string;

    elapsed_ms?: number | null;
};
```

### Tab

```ts
type Tab = "clothes" | "makeup";
```

### Talk

```ts
type Talk = {

    items: string[];

    pinned: string[];

    budget?: number | null;

    seen: string[];

    said: string;

    wants: Want[];
};
```

### TalkOut

```ts
type TalkOut = {

    items: OutfitProduct[];

    pinned: string[];

    budget: number | null;

    total: number;

    available_total: number;

    changed: Changed[];

    reply: string;

    options: Option[];
};
```

### Taste

```ts
type Taste = {

    attribute: "color" | "fit" | "pattern" | "length" | "material" | "mood" | "style";

    value: string;
};
```

### TermOut

```ts
type TermOut = {

    key: string;

    name: string;

    ingredients: string[];
};
```

### Tool

```ts
type Tool = "products" | "outfit";
```

### TrendGraph

```ts
type TrendGraph = {

    keyword: string;

    points: GraphPoint[];
};
```

### TrendItem

```ts
type TrendItem = {

    keyword: string;
    type: TrendType;

    score: number;

    reason: string;

    year_on_year: number | null;

    week: string;

    judged_at: string;

    products: ProductOut[];
};
```

### TrendList

```ts
type TrendList = {

    items: TrendItem[];

    judged_at: string | null;
};
```

### TrendType

```ts
type TrendType = "steady" | "flash" | "season" | "none";
```

### TryonOut

```ts
type TryonOut = {

    id: string;

    outfit_id: string | null;

    slots: SlotOut[];
    image: Image | null;

    image_pending: boolean;
    candidate: Candidate | null;

    total: number;

    available_total: number;
};
```

### Turn

```ts
type Turn = {

    conditions: Conditions;

    changes: Change[];

    said: string;

    offset: number;
};
```

### TurnOut

```ts
type TurnOut = {
    conditions: Conditions;

    terms: TermOut[];

    items: Recommended[];

    total: number;

    unverified: number;

    unknown: string[];
};
```

### ValidationError

```ts
type ValidationError = {

    loc: (string | number)[];

    msg: string;

    type: string;

    input?: unknown;

    ctx?: Record<string, never>;
};
```

### ViewFrom

```ts
type ViewFrom = "home_popular" | "home" | "search" | "chat" | "list" | "ranking" | "trend" | "outfit" | "tryon" | "cosmetics" | "wishlist";
```

### Want

```ts
type Want = {
    part: Category;
    kind?: Kind | null;
    color?: ColorName | null;
    without?: Kind | null;
    was?: Kind | null;
};
```

### Wear

```ts
type Wear = {

    job_id: string;

    clothing_id: string;
};
```

## 5. 변경·검증

서버 라우터/Pydantic 수정 후 프론트 타입은 직접 편집하지 말고 원본에서 생성한다.

```bash
cd web
npm run api:gen
npm run api:check
npm run typecheck
npm test
```

변경 PR에는 API 소비자, 오류·인증, 추가 필드가 nullable/선택인지, 기존 클라이언트 호환성 여부를 기록한다. 자동 테스트는 `server/tests`, E2E는 `web/e2e`에서 확인한다.

## 출처

- [web/src/api/schema.d.ts](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/web/src/api/schema.d.ts)
- [server/app/main.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/main.py) · [server/app/openapi.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/openapi.py) · [web/package.json](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/web/package.json)
- [server/app/shop/auth.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/auth.py) · [server/app/contract.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/contract.py)
- [server/app/agent/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/agent/router.py)
- [server/app/catalog/open_data.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/open_data.py)
- [server/app/catalog/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/router.py)
- [server/app/cosmetics/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/cosmetics/router.py)
- [server/app/order/orders.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/orders.py)
- [server/app/order/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/router.py)
- [server/app/outfit/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/router.py)
- [server/app/reco/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/router.py)
- [server/app/search/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/search/router.py)
- [server/app/shop/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/router.py)
- [server/app/trend/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/trend/router.py)
- [server/app/tryon/clothes.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/clothes.py)
- [server/app/tryon/person.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/person.py)
- [server/app/tryon/router.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/router.py)
