# TrendFit — ERD / 데이터베이스 명세

> **기준:** [dev @ 386d3f5010a1](https://github.com/Pancheble/TrendFit/tree/386d3f5010a1a90538e4982da576c7e7199a8f5f) (2026-12-29 KST 확인) · 코드 기반 스냅샷 · 배포 DB/실행 환경에서 직접 테스트하지 않음.

## 범위와 읽는 법

- PostgreSQL의 실제 앱 테이블 **41개**, 물리 FK **42개**, Alembic revision **24개**(head `416556dc8859`)를 정리했다. Alembic 자체 버전 추적 테이블은 앱 도메인 수에서 제외했다.
- 마이그레이션의 upgrade를 revision 순서대로 정적 해석하고, 모든 테이블 및 컬럼 이름을 SQLAlchemy 모델과 교차 확인했다. 실제 DB에 접속한 결과는 아니다.
- PK = 기본 키, FK = 외래 키, UK = 단일 열 유일성. 복합 키와 제약은 표 아래에 명시한다. 관계의 점선은 비식별 관계(실제 FK), 실선은 FK가 자식 PK의 일부인 식별 관계. **논리 참조(물리 FK가 아님)**는 별도 표에 둔다.
- 다이어그램은 Markdown Mermaid를 지원하는 GitHub/GitBook에서 보인다. 전체 관계 지도는 [ERD.svg](ERD.svg)로 제공하며 도메인별 그림은 이 문서에 포함한다.

| 도메인 | 테이블 수 | 대표 테이블 |
|---|---:|---|
| 상품·카탈로그 | 10 | `sellers`, `products`, `product_sizes`, `product_embeddings`, `tag_runs`, `product_tags`, `tag_reviews`, `abo_items`, `obf_items`, `duplicate_reviews` |
| 계정·프로필·찜 | 6 | `users`, `login_sessions`, `login_attempts`, `body_measurements`, `wishlist_items`, `consents` |
| 장바구니·주문·결제 | 4 | `cart_items`, `payments`, `orders`, `order_lines` |
| 코디 | 3 | `outfit_items`, `outfits`, `outfit_saves` |
| 행동·개인화 | 8 | `actions`, `rankings`, `ranking_runs`, `slot_preferences`, `forgotten_evidence`, `homes`, `home_items`, `home_orders` |
| 트렌드 수집·판정 | 4 | `trends`, `datalab_calls`, `collected_posts`, `found_keywords` |
| 가상 피팅·사진 | 4 | `photos`, `clothes`, `tryons`, `tryon_jobs` |
| 화장품 성분 | 2 | `ingredient_lists`, `product_ingredients` |

## 1. 전체 관계 (핵심 경로)

- 회원 → 찜/장바구니/결제/행동/코디/사진
- 상품 → 상품 사이즈/임베딩/태깅/성분/랭킹/추천/코디 구성
- 결제 → 판매자별 주문 → 주문 줄 (가격과 이름 스냅샷)
- 행동 → 칸별 취향 → 홈 추천은 배치 처리 흐름이지 직접 FK 관계가 아니다.
- 수집 글 → 키워드 → 트렌드 판정은 키워드 기반 흐름이지 직접 FK 관계가 아니다.

## 2. 상품·카탈로그

```mermaid
erDiagram
    abo_items {
        VARCHAR source_id PK
        JSONB data "nullable"
        VARCHAR dropped "nullable"
        VARCHAR source_url
        DATE fetched_on
        VARCHAR signature "nullable"
        VARCHAR photo_error "nullable"
        UUID product_id FK "nullable"
    }
    duplicate_reviews {
        VARCHAR source PK
        VARCHAR one PK
        VARCHAR other PK
        VARCHAR reason
        BOOLEAN same "nullable"
        TIMESTAMPTZ resolved_at "nullable"
    }
    obf_items {
        VARCHAR source_id PK
        JSONB data "nullable"
        VARCHAR dropped "nullable"
        VARCHAR source_url
        DATE fetched_on
        VARCHAR signature "nullable"
        VARCHAR photo_error "nullable"
        UUID product_id FK "nullable"
    }
    product_embeddings {
        UUID product_id PK, FK
        VARCHAR model PK
        ARRAY_REAL vector
    }
    product_sizes {
        UUID product_id PK, FK
        VARCHAR size PK
        INTEGER position
        INTEGER stock
        JSONB measurements "nullable"
    }
    product_tags {
        UUID product_id PK, FK
        VARCHAR attribute PK
        VARCHAR source PK
        JSONB value
        FLOAT confidence
        BOOLEAN applied
    }
    products {
        UUID id PK
        VARCHAR_20 kind
        VARCHAR name
        INTEGER price "nullable"
        JSONB attributes
        TIMESTAMPTZ created_at
        INTEGER list_price "nullable"
        UUID seller_id FK "nullable"
        VARCHAR brand "nullable"
        VARCHAR description
        VARCHAR image_url "nullable"
        VARCHAR source "nullable"
        VARCHAR license "nullable"
        VARCHAR source_url "nullable"
        DATE fetched_on "nullable"
        ARRAY_VARCHAR detail_image_urls
    }
    sellers {
        UUID id PK
        VARCHAR name
    }
    tag_reviews {
        UUID product_id PK, FK
        VARCHAR attribute PK
        VARCHAR reason
        JSONB value "nullable"
        TIMESTAMPTZ resolved_at "nullable"
    }
    tag_runs {
        BIGINT id PK
        UUID product_id FK
        VARCHAR tagger
        VARCHAR fingerprint
        VARCHAR error "nullable"
        NUMERIC_12__6 cost_usd
        INTEGER duration_ms
        TIMESTAMPTZ created_at
    }
    products |o..o{ abo_items : "product_id"
    products |o..o{ obf_items : "product_id"
    products ||--o{ product_embeddings : "product_id"
    products ||--o{ product_sizes : "product_id"
    products ||--o{ product_tags : "product_id"
    products ||--o{ tag_reviews : "product_id"
    products ||..o{ tag_runs : "product_id"
    sellers |o..o{ products : "seller_id"
```

### `sellers`

모델: Seller

원본: [Seller](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0003`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `name` | `VARCHAR` | N | — | — |

- PK: `id`
- UNIQUE: `name` `uq_sellers_name`

### `products`

모델: Product

원본: [Product](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0001`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `kind` | `VARCHAR(20)` | N | — | — |
| `name` | `VARCHAR` | N | — | — |
| `price` | `INTEGER` | Y | — | — |
| `attributes` | `JSONB` | N | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |
| `list_price` | `INTEGER` | Y | — | 정가. price보다 크면 세일이다 |
| `seller_id` | `UUID` | Y | FK → sellers.id | — |
| `brand` | `VARCHAR` | Y | — | — |
| `description` | `VARCHAR` | N | — | — |
| `image_url` | `VARCHAR` | Y | — | — |
| `source` | `VARCHAR` | Y | — | sources.py의 이름 |
| `license` | `VARCHAR` | Y | — | — |
| `source_url` | `VARCHAR` | Y | — | — |
| `fetched_on` | `DATE` | Y | — | — |
| `detail_image_urls` | `ARRAY(VARCHAR)` | N | — | DB: {} |

- PK: `id`
- FK: (seller_id) → `sellers(id)` · ON DELETE NO ACTION
- CHECK: `kind IN ('real', 'virtual_seller', 'synthetic')`
- CHECK: `price > 0`
- CHECK: `list_price >= price`
- CHECK: `kind <> 'virtual_seller' OR price IS NOT NULL`
- INDEX `ix_products_source`: `source`

### `product_sizes`

사이즈별 재고와 실측. 화장품처럼 사이즈가 없는 상품도 한 줄을 갖는다.

원본: [ProductSize](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0003`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `product_id` | `UUID` | N | PK / FK → products.id | — |
| `size` | `VARCHAR` | N | PK | — |
| `position` | `INTEGER` | N | — | 작은 사이즈부터 |
| `stock` | `INTEGER` | N | — | — |
| `measurements` | `JSONB` | Y | — | — |

- PK: `product_id`, `size`
- FK: (product_id) → `products(id)` · ON DELETE CASCADE
- CHECK: `stock >= 0`

### `product_embeddings`

임베딩 자리. 모델을 아직 정하지 않아 차원을 고정하지 않는다.

원본: [ProductEmbedding](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0001`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `product_id` | `UUID` | N | PK / FK → products.id | — |
| `model` | `VARCHAR` | N | PK | — |
| `vector` | `ARRAY(REAL)` | N | — | — |

- PK: `product_id`, `model`
- FK: (product_id) → `products(id)` · ON DELETE CASCADE

### `tag_runs`

상품 하나를 한 번 태깅한 기록. 상품의 지금 상태는 마지막 줄이다.

원본: [TagRun](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0013`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `BIGINT` | N | PK | IDENTITY |
| `product_id` | `UUID` | N | FK → products.id | — |
| `tagger` | `VARCHAR` | N | — | 태깅한 모델. tagger.NAME이다 |
| `fingerprint` | `VARCHAR` | N | — | 태깅한 내용. 같으면 다시 부르지 않는다 |
| `error` | `VARCHAR` | Y | — | 실패한 원인. 성공이면 null이다 |
| `cost_usd` | `NUMERIC(12, 6)` | N | — | 실패해도 쓴 만큼 남는다 |
| `duration_ms` | `INTEGER` | N | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |

- PK: `id`
- FK: (product_id) → `products(id)` · ON DELETE CASCADE
- INDEX `ix_tag_runs_product_id`: `product_id`

### `product_tags`

출처마다 읽은 속성 값. 상품 속성에 쓰지 않은 값도 남긴다.

원본: [ProductTag](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0013`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `product_id` | `UUID` | N | PK / FK → products.id | — |
| `attribute` | `VARCHAR` | N | PK | — |
| `source` | `VARCHAR` | N | PK | — |
| `value` | `JSONB` | N | — | — |
| `confidence` | `FLOAT` | N | — | — |
| `applied` | `BOOLEAN` | N | — | 이 값으로 상품 속성을 채웠다 |

- PK: `product_id`, `attribute`, `source`
- FK: (product_id) → `products(id)` · ON DELETE CASCADE

### `tag_reviews`

사람이 볼 속성. resolved_at이 null이면 기다리는 중이다.

원본: [TagReview](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0013`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `product_id` | `UUID` | N | PK / FK → products.id | — |
| `attribute` | `VARCHAR` | N | PK | — |
| `reason` | `VARCHAR` | N | — | — |
| `value` | `JSONB` | Y | — | — |
| `resolved_at` | `TIMESTAMPTZ` | Y | — | — |

- PK: `product_id`, `attribute`
- FK: (product_id) → `products(id)` · ON DELETE CASCADE

### `abo_items`

공급처의 상품 정보. 파이프라인이 어디까지 했는지도 여기에 남는다.

원본: [AboItem](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0018`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `source_id` | `VARCHAR` | N | PK | — |
| `data` | `JSONB` | Y | — | — |
| `dropped` | `VARCHAR` | Y | — | 등록하지 않은 이유. 등록할 것이면 null이다 |
| `source_url` | `VARCHAR` | N | — | — |
| `fetched_on` | `DATE` | N | — | — |
| `signature` | `VARCHAR` | Y | — | 사진의 지문(photos.signature) |
| `photo_error` | `VARCHAR` | Y | — | 사진을 못 받은 원인. 다시 돌리면 또 받아 본다 |
| `product_id` | `UUID` | Y | FK → products.id | — |

- PK: `source_id`
- FK: (product_id) → `products(id)` · ON DELETE SET NULL
- INDEX `ix_abo_items_product_id`: `product_id`

### `obf_items`

공급처의 상품 정보. 파이프라인이 어디까지 했는지도 여기에 남는다.

원본: [ObfItem](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0018`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `source_id` | `VARCHAR` | N | PK | — |
| `data` | `JSONB` | Y | — | — |
| `dropped` | `VARCHAR` | Y | — | 등록하지 않은 이유. 등록할 것이면 null이다 |
| `source_url` | `VARCHAR` | N | — | — |
| `fetched_on` | `DATE` | N | — | — |
| `signature` | `VARCHAR` | Y | — | 사진의 지문(photos.signature) |
| `photo_error` | `VARCHAR` | Y | — | 사진을 못 받은 원인. 다시 돌리면 또 받아 본다 |
| `product_id` | `UUID` | Y | FK → products.id | — |

- PK: `source_id`
- FK: (product_id) → `products(id)` · ON DELETE SET NULL
- INDEX `ix_obf_items_product_id`: `product_id`

### `duplicate_reviews`

같은 상품인지 애매한 짝. same이 null이면 사람을 기다리는 중이다.

원본: [DuplicateReview](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/catalog/models.py) · 도입 revision `0018`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `source` | `VARCHAR` | N | PK | — |
| `one` | `VARCHAR` | N | PK | source_id. one < other |
| `other` | `VARCHAR` | N | PK | — |
| `reason` | `VARCHAR` | N | — | — |
| `same` | `BOOLEAN` | Y | — | — |
| `resolved_at` | `TIMESTAMPTZ` | Y | — | — |

- PK: `source`, `one`, `other`

## 3. 계정·프로필·찜

```mermaid
erDiagram
    body_measurements {
        UUID user_id PK, FK
        FLOAT shoulder "nullable"
        FLOAT chest "nullable"
        FLOAT waist "nullable"
        FLOAT hip "nullable"
        FLOAT thigh "nullable"
        Double height_cm "nullable"
        Double weight_kg "nullable"
        INTEGER shoe_mm "nullable"
        VARCHAR skin_type "nullable"
    }
    consents {
        UUID id PK
        UUID user_id FK
        VARCHAR kind
        VARCHAR version
        VARCHAR text
        TIMESTAMPTZ agreed_at
    }
    login_attempts {
        VARCHAR email PK
        INTEGER attempts
        TIMESTAMPTZ since
    }
    login_sessions {
        VARCHAR token_hash PK
        UUID user_id FK
        TIMESTAMPTZ expires_at
    }
    users {
        UUID id PK
        VARCHAR email
        VARCHAR password_hash
        TIMESTAMPTZ created_at
        VARCHAR tryon_person "nullable"
    }
    wishlist_items {
        UUID user_id PK, FK
        UUID product_id PK, FK
        TIMESTAMPTZ created_at
    }
    products {
        UUID id PK
        UUID seller_id FK "nullable"
    }
    products ||--o{ wishlist_items : "product_id"
    users ||--o{ wishlist_items : "user_id"
    users ||--o| body_measurements : "user_id"
    users ||..o{ consents : "user_id"
    users ||..o{ login_sessions : "user_id"
```

### `users`

회원. 행동 기록과 취향은 `users.id`에 잇는다.

원본: [User](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/models.py) · 도입 revision `0002`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `email` | `VARCHAR` | N | — | 소문자로 저장한다 |
| `password_hash` | `VARCHAR` | N | — | Argon2id |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |
| `tryon_person` | `VARCHAR` | Y | — | 입어 보기에 쓸 모습(tryon.models.Person) |

- PK: `id`
- UNIQUE: `email` `uq_users_email`

### `login_sessions`

로그인 상태. 쿠키의 토큰은 저장하지 않고 SHA-256만 둔다.

원본: [LoginSession](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/models.py) · 도입 revision `0002`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `token_hash` | `VARCHAR` | N | PK | — |
| `user_id` | `UUID` | N | FK → users.id | — |
| `expires_at` | `TIMESTAMPTZ` | N | — | — |

- PK: `token_hash`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- INDEX `ix_login_sessions_user_id`: `user_id`

### `login_attempts`

이메일별 로그인 시도. 없는 계정도 똑같이 세어 계정이 있는지 드러나지 않게 한다.

원본: [LoginAttempt](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/models.py) · 도입 revision `0002`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `email` | `VARCHAR` | N | PK | — |
| `attempts` | `INTEGER` | N | — | — |
| `since` | `TIMESTAMPTZ` | N | — | — |

- PK: `email`

### `body_measurements`

내 치수(cm)와 피부 타입. 개인 정보라 본인만 읽고 쓰고, 로그에 남기지 않는다.

원본: [BodyMeasurements](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/models.py) · 도입 revision `0004`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → users.id | — |
| `shoulder` | `FLOAT` | Y | — | — |
| `chest` | `FLOAT` | Y | — | — |
| `waist` | `FLOAT` | Y | — | — |
| `hip` | `FLOAT` | Y | — | — |
| `thigh` | `FLOAT` | Y | — | — |
| `height_cm` | `Double()` | Y | — | — |
| `weight_kg` | `Double()` | Y | — | — |
| `shoe_mm` | `INTEGER` | Y | — | — |
| `skin_type` | `VARCHAR` | Y | — | — |

- PK: `user_id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE

### `wishlist_items`

찜한 상품. 저장한 코디는 `outfit_saves`에 따로 둔다.

원본: [WishlistItem](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/models.py) · 도입 revision `0005`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → users.id | — |
| `product_id` | `UUID` | N | PK / FK → products.id | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |

- PK: `user_id`, `product_id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- FK: (product_id) → `products(id)` · ON DELETE CASCADE

### `consents`

언제 어떤 내용에 동의했는지. 문구가 바뀌어도 그때 본 글이 남는다.

원본: [Consent](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/shop/models.py) · 도입 revision `0011`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `user_id` | `UUID` | N | FK → users.id | — |
| `kind` | `VARCHAR` | N | — | — |
| `version` | `VARCHAR` | N | — | — |
| `text` | `VARCHAR` | N | — | — |
| `agreed_at` | `TIMESTAMPTZ` | N | — | DB: sa.text('now()') |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- INDEX `ix_consents_user_id`: `user_id`

## 4. 장바구니·주문·결제

```mermaid
erDiagram
    cart_items {
        UUID user_id PK, FK
        UUID product_id PK, FK
        VARCHAR size PK, FK
        INTEGER quantity
        BOOLEAN selected
        TIMESTAMPTZ created_at
    }
    order_lines {
        UUID payment_id PK, FK
        UUID product_id PK
        VARCHAR size PK
        INTEGER quantity
        INTEGER price
        VARCHAR name
        VARCHAR brand "nullable"
        VARCHAR image_url "nullable"
        UUID seller_id FK "nullable"
        UUID order_id FK "nullable"
    }
    orders {
        UUID id PK
        UUID payment_id FK
        UUID seller_id FK "nullable"
        VARCHAR status
        INTEGER total
        UUID cancel_key "nullable"
        TIMESTAMPTZ asked_at "nullable"
        TIMESTAMPTZ created_at
    }
    payments {
        UUID id PK
        UUID user_id FK
        VARCHAR status
        VARCHAR name
        INTEGER amount
        VARCHAR payment_key "nullable"
        VARCHAR failure "nullable"
        TIMESTAMPTZ expires_at
        TIMESTAMPTZ asked_at "nullable"
        TIMESTAMPTZ created_at
    }
    product_sizes {
        UUID product_id PK, FK
        VARCHAR size PK
    }
    sellers {
        UUID id PK
    }
    users {
        UUID id PK
    }
    orders |o..o{ order_lines : "order_id"
    payments ||--o{ order_lines : "payment_id"
    payments ||..o{ orders : "payment_id"
    product_sizes ||--o{ cart_items : "product_id+size"
    sellers |o..o{ order_lines : "seller_id"
    sellers |o..o{ orders : "seller_id"
    users ||--o{ cart_items : "user_id"
    users ||..o{ payments : "user_id"
```

### `cart_items`

장바구니 한 줄. 가격은 담지 않고 볼 때마다 상품의 지금 값을 쓴다.

원본: [CartItem](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/models.py) · 도입 revision `0005`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → users.id | — |
| `product_id` | `UUID` | N | PK / FK → product_sizes.product_id | — |
| `size` | `VARCHAR` | N | PK / FK → product_sizes.size | — |
| `quantity` | `INTEGER` | N | — | — |
| `selected` | `BOOLEAN` | N | — | DB: true |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |

- PK: `user_id`, `product_id`, `size`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- FK: (product_id, size) → `product_sizes(product_id, size)` · ON DELETE CASCADE
- CHECK: `quantity > 0`

### `payments`

결제 한 번. 판매자가 여럿이어도 하나다. id가 결제대행사에 보내는 주문 번호다.

원본: [Payment](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/models.py) · 도입 revision `0012`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `user_id` | `UUID` | N | FK → users.id | — |
| `status` | `VARCHAR` | N | — | ORM: PaymentStatus.PENDING |
| `name` | `VARCHAR` | N | — | 결제창에 보이는 이름 |
| `amount` | `INTEGER` | N | — | 재고를 잡을 때 서버가 계산한 값 |
| `payment_key` | `VARCHAR` | Y | — | 결제대행사의 번호 |
| `failure` | `VARCHAR` | Y | — | 실패한 이유. 화면에 보인다 |
| `expires_at` | `TIMESTAMPTZ` | N | — | — |
| `asked_at` | `TIMESTAMPTZ` | Y | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.text('now()') |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- CHECK: `amount > 0`
- UNIQUE: `payment_key` `uq_payments_payment_key`
- INDEX `ix_payments_status`: `status`
- INDEX `ix_payments_user_id`: `user_id`
- UNIQUE INDEX `ix_payments_user_id_pending`: `user_id` · WHERE `sa.text("status = 'pending'")`

### `orders`

판매자 한 곳의 주문. 결제가 끝나야 생기고, 취소도 이 단위로 한다.

원본: [Order](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/models.py) · 도입 revision `0012`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `payment_id` | `UUID` | N | FK → payments.id | — |
| `seller_id` | `UUID` | Y | FK → sellers.id | — |
| `status` | `VARCHAR` | N | — | ORM: OrderStatus.PAID |
| `total` | `INTEGER` | N | — | — |
| `cancel_key` | `UUID` | Y | — | — |
| `asked_at` | `TIMESTAMPTZ` | Y | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.text('now()') |

- PK: `id`
- FK: (payment_id) → `payments(id)` · ON DELETE CASCADE
- FK: (seller_id) → `sellers(id)` · ON DELETE NO ACTION
- UNIQUE: `payment_id, seller_id` `NULLS NOT DISTINCT`
- INDEX `ix_orders_status`: `status`

### `order_lines`

주문한 상품. 재고를 잡을 때의 이름과 가격을 남긴다.

원본: [OrderLine](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/order/models.py) · 도입 revision `0012`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `payment_id` | `UUID` | N | PK / FK → payments.id | — |
| `product_id` | `UUID` | N | PK | — |
| `size` | `VARCHAR` | N | PK | — |
| `quantity` | `INTEGER` | N | — | — |
| `price` | `INTEGER` | N | — | — |
| `name` | `VARCHAR` | N | — | — |
| `brand` | `VARCHAR` | Y | — | — |
| `image_url` | `VARCHAR` | Y | — | — |
| `seller_id` | `UUID` | Y | FK → sellers.id | — |
| `order_id` | `UUID` | Y | FK → orders.id | — |

- PK: `payment_id`, `product_id`, `size`
- FK: (order_id) → `orders(id)` · ON DELETE CASCADE
- FK: (payment_id) → `payments(id)` · ON DELETE CASCADE
- FK: (seller_id) → `sellers(id)` · ON DELETE NO ACTION
- CHECK: `quantity > 0`
- INDEX `ix_order_lines_order_id`: `order_id`

## 5. 코디

```mermaid
erDiagram
    outfit_items {
        UUID outfit_id PK, FK
        INTEGER position PK
        UUID product_id FK
    }
    outfit_saves {
        UUID user_id PK, FK
        UUID outfit_id PK, FK
        TIMESTAMPTZ created_at
    }
    outfits {
        UUID id PK
        VARCHAR name UK
        INTEGER position
        UUID user_id FK "nullable"
    }
    products {
        UUID id PK
        UUID seller_id FK "nullable"
    }
    users {
        UUID id PK
    }
    outfits ||--o{ outfit_items : "outfit_id"
    outfits ||--o{ outfit_saves : "outfit_id"
    products ||..o{ outfit_items : "product_id"
    users |o..o{ outfits : "user_id"
    users ||--o{ outfit_saves : "user_id"
```

### `outfit_items`

코디의 상품 하나. 칸(아우터, 하의, 립 등)은 상품의 카테고리다.

원본: [OutfitItem](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/models.py) · 도입 revision `0007`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `outfit_id` | `UUID` | N | PK / FK → outfits.id | — |
| `position` | `INTEGER` | N | PK | — |
| `product_id` | `UUID` | N | FK → products.id | — |

- PK: `outfit_id`, `position`
- FK: (outfit_id) → `outfits(id)` · ON DELETE CASCADE
- FK: (product_id) → `products(id)` · ON DELETE CASCADE
- UNIQUE: `outfit_id, product_id` `복합 제약`

### `outfits`

사람이 미리 묶은 코디(MVP)와, 회원이 그것을 말로 고쳐 저장한 코디.

원본: [Outfit](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/models.py) · 도입 revision `0007`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | — |
| `name` | `VARCHAR` | N | UK | — |
| `position` | `INTEGER` | N | — | 목록에서 보이는 순서 |
| `user_id` | `UUID` | Y | FK → users.id | — |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- INDEX `ix_outfits_user_id`: `user_id`
- UNIQUE INDEX `uq_outfits_shared_name`: `name` · WHERE `sa.text('user_id IS NULL')`

### `outfit_saves`

저장한 코디

원본: [OutfitSave](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/outfit/models.py) · 도입 revision `0007`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → users.id | — |
| `outfit_id` | `UUID` | N | PK / FK → outfits.id | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |

- PK: `user_id`, `outfit_id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- FK: (outfit_id) → `outfits(id)` · ON DELETE CASCADE

## 6. 행동·개인화

```mermaid
erDiagram
    actions {
        BIGINT id PK
        UUID user_id FK
        VARCHAR kind
        UUID product_id "nullable"
        JSONB detail
        VARCHAR dedup_key "nullable"
        TIMESTAMPTZ created_at
    }
    forgotten_evidence {
        UUID user_id PK, FK
        VARCHAR source PK
        TIMESTAMPTZ forgotten_at
    }
    home_items {
        UUID user_id PK, FK
        VARCHAR tab PK
        INTEGER position PK
        UUID product_id FK
        JSONB reasons
    }
    home_orders {
        BIGINT id PK
        UUID user_id FK
        VARCHAR tab
        VARCHAR model
        JSONB score_order
        JSONB llm_order "nullable"
        BOOLEAN shown
        VARCHAR error "nullable"
        INTEGER input_tokens
        INTEGER output_tokens
        NUMERIC_12__6 cost_usd
        INTEGER duration_ms
        TIMESTAMPTZ created_at
    }
    homes {
        UUID user_id PK, FK
        TIMESTAMPTZ computed_at
        BOOLEAN stale
        BOOLEAN personal
    }
    ranking_runs {
        INTEGER id PK
        TIMESTAMPTZ computed_at
    }
    rankings {
        UUID product_id PK, FK
        INTEGER score
    }
    slot_preferences {
        UUID user_id PK, FK
        VARCHAR slot PK
        VARCHAR attribute PK
        VARCHAR value PK
        FLOAT score
        FLOAT confidence
    }
    products {
        UUID id PK
        UUID seller_id FK "nullable"
    }
    users {
        UUID id PK
    }
    homes ||--o{ home_items : "user_id"
    products ||--o| rankings : "product_id"
    products ||..o{ home_items : "product_id"
    users ||--o{ forgotten_evidence : "user_id"
    users ||--o{ slot_preferences : "user_id"
    users ||--o| homes : "user_id"
    users ||..o{ actions : "user_id"
    users ||..o{ home_orders : "user_id"
```

### `actions`

행동 원본. 쌓기만 하고 고치지 않는다(DB 트리거가 UPDATE를 막는다).

원본: [Action](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0006`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `BIGINT` | N | PK | IDENTITY |
| `user_id` | `UUID` | N | FK → users.id | — |
| `kind` | `VARCHAR` | N | — | — |
| `product_id` | `UUID` | Y | — | — |
| `detail` | `JSONB` | N | — | — |
| `dedup_key` | `VARCHAR` | Y | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- UNIQUE: `user_id, dedup_key` `복합 제약`

### `rankings`

랭킹 배치의 결과. 점수가 있는 상품만 있고, 배치마다 통째로 바꾼다.

원본: [Ranking](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0008`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `product_id` | `UUID` | N | PK / FK → products.id | — |
| `score` | `INTEGER` | N | — | — |

- PK: `product_id`
- FK: (product_id) → `products(id)` · ON DELETE CASCADE

### `ranking_runs`

마지막으로 랭킹을 만든 때. 한 줄이다. 기록이 없어 순위가 비어도 남는다.

원본: [RankingRun](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0008`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `INTEGER` | N | PK | — |
| `computed_at` | `TIMESTAMPTZ` | N | — | — |

- PK: `id`

### `slot_preferences`

취향 배치의 결과. 행동이 있는 사람, 칸, 속성만 있고 배치마다 통째로 바꾼다.

원본: [SlotPreference](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0010`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → users.id | — |
| `slot` | `VARCHAR` | N | PK | — |
| `attribute` | `VARCHAR` | N | PK | color, fit, ... |
| `value` | `VARCHAR` | N | PK | navy, slim, ... |
| `score` | `FLOAT` | N | — | -1(피한다)~1(고른다) |
| `confidence` | `FLOAT` | N | — | 0(인기 그대로)~1(그 사람 그대로) |

- PK: `user_id`, `slot`, `attribute`, `value`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE

### `forgotten_evidence`

사용자가 지운 근거. 이때까지의 그 행동을 배치가 건너뛴다.

원본: [Forgotten](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0014`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → users.id | — |
| `source` | `VARCHAR` | N | PK | — |
| `forgotten_at` | `TIMESTAMPTZ` | N | — | DB: sa.text('now()') |

- PK: `user_id`, `source`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE

### `homes`

배치가 한 사람의 홈을 마지막으로 만든 때.

원본: [Home](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0014`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → users.id | — |
| `computed_at` | `TIMESTAMPTZ` | N | — | — |
| `stale` | `BOOLEAN` | N | — | DB: false |
| `personal` | `BOOLEAN` | N | — | DB: true |

- PK: `user_id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE

### `home_items`

홈의 추천 하나와, 그 순위에 실제로 쓰인 근거.

원본: [HomeItem](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0014`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `user_id` | `UUID` | N | PK / FK → homes.user_id | — |
| `tab` | `VARCHAR` | N | PK | — |
| `position` | `INTEGER` | N | PK | — |
| `product_id` | `UUID` | N | FK → products.id | — |
| `reasons` | `JSONB` | N | — | — |

- PK: `user_id`, `tab`, `position`
- FK: (user_id) → `homes(user_id)` · ON DELETE CASCADE
- FK: (product_id) → `products(id)` · ON DELETE CASCADE

### `home_orders`

LLM에 한 번 물어본 기록. 점수만 쓴 순서와 비교하려고 쌓기만 한다.

원본: [HomeOrder](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/reco/models.py) · 도입 revision `0020`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `BIGINT` | N | PK | IDENTITY |
| `user_id` | `UUID` | N | FK → users.id | — |
| `tab` | `VARCHAR` | N | — | — |
| `model` | `VARCHAR` | N | — | 물어본 모델. llm.NAME이다 |
| `score_order` | `JSONB` | N | — | — |
| `llm_order` | `JSONB` | Y | — | — |
| `shown` | `BOOLEAN` | N | — | LLM의 순서를 홈에 썼다. 예시의 답이면 쓰지 않는다 |
| `error` | `VARCHAR` | Y | — | 실패한 원인. 성공이면 null이다 |
| `input_tokens` | `INTEGER` | N | — | — |
| `output_tokens` | `INTEGER` | N | — | — |
| `cost_usd` | `NUMERIC(12, 6)` | N | — | — |
| `duration_ms` | `INTEGER` | N | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- INDEX `ix_home_orders_user_id`: `user_id`

## 7. 트렌드 수집·판정

```mermaid
erDiagram
    collected_posts {
        VARCHAR digest PK
        VARCHAR source
        VARCHAR body
        JSONB hashtags
        TIMESTAMPTZ posted_at
    }
    datalab_calls {
        DATE day PK
        INTEGER count
    }
    found_keywords {
        VARCHAR name PK
        TIMESTAMPTZ found_at
    }
    trends {
        VARCHAR keyword PK
        VARCHAR type
        INTEGER score
        VARCHAR reason
        INTEGER year_on_year "nullable"
        DATE week
        TIMESTAMPTZ judged_at
    }
```

### `trends`

키워드의 마지막 판정. 우리가 계산한 것만 두고 검색량은 두지 않는다.

원본: [Trend](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/trend/models.py) · 도입 revision `0016`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `keyword` | `VARCHAR` | N | PK | — |
| `type` | `VARCHAR` | N | — | — |
| `score` | `INTEGER` | N | — | 0~100 |
| `reason` | `VARCHAR` | N | — | 화면에 보이는 문장 |
| `year_on_year` | `INTEGER` | Y | — | — |
| `week` | `DATE` | N | — | 판정에 쓴 마지막 주의 첫날 |
| `judged_at` | `TIMESTAMPTZ` | N | — | — |

- PK: `keyword`

### `datalab_calls`

날마다 데이터랩에 보낸 수. 다시 물은 것도 센다.

원본: [DatalabCalls](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/trend/models.py) · 도입 revision `0016`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `day` | `DATE` | N | PK | — |
| `count` | `INTEGER` | N | — | — |

- PK: `day`

### `collected_posts`

매체에서 모은 글. 본문, 해시태그, 게시 시각, 출처만 둔다(쓴 사람은 두지 않는다).

원본: [CollectedPost](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/trend/models.py) · 도입 revision `0024`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `digest` | `VARCHAR` | N | PK | 같은 글을 거르는 값 |
| `source` | `VARCHAR` | N | — | — |
| `body` | `VARCHAR` | N | — | — |
| `hashtags` | `JSONB` | N | — | — |
| `posted_at` | `TIMESTAMPTZ` | N | — | — |

- PK: `digest`
- INDEX `ix_collected_posts_posted_at`: `posted_at`

### `found_keywords`

모은 글에서 찾았고 검색량으로 유행이 확인된 키워드. keywords.json의 말과 함께 판정한다.

원본: [FoundKeyword](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/trend/models.py) · 도입 revision `0024`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `name` | `VARCHAR` | N | PK | — |
| `found_at` | `TIMESTAMPTZ` | N | — | — |

- PK: `name`

## 8. 가상 피팅·사진

```mermaid
erDiagram
    clothes {
        UUID id PK
        UUID user_id FK
        VARCHAR slot
        VARCHAR color "nullable"
        BYTEA data
        TIMESTAMPTZ created_at
    }
    photos {
        UUID id PK
        UUID user_id FK
        BYTEA data
        TIMESTAMPTZ created_at
    }
    tryon_jobs {
        UUID id PK
        UUID tryon_id FK
        VARCHAR slot "nullable"
        JSONB slots
        VARCHAR status
        INTEGER attempts
        TIMESTAMPTZ lease_until "nullable"
        BYTEA image "nullable"
        VARCHAR media_type "nullable"
        BOOLEAN sample "nullable"
        VARCHAR choice "nullable"
        TIMESTAMPTZ created_at
        UUID photo_id FK "nullable"
        VARCHAR face "nullable"
        BOOLEAN sealed
        INTEGER elapsed_ms "nullable"
    }
    tryons {
        UUID id PK
        UUID user_id FK
        UUID outfit_id FK "nullable"
        JSONB slots
        JSONB locked
        UUID image_job_id "nullable"
        UUID candidate_job_id "nullable"
        TIMESTAMPTZ created_at
    }
    outfits {
        UUID id PK
        UUID user_id FK "nullable"
    }
    users {
        UUID id PK
    }
    outfits |o..o{ tryons : "outfit_id"
    photos |o..o{ tryon_jobs : "photo_id"
    tryons ||..o{ tryon_jobs : "tryon_id"
    users ||..o{ clothes : "user_id"
    users ||..o{ tryons : "user_id"
    users ||..o| photos : "user_id"
```

### `photos`

내 사진 한 장. data는 암호화한 JPEG이고 storage.py로만 읽고 쓴다.

원본: [Photo](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/models.py) · 도입 revision `0011`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `user_id` | `UUID` | N | FK → users.id | — |
| `data` | `BYTEA` | N | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.text('now()') |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- UNIQUE: `user_id` `uq_photos_user_id`
- INDEX `ix_photos_created_at`: `created_at`

### `clothes`

렌즈로 넣은 내 옷 한 벌. 가진 옷이지만 상품이 아니라서 상품 표에 넣지 않는다.

원본: [Clothing](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/models.py) · 도입 revision `0022`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `user_id` | `UUID` | N | FK → users.id | — |
| `slot` | `VARCHAR` | N | — | 옷의 종류. 들어갈 칸과 같다 |
| `color` | `VARCHAR` | Y | — | 모르면 null |
| `data` | `BYTEA` | N | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.text('now()') |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- INDEX `ix_clothes_user_id`: `user_id`
- INDEX `ix_clothes_created_at`: `created_at`

### `tryons`

입어 보기 한 번. slots와 image_job_id가 "지금" 모습이다.

원본: [Tryon](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/models.py) · 도입 revision `0009`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `user_id` | `UUID` | N | FK → users.id | — |
| `outfit_id` | `UUID` | Y | FK → outfits.id | — |
| `slots` | `JSONB` | N | — | — |
| `locked` | `JSONB` | N | — | ORM: list · 고정한 칸 |
| `image_job_id` | `UUID` | Y | — | — |
| `candidate_job_id` | `UUID` | Y | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |

- PK: `id`
- FK: (user_id) → `users(id)` · ON DELETE CASCADE
- FK: (outfit_id) → `outfits(id)` · ON DELETE SET NULL

### `tryon_jobs`

이미지 작업 하나. id가 작업 번호이고, 칸 바꾸기면 행동 기록의 swap_id다.

원본: [TryonJob](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/tryon/models.py) · 도입 revision `0009`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `id` | `UUID` | N | PK | ORM: uuid4 |
| `tryon_id` | `UUID` | N | FK → tryons.id | — |
| `slot` | `VARCHAR` | Y | — | 바꾸는 칸. 처음 여는 이미지면 null |
| `slots` | `JSONB` | N | — | 그릴 모습 전체 |
| `status` | `VARCHAR` | N | — | ORM: JobStatus.QUEUED |
| `attempts` | `INTEGER` | N | — | ORM: 0 |
| `lease_until` | `TIMESTAMPTZ` | Y | — | — |
| `image` | `BYTEA` | Y | — | — |
| `media_type` | `VARCHAR` | Y | — | — |
| `sample` | `BOOLEAN` | Y | — | 진짜 편집이 아니라 예시 그림이다 |
| `choice` | `VARCHAR` | Y | — | — |
| `created_at` | `TIMESTAMPTZ` | N | — | DB: sa.func.now() |
| `photo_id` | `UUID` | Y | FK → photos.id | — |
| `face` | `VARCHAR` | Y | — | 가상 얼굴 |
| `sealed` | `BOOLEAN` | N | — | DB: sa.false() · ORM: False |
| `elapsed_ms` | `INTEGER` | Y | — | — |

- PK: `id`
- FK: (tryon_id) → `tryons(id)` · ON DELETE CASCADE
- FK: (photo_id) → `photos(id)` · ON DELETE CASCADE
- INDEX `ix_tryon_jobs_status`: `status`
- INDEX `ix_tryon_jobs_photo_id`: `photo_id`

## 9. 화장품 성분

```mermaid
erDiagram
    ingredient_lists {
        UUID product_id PK, FK
        VARCHAR raw
        BOOLEAN complete
        VARCHAR source
        VARCHAR source_url "nullable"
        DATE fetched_on "nullable"
    }
    product_ingredients {
        UUID product_id PK, FK
        INTEGER position PK
        VARCHAR raw_name
        VARCHAR ingredient "nullable"
        BOOLEAN may_contain
    }
    products {
        UUID id PK
        UUID seller_id FK "nullable"
    }
    ingredient_lists ||--o{ product_ingredients : "product_id"
    products ||--o| ingredient_lists : "product_id"
```

### `ingredient_lists`

상품 하나의 전성분. 원문과 출처를 그대로 남긴다.

원본: [IngredientList](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/cosmetics/models.py) · 도입 revision `0017`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `product_id` | `UUID` | N | PK / FK → products.id | — |
| `raw` | `VARCHAR` | N | — | 포장이나 공급처에 적힌 그대로 |
| `complete` | `BOOLEAN` | N | — | — |
| `source` | `VARCHAR` | N | — | sources.py의 이름 |
| `source_url` | `VARCHAR` | Y | — | — |
| `fetched_on` | `DATE` | Y | — | — |

- PK: `product_id`
- FK: (product_id) → `products(id)` · ON DELETE CASCADE

### `product_ingredients`

전성분의 성분 하나. 적힌 순서대로 둔다.

원본: [ProductIngredient](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/cosmetics/models.py) · 도입 revision `0017`

| 컬럼 | DB 타입 | NULL 허용 | 키 | 기본값 / 설명 |
|---|---|:---:|---|---|
| `product_id` | `UUID` | N | PK / FK → ingredient_lists.product_id | — |
| `position` | `INTEGER` | N | PK | — |
| `raw_name` | `VARCHAR` | N | — | — |
| `ingredient` | `VARCHAR` | Y | — | — |
| `may_contain` | `BOOLEAN` | N | — | DB: false |

- PK: `product_id`, `position`
- FK: (product_id) → `ingredient_lists(product_id)` · ON DELETE CASCADE
- INDEX `ix_product_ingredients_ingredient`: `ingredient`

## 10. FK로 강제하지 않는 논리 관계

| 데이터 | 참조 규칙 / 이유 |
|---|---|
| actions.product_id | products.id의 당시 식별자. 상품 삭제 후 행동을 유지하기 위해 FK 미설정 |
| order_lines.product_id, size | 상품 및 사이즈 스냅샷. 상품 삭제·가격 변경 후에도 주문 내역을 유지하기 위해 FK 미설정 |
| tryons.image_job_id, candidate_job_id | tryon_jobs.id를 논리적으로 가리킨다. 순환 FK를 만들지 않으며 현재/후보 작업으로 구분 |
| tryons.slots, tryon_jobs.slots | JSONB의 값은 상품 UUID, 내 옷의 식별자, 헤어 스타일 문자열. 칸별 검증은 애플리케이션에서 수행 |
| duplicate_reviews.one, other | source별 원본 source_id. 서로 다른 공급처 테이블을 가리킬 수 있어 단일 FK가 없다 |
| home_orders.score_order, llm_order | 당시 상품 UUID 순서를 JSONB에 저장. 상품 삭제 뒤에도 비교 실험 기록 유지 |
| found_keywords.name / trends.keyword | 키워드 문자열로 배치가 연결한다. 외래 키 없음 |
| login_attempts.email | 없는 이메일도 실패 횟수를 집계하므로 users FK 없음 |
| forgotten_evidence.source | product:, swap:, owned: 등 접두사가 있는 논리적 근거 식별자 |

## 11. 제약과 변경 관리

- `actions`는 UPDATE를 거부하는 PostgreSQL 트리거(`actions_no_update`)가 있다. 삭제는 허용하므로 회원 삭제와 양립한다.
- 결제는 pending 사용자별 부분 유니크 인덱스, 결제 키 유일성, 상태 전이 조건을 함께 사용한다. 주문(결제 ID+판매자 ID) 유일성은 NULLS NOT DISTINCT이다.
- 공용 코디 이름의 유일성은 user_id IS NULL에만 적용한다.
- 이미지 데이터는 현재 PostgreSQL BYTEA(개인 사진/내 옷은 암호화, 관련 결과도 sealed로 표시). 목표 아키텍처의 S3 및 SQS를 실제 테이블로 표현하지 않았다.
- OpenSearch는 PostgreSQL에서 재생성 가능한 검색 색인으로 관계형 ERD에 포함하지 않는다.
- 변경 시 SQLAlchemy 모델, Alembic, Pydantic 계약, 필요하면 API 타입을 같은 PR로 갱신한다. 복합 PK·외래키와 삭제 정책을 특히 리뷰한다.

### 검증 절차

```bash
cd server
uv run alembic heads
uv run alembic upgrade head
uv run pytest
# schema drift 확인 (개발 DB에서만)
uv run alembic check
```

검증 명령은 팀의 환경에서 수행할 것. 실제 운영 DB를 대상으로 마이그레이션을 시험하지 않는다.

### 원본

- [server/migrations/env.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/migrations/env.py)
- [전체 migration 디렉터리](https://github.com/Pancheble/TrendFit/tree/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/migrations/versions)
- [server/app/db.py](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/server/app/db.py) · [AGENTS.md](https://github.com/Pancheble/TrendFit/blob/386d3f5010a1a90538e4982da576c7e7199a8f5f/AGENTS.md)
