"""Bedrock의 글 모델을 한 번 부른다. 무엇을 물을지와 답의 확인은 부르는 쪽이 한다.

자격 증명은 코드나 파일에 두지 않는다. 배포에서는 서버의 역할을, 로컬에서는 셸의 AWS
환경 변수나 프로필을 boto3가 찾아 쓴다.
"""

from functools import cache
from typing import Any, NamedTuple

import boto3
from botocore.config import Config
from botocore.exceptions import (
    ClientError,
    CredentialRetrievalError,
    NoCredentialsError,
    PartialCredentialsError,
    ProfileNotFound,
    SSOError,
    TokenRetrievalError,
)

REGION = "ap-northeast-2"
NO_KEY = (
    CredentialRetrievalError,
    NoCredentialsError,
    PartialCredentialsError,
    ProfileNotFound,
    SSOError,
    TokenRetrievalError,
)
REFUSED = {
    "AccessDeniedException",
    "ExpiredTokenException",
    "InvalidSignatureException",
    "UnrecognizedClientException",
}


class Unavailable(Exception):
    """자격 증명이나 권한이 없어 부를 수 없다. 기다려도 낫지 않는다."""


class Answer(NamedTuple):
    text: str
    input_tokens: int
    output_tokens: int


def ask(
    model: str, instructions: str, data: str, *, max_tokens: int, timeout: float
) -> Answer:
    """늦거나 붐비면 예외를 낸다. 붐벼서 거절당한 것은 한 번만 더 보낸다."""
    try:
        reply = _client(timeout).converse(
            modelId=model,
            system=[{"text": instructions}],
            messages=[{"role": "user", "content": [{"text": data}]}],
            # 정하지 않으면 모델의 최댓값만큼 한도를 미리 차지한다
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
        )
    except NO_KEY as failure:
        raise Unavailable(type(failure).__name__) from None
    except ClientError as failure:
        # 오류의 글에는 계정 번호가 든 주소가 있어 이름만 넘긴다
        code = failure.response["Error"]["Code"]
        if code in REFUSED:
            raise Unavailable(code) from None
        raise
    content = reply["output"]["message"]["content"]
    usage = reply["usage"]
    return Answer(
        "".join(block.get("text", "") for block in content),
        usage["inputTokens"],
        usage["outputTokens"],
    )


@cache
def _client(timeout: float) -> Any:
    # 여러 스레드가 함께 쓰는 기본 세션은 만들 때 안전하지 않다
    return boto3.Session().client(
        "bedrock-runtime",
        region_name=REGION,
        config=Config(
            connect_timeout=min(timeout, 2),
            read_timeout=timeout,
            retries={"mode": "standard", "total_max_attempts": 2},
            max_pool_connections=20,
        ),
    )
