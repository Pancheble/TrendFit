"""네이버 데이터랩 검색어 트렌드. 바깥을 부르는 곳은 `send` 하나이고, 시험은 그것만 바꾼다.

규격: https://api.ncloud-docs.com/docs/naver-api-hub-search-trend
키는 환경 변수 DATALAB_CLIENT_ID, DATALAB_CLIENT_SECRET으로만 받는다.

**받은 값을 저장하지 않는다.** 저장해도 되는 기간이 약관에 없어, 필요할 때마다 다시
묻고 쓰고 나면 버린다(docs/architecture/reference/DATA_SOURCES.md의 "데이터랩 결과 저장").
"""

import json
import os
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from http.client import HTTPException
from typing import Any, NamedTuple
from urllib.error import HTTPError
from urllib.request import Request, urlopen

URL = "https://naverapihub.apigw.ntruss.com/search-trend/v1/search"
TIMEOUT = 10  # 초
FIRST_DAY = date(2016, 1, 1)  # 이보다 앞은 돌려주지 않는다
DAY, WEEK = timedelta(days=1), timedelta(days=7)
KST = timezone(timedelta(hours=9))


class Unavailable(Exception):
    """검색량을 받지 못했다. 마지막 판정을 그대로 둔다."""


class NoKey(Unavailable):
    """키가 없거나 틀렸다. 다른 키워드를 물어도 같으니 그만둔다."""


class OverLimit(Unavailable):
    """오늘 보낼 수 있는 수를 다 썼다."""


class Series(NamedTuple):
    """끝난 주만 담은 주간 검색량. 받은 기간의 최댓값을 100으로 둔 상댓값이다."""

    weeks: list[date]  # 주의 첫날. 7일 간격이고 빠진 주가 없다
    values: list[float]


def today() -> date:
    return datetime.now(UTC).astimezone(KST).date()


def send(body: dict[str, Any]) -> tuple[int, Any]:
    key_id = os.environ.get("DATALAB_CLIENT_ID")
    secret = os.environ.get("DATALAB_CLIENT_SECRET")
    if not key_id or not secret:
        raise NoKey("DATALAB_CLIENT_ID와 DATALAB_CLIENT_SECRET이 없다")
    request = Request(
        URL,
        json.dumps(body).encode(),
        {
            "X-NCP-APIGW-API-KEY-ID": key_id,
            "X-NCP-APIGW-API-KEY": secret,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        with error:
            return error.code, None


def weekly(
    words: Sequence[str],
    end: date,
    start: date = FIRST_DAY,
    count: Callable[[], None] = lambda: None,
) -> Series:
    """end까지의 주간 검색량. 키워드 하나씩 물어야 작은 값이 큰 키워드에 눌리지 않는다.

    count는 보내기 직전마다 부른다. 다시 물을 때도 부르고, OverLimit을 내면 보내지 않는다.
    """
    body = {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "timeUnit": "week",
        "keywordGroups": [{"groupName": words[0], "keywords": list(words)}],
    }
    try:
        count()
        status, answer = send(body)
        if status == 429:  # 초당 한도. 1초 뒤에 다시 부를 수 있다
            time.sleep(1)
            count()
            status, answer = send(body)
        if status in (401, 403):
            raise NoKey(f"키를 받아 주지 않음({status})")
        if status != 200:
            raise Unavailable(f"응답 {status}")
        points = {
            date.fromisoformat(point["period"]): float(point["ratio"])
            for point in answer["results"][0]["data"]
        }
    except (OSError, HTTPException) as error:
        raise Unavailable(type(error).__name__) from None
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise Unavailable(f"알 수 없는 응답({type(error).__name__})") from None
    return whole_weeks(points, end)


def whole_weeks(points: dict[date, float], end: date) -> Series:
    """끝나지 않은 주를 버리고, 응답에서 빠진 주는 검색이 거의 없던 것으로 보고 0을 넣는다.

    주의 첫날이 무슨 요일인지와 0인 주를 빼는지는 규격에 없어, 어느 쪽이어도 되게 한다.
    """
    done = [day for day in points if day + WEEK - DAY <= end]
    # 마지막 주가 아직 안 들어왔으면 지난주 값으로 판정하지 않는다
    if not done or max(done) + 2 * WEEK - DAY <= end:
        raise Unavailable("마지막 주의 값이 아직 없다")
    last, first = max(done), min(done)
    weeks = [last - WEEK * i for i in range((last - first).days // 7, -1, -1)]
    return Series(weeks, [points.get(week, 0.0) for week in weeks])
