# 기술 아키텍처

```mermaid
flowchart TB
    U[사용자] --> FE[Next.js]
    FE --> API[FastAPI]
    API --> AG[LangGraph 에이전트]
    API --> DB[(PostgreSQL + pgvector)]
    API --> SQS[[SQS]]
    SQS --> W[이미지 편집 워커]
    W --> BR[Bedrock·이미지 모델]
    W --> S3[(S3)]
    AG --> BR
    EB[EventBridge 스케줄] --> BW[배치 워커<br/>수집·태깅·트렌드]
    BW --> DB
    BW --> BR
    API --> PG[결제대행사 테스트 모드]
```

사용자 요청을 처리하는 실시간 경로와, 상품·트렌드를 미리 계산하는 배치 경로를 나눈다. 속성과 임베딩은 배치에서 미리 만들고, 요청 때는 후보를 다시 정렬하기만 한다.

| 영역 | 기술 | 선정 이유 |
| --- | --- | --- |
| Frontend | Next.js, React, TypeScript | 상품 목록 SSR, 팀 숙련도 |
| Backend | FastAPI, Python | AI·데이터 코드와 같은 언어 |
| DB·벡터 검색 | PostgreSQL + pgvector | 속성 필터와 벡터 검색을 한 쿼리로 결합 |
| LLM·에이전트 | Bedrock(Nova 2 Lite / Claude), LangGraph | 크레딧 활용, 도구 호출 흐름 제어 |
| 임베딩 | Nova Multimodal Embeddings | 이미지·텍스트 같은 공간 |
| 이미지 생성·편집 | Stable Image Core·Ultra, Inpaint, VTON 검토 | 영역 단위 편집 |
| 비전 | MediaPipe, SAM 계열·Human Parsing, 의류 탐지 | 랜드마크, 영역 분할 |
| 데이터 | NAVER 데이터랩 API, 상품 API·피드, AI Hub | 검색량 시계열, 카탈로그, 학습 데이터 |
| 비동기·배치 | SQS, EventBridge, 워커 | 오래 걸리는 생성·대량 배치 분리 |
| 저장소 | S3(비공개, 암호화, Presigned URL) | 사용자 사진 보호 |
| 배포·운영 | Docker, EC2, GitHub Actions, CloudWatch, Budgets | 초기 배포, 자동화, 비용 경보 |

**비용**: AWS 크레딧 $1,000 안에서 운영한다. 1차 산정은 총 $505.50(웹 검색 $40, 이미지 생성·편집 약 $215.50, LLM·임베딩 $100, 인프라 $150, 테스트 사용자 100명 가정). 카탈로그 VLM 태깅·임베딩 비용은 공급처와 건수가 정해지면 재산정한다.

**개인정보**: 얼굴 사진과 신체 정보는 동의 후 수집하고, 비공개 S3·암호화·삭제 기능을 둔다. 입력하지 않은 정보는 추천 계산에서 제외한다.
