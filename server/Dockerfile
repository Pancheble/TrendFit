# 서버, 배치, 워커가 함께 쓰는 배포용 이미지. 무엇을 할지는 실행 명령으로 고른다(deploy/compose.yaml)
FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim
ENV UV_PROJECT_ENVIRONMENT=/venv PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 CATALOG_DATA=/data
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --compile-bytecode --no-cache
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
COPY . .
RUN useradd --uid 10001 app && mkdir /data && chown app /data
USER app
# 앞에 nginx만 있고 포트를 밖에 열지 않아서, 넘겨받은 접속자 IP와 https를 믿는다
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--forwarded-allow-ips", "*"]
