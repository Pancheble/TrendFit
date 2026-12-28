# 상품 공급처와 데이터 이용 조건

2026-12-24에 공식 약관, 라이선스 원문, 공식 문서를 직접 열어 확인했다. 표의 "확인"은 원문을 읽었다는 뜻이고, 못 본 것은 **미확인**으로 적었다. 공급처와 목표 수는 같은 날 @Pancheble이 정했다. 가입, 신청, 데이터 내려받기는 하지 않았다. 법률 자문이 아니라 원문을 읽고 정리한 것이다. 교육용 프로젝트지만 누구나 들어오는 쇼핑몰을 공개하므로, 비상업·연구 전용 데이터는 서비스에 쓰지 않는 쪽으로 판단했다.

## 결론

- **조건이 맞는 한국 패션 상품 3만 개의 공급처는 찾지 못했다.** 약관을 확인한 쇼핑몰 API(Shopify, eBay, Amazon)는 상품을 쌓아 두고 태깅하는 우리 방식과 맞지 않는다.
- 바로 쓸 수 있는 공개 라이선스 데이터는 두 개다. **Amazon Berkeley Objects(ABO)**에는 신발·가방·모자가, **Open Beauty Facts(OBF)**에는 성분이 적힌 화장품이 있다.
- **아우터와 하의는 두 데이터에 사실상 없다.** 첫 검증 범위(아우터, 하의, 헤어, 립)의 옷은 가상 입점사 상품으로 채워야 한다.
- **두 데이터 모두 쓸 수 있는 가격이 없다.** "가격이 없는 상품은 빠진다"는 기준을 그대로 두면 하나도 등록되지 않아, 실제 상품은 가격 없이도 등록하기로 했다.

## 정한 것 [결정]

| 항목 | 결정 |
| --- | --- |
| 공급처 | 신발·가방·모자는 ABO, 화장품은 OBF |
| 아우터·하의 | 가상 입점사 상품. **실제 상품** 수에는 넣지 않는다 |
| 실제 상품 목표 | 30,000개 → **10,000개**(신발·가방·모자 5,000, 화장품 5,000) |
| 가격 없는 상품 | "가격 정보 없음"으로 보여 주고 검색·추천·찜만 된다. 결제는 가상 입점사 상품만. 가격을 지어내지 않는다. 가격 조건을 건 검색에서는 뺀다 |
| 규모 시험 | 합성 상품 10만 → 100만 개로 그대로 한다. 목표를 줄여도 규모 과제는 남는다 |

2026-12-27에 받아서 정리하니 신발·가방·모자 8,165개, 화장품 9,242개가 남았다([센 수와 중복 기준](../validation/catalog-import.md)). 아래는 받기 전에 적은 것이다.

10,000개는 확보한 수가 아니라 목표다. 원본은 신발·가방·모자 18,795건, 성분이 적힌 화장품 26,959개이고, 정리한 뒤 얼마가 남는지는 내려받아 세어 봐야 안다. ABO는 같은 신발이 크기와 나라마다 따로 들어 있어 중복 제거 뒤 많이 줄 수 있다. 세어 본 수가 목표보다 적으면 **목표를 채우려고 다른 분류를 섞지 않고 센 수로 낮춘다.**

### 비교한 안

| 안 | 내용 | 좋은 점 | 걸리는 점 |
| --- | --- | --- | --- |
| **가. 1만 개로 줄이기(고른 안)** | 위 결정 | 지금 확인된 조건만으로 시작할 수 있다 | 옷은 가상 입점사 상품뿐이다. 해외 상품이라 한국 취향과 다르다 |
| 나. 3만 개 유지 | 가 + 제휴 피드(Awin 등) 승인 | 옷과 가격까지 생길 수 있다 | 가입과 광고주 승인이 필요하고 약관이 미확인이다. 3단계 안에 된다는 근거가 없다 |
| 다. 실제 상품 빼기 | 가상 입점사 상품과 합성 상품만 | 가장 단순하고 권리 문제가 없다 | "실제 상품으로 시험했다"고 말할 수 없다 |

가로 정했다. 나의 가입과 문의는 @Pancheble이 원할 때 진행하고, 승인되면 그때 목표를 다시 정한다.

## 상품 공급처

### 공개 라이선스 데이터

| 후보 | 이용 조건 | 수량 | 사진 | 신청 방법 | 판단 |
| --- | --- | --- | --- | --- | --- |
| [Amazon Berkeley Objects](https://amazon-berkeley-objects.s3.amazonaws.com/index.html) | [CC BY 4.0](https://amazon-berkeley-objects.s3.amazonaws.com/README.md). 상업 이용과 변형 가능, 출처·라이선스·변경 표시 필요 | 147,702건(신발류 16,856, 가방·지갑 1,284, 모자 655, 주얼리 5,779) | 있음(398,212장) | 없음. 바로 내려받기(목록 87MB, 작은 사진 3.3GB) | **쓴다.** [가격 항목이 없다](https://amazon-berkeley-objects.s3.amazonaws.com/listings/README.md). 절반 가까이가 휴대폰 케이스다 |
| [Open Beauty Facts](https://world.openbeautyfacts.org/data) | 데이터베이스는 ODbL, 내용은 DbCL, 사진은 CC BY-SA. 출처 표시, 고친 데이터베이스를 공개적으로 쓰면 같은 라이선스로 공개 | 84,729개. 성분 입력 완료 26,959개, 그중 사진 있음 23,867개. 한국 판매 표시 96개 | 있음. 포장 디자인의 권리는 따로일 수 있음 | 없음. 전체는 API가 아니라 덤프로 받으라고 안내 | **쓴다.** 사용자가 입력한 데이터라 오류가 있고 분류가 비어 있는 것이 많다 |
| [Fashion Product Images](https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-dataset)(Kaggle) | 페이지 표시는 MIT. 올린 사람이 사진의 권리를 가졌는지는 **미확인**(설명에 긁어 모을 데이터라는 말만 있고 출처와 허락이 없다) | 약 44,000개 | 있음 | Kaggle 가입 | 쓰지 않는다 |
| [H&M](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/rules)(Kaggle 대회) | 비상업·학술 연구·교육만. 규칙에 동의하지 않은 사람에게 제공 금지 | 약 106,000개([재배포판 설명](https://huggingface.co/datasets/Qdrant/hm_ecommerce_products)) | 있음 | Kaggle 가입, 규칙 동의 | 서비스에 쓰지 않는다. 재배포판의 CC BY 4.0 표시는 원본 규칙과 맞지 않아 믿지 않는다 |
| [Amazon Reviews 2023](https://amazon-reviews-2023.github.io/) | 라이선스 표시를 찾지 못함: **미확인** | 패션 82.6만, 뷰티 11.3만([표](https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023)) | 링크 있음 | 없음 | 쓰지 않는다. 수량과 가격은 맞지만 이용 권한을 확인할 수 없다 |

ABO의 분류별 수는 원본을 받지 않고 [메타데이터 미러](https://huggingface.co/datasets/hyper3labs/amazon-berkeley-objects)의 집계로 셌다(전체 147,702건은 원본 설명과 같다). 셔츠, 원피스, 바지 분류는 0건이고 옷은 레오타드 39건, 살와르 세트 26건, 조끼 8건 정도다. OBF의 수는 공식 검색 API로 셌다. 성분이 있는 것 중 분류가 붙은 것은 메이크업 599개, 얼굴 940개, 선케어 445개이고 서로 겹칠 수 있다. 그래서 화장품 5,000개를 채우려면 분류가 빈 상품을 이름과 성분으로 다시 나눠야 한다.

### 제휴 피드와 쇼핑몰 API

| 후보 | 이용 조건 | 수량 | 사진 | 신청 방법 | 판단 |
| --- | --- | --- | --- | --- | --- |
| [Awin 상품 피드](https://help.awin.com/developers/docs/product-feed-publisher-guide-intro) | 피드를 내려받아 검색·비교 화면에 쓰는 용도. 저장 기간과 AI 태깅 허용은 **미확인**([약관](https://www.awin.com/gb/publisher-terms) PDF를 열지 못함) | 광고주마다 다름 | 있음. 가격도 있음 | 매체 가입 → 광고주별 승인 | 나 안의 1순위 |
| [쿠팡 파트너스](https://partners.coupang.com/) | [이용가이드(2024-07)](https://partners.coupangcdn.com/partners-guide/partners-guide-20240711135620.pdf): 최종승인 회원만 API 사용, 검색은 1시간에 10번. 저장 조건은 **미확인**(약관이 로그인 뒤에 있음) | 2억 개 이상이라고 안내 | **미확인** | 가입 → 활동 → 최종승인 | 호출 수가 적어 대량 수집에 안 맞는다 |
| [토스쇼핑 쉐어링크](https://sharelink-docs.toss.im/developers/open-api/auth.md) | 상품 조회 API는 토스가 인증한 크리에이터만 쓰고 [인증 신청을 받지 않는다](https://sharelink-docs.toss.im/guide/open-api). [사진 가공 금지](https://sharelink-docs.toss.im/precautions.md) | 베스트·특가 목록 위주 | 있음 | 신청할 수 없음 | 쓸 수 없다 |
| [Shopify Catalog](https://shopify.dev/docs/agents/catalog) | 상품 정보·사진 24시간, 가격 10분까지만 캐시. 동의 없이 상품 데이터베이스를 만들거나 AI 학습에 쓰는 것 금지. [API 약관](https://www.shopify.com/legal/api-terms)도 상품 색인 구축 금지 | 전체 Shopify 판매자 | 있음 | 키 없이 가능 | 쌓아 두는 카탈로그로는 쓸 수 없다 |
| [eBay API](https://developer.ebay.com/develop/api-license-agreement) | 보여 주는 상품 정보는 6시간 안의 것이어야 함. 중간 사본은 필요한 만큼만. AI 학습 금지 | **미확인** | 있음 | 개발자 가입. 운영 승인 조건은 **미확인** | 맞지 않는다 |
| [Amazon 제휴 API](https://affiliate-program.amazon.com/help/operating/policies) | 사진 저장 금지(링크만 24시간), 나머지도 24시간 캐시. AI 모델 개발에 사용 금지 | **미확인** | 링크만 | 제휴 가입과 승인 | 맞지 않는다 |
| [AliExpress 제휴](https://terms.alicdn.com/legal-agreement/terms/suit_bu1_aliexpress/suit_bu1_aliexpress202003132026_84536.html) | 서면 동의 없이 콘텐츠 복사·변형 금지. API 상품 데이터의 저장 조건은 **미확인** | **미확인** | **미확인** | 가입과 승인 | 맞지 않는다 |
| 링크프라이스 | 공개된 [안내](https://github.com/linkprice/AffiliateSetup)에는 실적 API만 있음. 상품 데이터 제공 여부와 조건은 **미확인** | **미확인** | **미확인** | 가입 뒤 문의 | 문의해야 안다 |
| 11번가 OPEN API | 상품 검색의 이용·저장 조건 **미확인** | **미확인** | **미확인** | [API 센터](https://openapi.11st.co.kr/) 가입 | 문의해야 안다 |
| 라쿠텐 웹서비스 | [규약](https://webservice.rakuten.co.jp/guide/rule) 페이지가 열리지 않아(503) **미확인** | **미확인** | **미확인** | **미확인** | 다시 확인해야 안다 |
| 브랜드 직접 허락 | 브랜드가 정한 범위. 저장, AI 태깅, 입어 보기 합성까지 서면으로 받아야 함 | 브랜드마다 다름 | 받을 수 있음 | 브랜드마다 문의 | 옷 사진을 얻는 가장 확실한 길이지만 답을 기다려야 한다 |

네이버 쇼핑 검색 API는 끝났고 무신사·에이블리 크롤링은 하지 않는다([데이터 파이프라인](data-pipeline.md)).

## 모델과 참고 데이터

| 데이터 | 이용 조건 | 수량 | 사진 | 신청 방법 | 우리가 할 것 |
| --- | --- | --- | --- | --- | --- |
| OutfitTransformer [공개 구현](https://github.com/bigohofone/outfit-transformer) | 코드는 MIT. 구글 드라이브에 따로 있는 **가중치의 조건은 적혀 있지 않아 미확인** | - | - | 없음 | 서비스에 넣지 않는다 |
| [fitcheck 가중치](https://huggingface.co/erenalptunay/fitcheck-outfit-transformer) | CC BY-NC 4.0(비상업) | - | - | 없음 | 비상업 시험에서 비교만 |
| [Polyvore Outfits](https://huggingface.co/datasets/mvasil/polyvore-outfits) | **같은 페이지의 설명이 서로 다르다.** 라이선스 칸은 CC BY 4.0에 상업 이용 가능, 접근 조건은 학술·비영리 연구 전용. 제작자는 사진과 정보의 저작권이 없다고 적음 | 코디 68,306개 | 있음 | 로그인 뒤 조건 동의. 기관·연구용 이메일 요구 | 좁은 쪽을 따라 서비스에 쓰지 않는다 |
| [AI Hub K-Fashion](https://aihub.or.kr/aihubdata/data/view.do?dataSetSn=51) | [이용정책](https://aihub.or.kr/intrcn/guid/usagepolicy.do): **AI 모델 학습용으로만** 사용. **국외 반출은 별도 합의.** 승인 없이 다른 법인·개인에게 열람·제공 금지. 출처 표시 | 120만 건 | 있음 | 내국인만, 본인 확인과 목적 작성 | 외부 API(Bedrock 포함)로 보내지 않는다. 태깅 채점이 "학습용"에 드는지는 **미확인**이라 답을 받기 전에는 채점에도 쓰지 않는다 |
| [Fashionpedia](https://fashionpedia.github.io/home/data_license.html) | 속성 정답은 CC BY 4.0. 사진은 Flickr, Unsplash 등 원래 사이트의 조건을 각각 따름 | 옷 분류 27개, 속성 294개 | 있음 | 없음 | 채점용 예비. 사진마다 조건을 확인한 것만 |
| [Clothing dataset](https://github.com/alexeygrigorev/clothing-dataset) | 상업 이용을 포함해 자유롭게 사용 | 사진 5,000장 이상, 분류 20개 | 있음 | 없음 | 옷 종류 채점에 쓴다. 파는 상품이 아니라 실제 상품 수에 넣지 않는다 |
| 네이버 데이터랩 검색어 트렌드 | 아래 설명 | 2016년부터 | - | 네이버 클라우드에서 API HUB 신청 | 원본을 쌓지 않는다 |

**데이터랩 결과 저장**: [API HUB 약관](https://xv-ncloud.pstatic.net/images/provision/NAVER_API_%C3%AC%C2%84%C2%9C%C3%AB%C2%B9%C2%84%C3%AC%C2%8A%C2%A4_%C3%AC%C2%9D%C2%B4%C3%AC%C2%9A%C2%A9%C3%AC%C2%95%C2%BD%C3%AA%C2%B4%C2%80_APIHUB_%C3%AC%C2%B5%C2%9C%C3%AC%C2%A2%C2%85_260624_KR_clean_1782291589723.pdf) 7.3조 ③은 허용 범위를 넘는 저장(캐시 포함)·가공·배포와, API의 제공 취지에 맞지 않는 저장을 금지한다. 저장 금지와 AI 입력 금지를 자세히 적은 [특약](https://www.ncloud.com/support/notice/all/2243)은 검색 API에만 붙어 있고 데이터랩에는 없다. 그래서 **데이터랩 결과를 며칠까지 저장해도 되는지는 미확인**이다. 답을 받기 전에는 이렇게 한다.

- 판정할 때마다 기간 전체를 다시 조회한다([API](https://api.ncloud-docs.com/docs/naver-api-hub-search-trend)가 2016년부터 돌려주므로 쌓아 둘 필요가 없다).
- 남기는 것은 우리가 계산한 유형, 점수, 이유, 판정 날짜뿐이다. 검색량 원본은 판정이 끝나면 지운다.
- 화면의 검색량 그래프와 백테스트 그래프도 원본을 보여 주는 것이라 문의에 함께 넣는다.

## 화장품 원료, 전성분, 논문

| 데이터 | 이용 조건 | 수량 | 신청 방법 | 우리가 할 것 |
| --- | --- | --- | --- | --- |
| [식약처 화장품 원료성분정보](https://www.data.go.kr/data/15111774/openapi.do) | 이용허락범위 제한 없음, 무료 | **미확인** | 공공데이터포털 활용신청(개발 자동승인, 하루 10,000번) | **원료 사전의 기준.** 표준명, 영문명, CAS 번호, 이명이 있다 |
| [식약처 사용제한 원료정보](https://www.data.go.kr/data/15111772/openapi.do) | 이용허락범위 제한 없음, 무료 | **미확인** | 같음 | 금지·제한 확인 |
| [대한화장품협회 성분사전](https://kcia.or.kr/cid/about/intro_03.php) | 사전 승낙 없이 영리 목적으로 쓰거나 제3자에게 이용하게 하는 것 금지(약관 9조, 11조) | **미확인** | 협회 승낙 | 수집하지 않는다 |
| [EU CosIng](https://single-market-economy.ec.europa.eu/sectors/cosmetics/cosmetic-ingredient-database_en) | [집행위원회 고지](https://commission.europa.eu/legal-notice_en)는 따로 표시가 없으면 CC BY 4.0. CosIng에 별도 조건이 있는지는 **미확인** | **미확인** | 없음 | 영문 이름을 맞출 때 보조로 |
| 제품별 전성분: Open Beauty Facts | 위 표와 같음 | 26,959개 | 없음 | 전성분의 출처. 원문 표기를 함께 남긴다 |
| 제품별 전성분: 브랜드 공식 자료 | 브랜드마다 다름, **미확인** | **미확인** | 브랜드 문의 | 허락받은 것만 |
| [PubMed](https://www.ncbi.nlm.nih.gov/home/about/policies/) 초록 | NLM은 초록의 저작권을 주장하지 않지만 출판사나 저자가 가질 수 있음 | 29,395건 | 없음(공식 API) | 제목, 번호, 링크를 쓴다. 초록 원문은 화면에 싣지 않는다 |
| [PMC 공개 논문](https://pmc.ncbi.nlm.nih.gov/tools/openftlist/) | 논문마다 라이선스가 다름. 지정된 서비스로만 자동 수집 가능 | CC0·CC BY 2,465건 | 없음(공식 API) | **논문 근거의 기준.** CC0·CC BY만 전문을 저장한다 |
| [Europe PMC](https://europepmc.org/Copyright) | 논문마다 다름. 웹 페이지 대량 수집 금지, 공식 API만 | PMC와 겹침 | 없음 | PMC로 충분하면 쓰지 않는다 |
| [CIR](https://www.cir-safety.org/terms-use) | 정보 제공, 비상업·개인 용도만. 수정 금지 | - | 없음 | 저장하지 않고 링크만 |
| SCCS 의견서 | 고지 페이지가 열리지 않아(429) **미확인** | - | - | 링크만 |

논문 수는 PubMed와 PMC의 공식 검색 API에서 화장품 또는 피부 관리 주제어(MeSH)로 센 것이다. 검색어를 넓히면 달라진다.

**화장품 1차 목표** [결정]

- 전성분을 확인한 제품 1차 목표 30,000개는 OBF만으로 채울 수 없다(성분 입력이 끝난 것이 모두 26,959개). 파는 화장품과 같은 5,000개로 맞추고, 상품-성분 연결은 제품당 20개 가정에 따라 100,000건으로 낮췄다.
- 논문 전문 1차 목표 3,000건은 CC0·CC BY 2,465건보다 많다. 2,000건으로 낮췄다.

## 지켜야 할 것

- **출처 표시**: ABO 상품에는 "Amazon.com, CC BY 4.0"과 변경 사실을, OBF 상품에는 출처와 ODbL 링크를 상품 화면에 넣는다. 데이터셋 제작자 표기는 출처 안내 페이지에 모은다.
- **OBF는 따로 둔다**: OBF에서 온 표를 다른 상품과 섞지 않고, 우리가 고친 OBF 데이터는 ODbL로 내려받을 수 있게 공개한다. 사진을 고쳐 공개하면 CC BY-SA를 따른다. 지키는 방법: 고친 데이터는 `obf_items` 표에 따로 두고, 화면의 출처 안내(`/sources`)에서 누구나 JSONL로 내려받는다(`GET /api/open-data/open-beauty-facts.jsonl`). 등록한 화장품의 분류, 묶음, 속성, 전성분과 성분 이름을 묶은 결과가 모두 들어 있다.
- **출처 열**: 상품마다 출처, 라이선스, 원본 주소, 받은 날짜를 저장한다. 문제가 생기면 출처별로 한 번에 내릴 수 있어야 한다(`python -m app.catalog.ingest remove <공급처>`).
- **판매 중이 아니다**: ABO 파일은 2023-07-17에 마지막으로 바뀌었다. 지금 파는 상품이라고 말하지 않는다.

## 기다리는 이슈에 주는 답

| 이슈 | 답 |
| --- | --- |
| #53 트렌드 판정 | 데이터랩 원본은 쌓지 않고 매번 다시 조회한다. 판정 결과만 저장한다 |
| #58 대량 수집 | ABO와 OBF로 시작한다. "가격이 없으면 뺀다"는 실제 상품에 적용하지 않고 "가격 정보 없음"으로 등록한다 |
| #59 태깅 평가 | 가상 입점사 상품과 ABO에 직접 붙인 정답으로 채점하고, 옷 종류는 Clothing dataset을 더한다. AI Hub는 답을 받기 전까지 쓰지 않는다 |
| #65 어울림 판단 | 서비스는 색 조화 규칙으로 간다. 조건이 확인된 상업용 가중치를 찾지 못했다 |
| #68 화장품 성분 | 원료 이름은 식약처, 전성분은 OBF, 논문은 PMC의 CC0·CC BY |

## @Pancheble이 할 일

| 할 일 | 언제 필요한가 |
| --- | --- |
| 공공데이터포털에서 식약처 원료성분정보와 사용제한 원료정보 활용신청 | #68 전 |
| 네이버 클라우드에 문의: 데이터랩 결과의 저장 기간, 그래프 표시, 계산한 점수 저장이 되는지 | #53 전 |
| AI Hub에 문의: 학습 없이 태깅 채점에만 써도 되는지, 서울 리전 Bedrock 호출이 국외 반출이나 제3자 제공인지 | AI Hub를 쓰고 싶을 때만 |
| Awin 매체 가입과 약관 확인, 또는 브랜드에 사진 사용 허락 요청 | 나중에 나 안으로 넓힐 때만 |

ABO와 OBF는 가입 없이 받을 수 있어 #58에서 내려받는다.
