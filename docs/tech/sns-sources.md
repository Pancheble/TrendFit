# SNS 수집 경로

> 2026-12-28에 결정이 바뀌었다. 새 키워드는 Threads 승인을 기다리지 않고 패션·뷰티 매체의 RSS에서 찾는다([트렌드 알고리즘](trend.md), #63). 아래는 그 전의 조사 기록이다. SNS 목표와 현재 상태는 [트렌드 알고리즘](trend.md)이 기준이다.

2026-12-24에 플랫폼마다 공식 문서와 약관 원문을 열어 확인하고, 가입 없이 쓸 수 있는 경로 하나로 하루치를 실제로 모아 셌다. 못 본 것은 **미확인**으로 적었다. 어느 경로로 갈지는 같은 날 @gyaroron이 정했다. 가입, 앱 검수, 결제는 하지 않았다. 법률 자문이 아니라 원문을 읽고 정리한 것이다.

## 결론

- **가입 없이 바로 쓸 수 있는 경로는 Bluesky 하나다.** 하루치를 모두 세어 보니 새 유행어를 찾기에는 너무 적다. 전체 새 글 5,094,146건 가운데 패션·뷰티 낱말이 든 한국어 글은 428건이었다.
- **중복과 광고를 뺀 뒤 94.2%(403건)가 남는다.** 그중 200건을 읽어 보니 실제로 옷, 화장, 머리를 다룬 글은 27%였다. 하루 110건쯤이다.
- 이 속도면 SNS 콘텐츠 목표의 아래쪽인 30만 건을 모으는 데 약 700일이 걸린다. **목표는 그대로 두고, 채울 경로를 더 확보해야 한다.**
- Threads와 Instagram은 앱 검수와 비즈니스 인증을 거쳐야 한다. 승인 전에는 남의 글을 볼 수 없어 한국어 글이 얼마나 되는지 재지 못했다.
- 그래서 **후보 키워드는 팀이 정하고, 검색량으로 판정하기로** 했다. Threads 승인을 받으면 그때 새 키워드 찾기를 더한다.

## 플랫폼별 허용된 방법

| 플랫폼 | 허용된 방법 | 제한 | 저장과 AI 이용 | 준비할 것 | 판단 |
| --- | --- | --- | --- | --- | --- |
| Bluesky | [Jetstream](https://bsky.network/docs/jetstream/)(공개 스트림). 전체 공개 글을 실시간으로 받고, 끊긴 곳부터 되돌려 받는다 | 실시간 스트림은 인증이 필요 없다. 해 보니 약 36시간 전까지 되돌려 받았다(문서에는 기간이 적혀 있지 않다) | [개발자 지침](https://bsky.network/docs/developer-guidelines/)은 사용자가 지워 달라고 한 글을 지우는 방법을 요구한다. [이용약관](https://bsky.social/about/support/tos)에서 수집이나 AI 이용을 막는 조항은 찾지 못했다. 글의 권리는 쓴 사람에게 있다 | 없음 | **지금 쓸 수 있다** |
| Threads | [키워드 검색 API](https://developers.facebook.com/documentation/threads/keyword-search) | 사용자마다 24시간에 2,200번, 한 번에 최대 100건. 계산으로는 하루 최대 22만 건이고 겹치는 글이 들어 있다. 승인 전에는 자기 글만 검색된다 | [플랫폼 약관](https://developers.facebook.com/terms/)에 따라 목적이 끝났거나 삭제를 요청받으면 지운다. 글의 AI 분석이 되는지는 **미확인** | Meta 앱, 앱 검수. [비즈니스 인증](https://developers.facebook.com/documentation/development/release/business-verification)도 필요할 수 있다 | **승인되면 1순위** |
| Threads 인기 주제 | [인기 상승 주제 API](https://developers.facebook.com/documentation/threads/trending-topics) | 브라질, 일본, 대만, 미국, 베트남만 된다. **한국이 없다** | 받은 데이터를 옮기거나 고칠 수 없다 | Meta 앱, 기능 승인 | 쓸 수 없다 |
| Instagram | [해시태그 검색 API](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/hashtag-search) | 계정마다 7일에 해시태그 30개. [최근 글](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-hashtag/recent-media)은 24시간 안의 것만, 한 쪽에 50건. 광고 글은 빠진다 | [허용된 용도](https://developers.facebook.com/documentation/development/features-reference/instagram-public-content-access)는 캠페인 콘텐츠, 브랜드 반응 파악 등이고, 식별할 수 없게 모은 분석도 된다. 새 유행어 찾기가 되는지는 검수에서 확인해야 한다 | 비즈니스 계정, 앱 검수, 비즈니스 인증 | 정해 둔 해시태그 30개를 지켜보는 보조로만 |
| YouTube | [Data API](https://developers.google.com/youtube/v3/docs/search/list) 검색 | 기본 [할당량](https://developers.google.com/youtube/v3/determine_quota_cost)은 검색 하루 100번. 늘리려면 심사를 받는다 | [개발자 정책](https://developers.google.com/youtube/terms/developer-policies): 최대 30일 보관, 서로 다른 채널의 데이터를 모아 합산하거나 새 지표를 만드는 것 금지 | Google Cloud 키 | 쓰지 않는다. 트렌드 점수 자체가 새 지표다 |
| X | [X API](https://docs.x.com/x-api/getting-started/pricing) | 글 하나 읽는 데 0.005달러, 한 달 300만 건까지. 10만 건이면 500달러, 100만 건이면 5,000달러 | [개발자 정책](https://docs.x.com/developer-terms/policy): 지워진 글은 우리 쪽에서도 지운다. [계약](https://docs.x.com/developer-terms/agreement)은 기반 모델 학습을 금지한다 | 개발자 가입, 결제 | 예산을 따로 정할 때만 |
| TikTok | [Research API](https://developers.tiktok.com/products/research-api/) | 미국·유럽·캐나다·브라질 등의 대학이나 비영리 연구 기관만 신청할 수 있다. **한국은 대상이 아니다** | [약관](https://www.tiktok.com/legal/page/global/terms-of-service-research-api/en)이 상업 이용을 금지한다 | 신청할 수 없음 | 쓸 수 없다 |
| Pinterest | [API](https://policy.pinterest.com/en/developer-guidelines) | 허락 없는 자동 수집 금지 | API로 받은 정보를 저장할 수 없고 AI 학습에도 쓸 수 없다 | 앱 등록 | 쓸 수 없다. 쌓아 두고 비교할 수 없다 |
| Reddit | [Data API](https://redditinc.com/policies/data-api-terms) | 호출 한도 문서가 열리지 않아(403) **미확인** | 앱 화면에 보여 주는 용도의 복사만 허용. 승인받은 용도를 넘는 보관 금지, 상업 이용은 별도 계약 | 앱 등록, 승인 | 쓰지 않는다 |
| Mastodon | [해시태그 타임라인 API](https://docs.joinmastodon.org/methods/timelines/) | [5분에 300번](https://docs.joinmastodon.org/api/rate-limits/) | 서버마다 다르다. 가장 큰 서버인 mastodon.social은 [robots.txt](https://mastodon.social/robots.txt)에서 AI 학습 이용과 AI 봇을 막는다 | 없음 | 쓰지 않는다. '패션' 태그의 가장 최근 글이 한 달 전, '데일리룩'은 두 달 전 것이었다 |
| Daum 블로그·카페 | [카카오 검색 API](https://developers.kakao.com/docs/ko/daum-search/dev-guide) | 블로그와 카페가 [각각 하루 30,000번](https://developers.kakao.com/docs/ko/getting-started/quota) | [약관](https://developers.kakao.com/terms/ko/site-terms) 11조: 얻은 정보를 사전 승낙 없이 복제하거나 바꿀 수 없다 | 앱 등록, 저장 허락 | 카카오의 허락을 받기 전에는 쓰지 않는다 |
| 네이버 블로그·카페 | 검색 API | - | 저장과 AI 입력이 막혀 있다([데이터 파이프라인](data-pipeline.md)) | - | 쓰지 않는다 |

위에 없는 방법, 곧 로그인한 화면이나 웹 페이지를 긁는 크롤링은 하지 않는다.

## 하루치로 잰 것

Bluesky의 공개 스트림에서 2026-12-23 12:00부터 24시간(한국 시각) 동안 올라온 글을 모두 되돌려 받아 셌다. 패션, 메이크업, 스킨케어, 헤어 낱말로 고르고, 글자가 같거나 거의 같은 글(네 글자 조각의 80% 이상이 겹침)은 중복으로, 광고 표시·제휴 링크·할인 문구가 있는 글은 광고로 봤다.

| 단계 | 건수 | 모은 글 대비 |
| --- | ---: | ---: |
| 전체 새 글(옮겨 온 예전 글 포함) | 5,094,146 | - |
| 한국어 글(옮겨 온 예전 글 뺌) | 46,961 | - |
| **모은 글**(패션·뷰티 낱말이 있음) | **428** | 100% |
| 중복 | 16 | 3.7% |
| 광고 | 9 | 2.1% |
| **남은 글** | **403** | **94.2%** |
| 그중 실제로 옷·화장·머리 이야기(추정) | 110쯤 | 25%쯤 |

- 마지막 줄은 남은 글 가운데 200건을 무작위로 뽑아(아래에 적은, 글이 튄 두 시간은 빼고) Claude가 읽고 나눈 비율(53건, 27%)로 어림했다. 사람이 다시 확인하지 않았다. 같은 200건에서 광고 표시가 없는 홍보 글이 8건(4%) 더 나왔다. 반대로 광고로 걸린 9건 중 셋은 물건 후기 같은 보통 글이었다. 광고 비율은 어림으로만 본다.
- 하루만 쟀다. 크리스마스 직전이라 평소와 다를 수 있다.
- 낱말로 골랐으므로 낱말이 없는 글(사진만 있는 글 등)은 빠졌다.
- 작성자 ID는 저장하지 않았고, 글 원문은 세고 나서 지웠다. 레포에는 건수만 남긴다.

**모으면서 알게 된 것**

- **예전 글을 한꺼번에 옮기는 계정이 있다.** 한 계정이 1분 사이에 6,000건 넘게 올려 그 시간대의 한국어 글이 여섯 배로 튀었다. 글이 튄 두 시간을 다시 세어, 쓴 시각이 하루보다 오래된 한국어 글 17,401건을 위 표에서 뺐다. 다른 시간은 15시대의 12분만 들여다봤고 그런 글이 없었다. 시간당 글 수가 고르게 나와 나머지는 그대로 뒀다. 받은 시각만 보고 세면 가짜 유행이 생긴다.
- **짧은 낱말은 엉뚱한 글을 끌어온다.** '벤치마크'가 '치마'로, 만화 제목이 '원피스'로 걸렸다. 낱말 목록만으로는 부족하고 문맥을 보는 단계가 필요하다.
- 성인 글과 자동으로 올리는 봇 글이 섞여 있어 화면에 원문을 그대로 보여 줄 수 없다.
- 스트림 연결은 1~2분마다 끊겼다. 마지막 순번부터 이어 받으면 빠지는 글이 없다. 하루치를 받는 데 16분 걸렸다.

## 정한 것 [결정]

| 항목 | 결정 |
| --- | --- |
| 후보 키워드 | 팀이 정하고 네이버 데이터랩과 Google Trends로 판정한다 |
| SNS 콘텐츠 목표 | 30만~100만 건을 유지한다. 모은 수와 목표를 나눠 말한다 |
| 새 키워드 찾기 | Threads 키워드 검색 승인을 받으면 시작한다. 그때 하루 수량을 재고 목표를 언제 채울 수 있는지 계산한다 |

### 비교한 안

| 안 | 내용 | 좋은 점 | 걸리는 점 |
| --- | --- | --- | --- |
| **가. 팀이 정한 후보 키워드(고른 안)** | 팀이 후보를 정하고 네이버 데이터랩과 Google Trends로 판정한다 | 지금 시작할 수 있고 검수를 기다리지 않는다. #63에 이미 적힌 대안이다 | 팀이 모르는 유행은 찾지 못한다 |
| 나. 가 + Threads 승인 | 가로 시작하고, 승인되면 새 키워드 찾기를 더한다 | 하루 2,200번 검색으로 한국어 글을 찾을 수 있다 | 비즈니스 인증을 할 사업자가 있어야 할 수 있다. 3단계가 끝나기 전에 승인된다는 근거가 없다 |
| 다. Bluesky로 모으기 | 하루 한 번 모아 후보를 뽑는다 | 준비할 것이 없고 수집부터 정리까지 실제로 돌려 볼 수 있다 | 쓸 만한 글이 하루 110건쯤이라 유행을 가를 수 없다 |
| 라. X에 돈 쓰기 | 정한 낱말로 글을 사서 본다 | 승인을 기다리지 않는다 | 10만 건에 500달러다. 예산을 따로 정해야 한다 |

가로 시작한다. 가만으로는 SNS 콘텐츠가 모이지 않고 다로는 약 700일이 걸려, 목표를 채우려면 나나 라가 필요하다. 라는 30만 건에 1,500달러다. 어느 쪽으로 할지는 [미정]이다.

## 기다리는 이슈에 주는 답

| 이슈 | 답 |
| --- | --- |
| #53 트렌드 판정 | 후보 키워드는 원래 계획대로 팀이 정한다. 이 조사를 기다릴 필요가 없다(데이터랩 키는 #34) |
| #63 SNS 수집과 새 키워드 찾기 | 팀이 정한 후보 목록을 넣는 길을 만든다. SNS 수집은 Threads 승인을 받은 뒤에 붙이고, 그때 쓴 시각이 오래된 글을 빼는 검사를 넣는다 |

## 사람이 할 일

| 할 일 | 언제 필요한가 |
| --- | --- |
| 후보 키워드 목록 정하기 | #53 전 |
| Meta 앱 만들기, 비즈니스 인증, Threads 키워드 검색 검수 신청 | SNS 콘텐츠 목표를 채우는 데 필요하다. 승인에 걸리는 시간을 몰라 빨리 시작할수록 좋다 |
| [Google Trends API](https://developers.google.com/search/apis/trends) 알파 시험 신청. 신청해서 뽑힌 사람만 쓸 수 있다 | 판정을 자동으로 돌리고 싶을 때 |
