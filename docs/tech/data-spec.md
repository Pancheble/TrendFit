# 데이터 명세

수집한 데이터를 주고받고 저장하는 형식이다.

## 1. 무신사·에이블리 상품

### 주고받는 파일

`python -m app.catalog.marketplace --export <파일>`로 내보내고 `--import <파일>`로 넣는다. JSON 배열이며 아래 7개 말고 다른 항목이 있으면 거절한다.

| 항목 | 형식 | 규칙 |
| --- | --- | --- |
| `source_url` | 문자열 | `https://www.musinsa.com/products/{번호}` 또는 `https://m.a-bly.com/goods/{번호}/install` |
| `category` | 문자열 | `outer` `top` `bottom` `dress` `shoes` `bag` `hat` `lip` `skincare` `haircare`. 수집할 때 사람이 정한다 |
| `fetched_on` | 날짜 | `YYYY-MM-DD` |
| `name` | 문자열 | 비어 있으면 거절 |
| `image_url` | 문자열 | 대표 이미지의 HTTPS 주소 |
| `price` | 정수(원) | 0보다 커야 한다. 파는 값(할인가) |
| `detail_image_urls` | 문자열 배열 | 1개 이상의 HTTPS 주소. 대표 이미지와 중복은 뺀다 |

### DB(`products`)

| 열 | 값 |
| --- | --- |
| `id` | `source_url`로 만든 UUIDv5. 다시 넣어도 같은 상품 |
| `kind` | `real` |
| `source` | `musinsa` 또는 `ably` |
| `source_url`, `fetched_on`, `name`, `image_url`, `price`, `detail_image_urls` | 파일의 값 |
| `attributes` | `category`만 채운다 |
| `brand`, `list_price` | 비운다 |

사이즈, 재고, 실측은 수집하지 않아 결제할 수 없고 원본 페이지로 연결한다. 다시 넣으면 분류는 처음 값이 남고 나머지는 새 값으로 바뀐다.

## 2. SNS 글 (`collected_posts`)

| 열 | 형식 | 규칙 |
| --- | --- | --- |
| `digest` | 문자열(기본 키) | 본문 첫 줄에서 띄어쓰기·부호를 지운 SHA-256. 같으면 버린다 |
| `source` | 문자열 | `Instagram`, `TikTok`, Bluesky와 매체 이름 |
| `body` | 문자열 | 태그와 링크를 지운 본문, 5,000자까지 |
| `hashtags` | 문자열 배열 | `#` 없이, 중복 없음 |
| `posted_at` | 시각(UTC) | 게시 시각 |

## 3. 정할 것

- 상품에 색·핏·소재가 없어 검색 필터, 취향, 코디 점수에 거의 쓰이지 않는다. 태깅에 넣을지 정한다.
- 브랜드와 정가를 저장할지 정한다.
- SNS 글의 중복 기준이 첫 줄이라, "오늘의 코디"처럼 짧은 첫 줄의 다른 글이 버려질 수 있다.
