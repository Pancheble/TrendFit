from email.message import EmailMessage
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.catalog import saved_page
from app.catalog.marketplace import CATALOG, register
from app.contract import Category, Fit, Material

CDN = "https://image.example.org"
MUSINSA = f"""<html><head>
<meta property="og:title" content="네이비 니트 - 사이즈 &amp; 후기 | 무신사">
<meta property="og:image" content="{CDN}/goods/123/main_500.jpg">
<meta property="product:brand" content="브랜드">
<meta property="product:price:amount" content="39000">
<meta property="product:price:normal_price" content="59000">
<meta property="product:price:currency" content="KRW"></head><body>
<img src="{CDN}/goods/123/main_500.jpg?w=78" alt="작은 대표 사진">
<img src="{CDN}/goods/123/side_500.jpg" alt="옆면">
<img src="{CDN}/goods/999/other_500.jpg" alt="추천 상품">
<div><a>#니트</a><a>#겨울</a><a>#니트</a></div>
<dl><dt>성별</dt><dd>남성</dd><dt>제품 소재</dt><dd>면 60% 폴리에스터 40% / 안감 나일론</dd></dl>
<table><tr><th>핏</th><td>레귤러</td></tr></table>
<table><tr><th>cm</th><th>총장</th><th>가슴단면</th><th>밑단 둘레</th></tr>
<tr><td>M</td><td>68</td><td>55.5</td><td>90</td></tr>
<tr><td>L</td><td>70</td><td>-</td><td>94</td></tr></table>
<img data-src="{CDN}/d/1.jpg" alt="content-img-0">
<img src="{CDN}/d/2.jpg" alt="content-img-1">
<script>var x = "#가짜";</script></body></html>"""


def mhtml(url: str, html: str, *images: str) -> bytes:
    message = MIMEMultipart("related")
    message["Snapshot-Content-Location"] = url
    message.attach(MIMEText(html, "html", "utf-8"))
    for image in images:
        part = MIMEImage(b"image", "jpeg")
        part["Content-Location"] = image
        message.attach(part)
    return message.as_bytes()


def test_저장한_무신사_페이지에서_적힌_값만_읽는다() -> None:
    page = saved_page.read(
        mhtml("https://www.musinsa.com/products/123?utm=1", MUSINSA, f"{CDN}/d/2.jpg")
    )
    assert (page.source, page.number) == ("musinsa", "123")
    assert page.url == "https://www.musinsa.com/products/123"
    assert (page.name, page.brand) == ("네이비 니트", "브랜드")
    assert (page.price, page.list_price) == (39000, 59000)
    assert page.extra_photos == [f"{CDN}/goods/123/side_500.jpg"]
    assert page.detail_photos == [f"{CDN}/d/1.jpg", f"{CDN}/d/2.jpg"]
    assert page.hashtags == ["#니트", "#겨울"]
    assert page.gender() == "male" and page.fit() == Fit.REGULAR
    assert page.materials() == (Material.COTTON, Material.POLYESTER)
    assert page.sizes["M"] == {"총장": 68, "가슴단면": 55.5, "밑단둘레": 90}
    assert page.measurements()["L"].length == 70
    assert page.measurements()["L"].chest is None
    # 스크롤하지 않아 저장되지 않은 사진은 없다고 알 수 있어야 한다
    assert page.file(page.detail_photos[0]) is None
    assert page.file(page.detail_photos[1]) == b"image"
    page.files = {f"{page.photo}?w=78": b"s", f"{page.photo}?w=900": b"large"}
    assert page.file(page.photo) == b"large"


def test_에이블리는_상세_설명_안의_사진만_상세_사진이다() -> None:
    html = f"""<meta property="og:title" content="롱 스커트 - 에이블리">
    <meta property="og:image" content="{CDN}/cover.jpg">
    <h1>롱 스커트</h1><p>30,000원</p><p>10%</p><p>27,000원</p>
    <div class="x goods-content-html"><p><img src="{CDN}/a.jpg"><br>
    <img src="{CDN}/b.jpg"></p></div><img src="{CDN}/ad.jpg">
    <table><tr><th>사이즈</th><th>S</th><th>M</th></tr>
    <tr><th>총장</th><td>88cm</td><td>90cm</td></tr>
    <tr><th>허리단면</th><td>32</td><td>34</td></tr></table>"""
    page = saved_page.read(mhtml("https://mobile.a-bly.com/goods/456", html))
    assert page.url == "https://m.a-bly.com/goods/456/install"
    assert (page.name, page.price) == ("롱 스커트", 27000)
    assert page.detail_photos == [f"{CDN}/a.jpg", f"{CDN}/b.jpg"]
    assert page.sizes["M"] == {"총장": 90, "허리단면": 34}
    assert page.gender() is None and page.brand is None and page.hashtags == []


def test_상품_페이지가_아니면_읽지_않는다() -> None:
    with pytest.raises(ValueError):
        saved_page.read(b"<html></html>")
    with pytest.raises(ValueError):
        saved_page.read(mhtml("https://example.org/products/1", MUSINSA))
    with pytest.raises(ValueError):
        saved_page.read(mhtml("https://www.musinsa.com/products/1", "<p>로그인</p>"))
    message = EmailMessage()
    message["Snapshot-Content-Location"] = "https://www.musinsa.com/products/1"
    with pytest.raises(ValueError):
        saved_page.read(message.as_bytes())


def test_저장한_페이지의_상품이_등록_파일을_거쳐_화면에_나온다(
    client: TestClient, session: Session
) -> None:
    page = saved_page.read(mhtml("https://www.musinsa.com/products/123", MUSINSA))
    item = saved_page.to_product(page, Category.TOP)
    entry = {
        "source_url": item.source_url,
        "category": "top",
        "fetched_on": item.fetched_on,
        "name": item.name,
        "image_url": item.image_url,
        "price": item.price,
        "detail_image_urls": item.detail_image_urls,
        "brand": item.brand,
        "list_price": item.list_price,
        "materials": item.attributes.materials,
        "fit": item.attributes.fit,
    }
    [moved] = CATALOG.validate_python([entry])
    product_id = register(session, moved.to_product())
    detail = client.get(f"/api/products/{product_id}").json()
    assert (detail["brand"], detail["list_price"]) == ("브랜드", 59000)
    assert len(detail["detail_image_urls"]) == 3
    assert detail["attributes"]["fit"] == "regular"
    with pytest.raises(ValueError):
        CATALOG.validate_python([entry | {"list_price": 100}])[0].to_product()
