# run.sh를 돌릴 곳. AWS CLI는 넣지 않는다. aws 명령은 fake_aws.py가 대신한다
FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim
RUN apt-get update -qq && apt-get install -yqq procps gawk >/dev/null && pip install -q pillow==13.0.0
