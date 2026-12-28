"""배포용 구성이 처음부터 끝까지 되는지 본다: smoke.py <주소> <ORIGIN_KEY> [again]

계정을 만들고 찜한다. again이면 새로 만들지 않고, 앞에서 만든 계정과 찜이 남았는지 본다.
smoke.sh가 부른다. 실제 배포에는 돌리지 않는다.
"""

import json
import sys
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE, KEY = sys.argv[1:3]
AGAIN = sys.argv[3:] == ["again"]
LOGIN = {"email": "smoke@trendfit.example", "password": "smoke-test-password"}
cookie = ""


def call(method, path, body=None, key=KEY, expect=200):
    global cookie
    headers = {
        "X-Origin-Key": key,
        "Cookie": cookie,
        "Content-Type": "application/json",
    }
    data = None if body is None else json.dumps(body).encode()
    try:
        response = urlopen(Request(BASE + path, data, headers, method=method))
    except HTTPError as error:
        response = error
    with response:
        assert response.status == expect, (method, path, response.status)
        if new := response.headers["Set-Cookie"]:
            assert "Secure" in new and "HttpOnly" in new, "쿠키에 Secure가 없다"
            cookie = new.split(";")[0]
        return response.read()


def api(method, path, body=None, **options):
    text = call(method, "/api" + path, body, **options)
    return json.loads(text) if text else None


def until(what, ready):
    for _ in range(90):
        if found := ready():
            return found
        time.sleep(1)
    raise SystemExit(f"기다려도 안 됨: {what}")


def search():
    try:
        return api("GET", "/search?text=" + quote("재킷"))["items"]
    except AssertionError:  # 검색 엔진이 뜨는 중이면 503이다
        return None


call("GET", "/", key="wrong", expect=403)
call("GET", "/api/products", key="", expect=403)
for page in ("/", "/products", "/products/아무거나"):
    assert b'id="root"' in call("GET", quote(page)), page
call("GET", "/assets/none.js", expect=404)

items = api("GET", "/products")["items"]
product = api("GET", "/products/" + items[0]["id"])
assert product["name"] == items[0]["name"]
assert call("GET", quote(product["image_url"]))
until("검색", search)

api("GET", "/me", expect=401)
api("POST", *(("/login", LOGIN) if AGAIN else ("/signup", LOGIN)), expect=200 if AGAIN else 201)
assert api("GET", "/me")["email"] == LOGIN["email"]
if not AGAIN:
    api("PUT", "/me/wishlist/" + product["id"], expect=204)
assert product["id"] in json.dumps(api("GET", "/me/wishlist")), "찜이 없다"

if not AGAIN:
    for consent in api("GET", "/me/tryon-setup")["consents"]:
        agree = {k: consent[k] for k in ("kind", "version")}
        api("POST", "/me/consents", agree, expect=204)
    body = {"height_cm": 170, "weight_kg": 60, "shoe_mm": 260}
    api("PUT", "/me/body-profile", body)
    outfit = api("GET", "/outfits")["items"][0]["id"]
    tryon = api("POST", "/tryons", {"outfit_id": outfit}, expect=201)["id"]
    image = until("입어 보기", lambda: api("GET", f"/tryons/{tryon}")["image"])
    assert call("GET", image["url"])
print("smoke 통과" + (" (자료가 남아 있음)" if AGAIN else ""))
