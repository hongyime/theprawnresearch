FROM ghcr.io/astral-sh/uv:python3.13-trixie

COPY ./pyproject.toml /theprawnresearch/pyproject.toml
COPY ./uv.lock /theprawnresearch/uv.lock
WORKDIR /theprawnresearch
RUN uv sync --frozen --no-install-project -i https://mirrors.aliyun.com/pypi/simple/

COPY ./src /theprawnresearch/src
COPY ./tests /theprawnresearch/tests
RUN uv sync --frozen -i https://mirrors.aliyun.com/pypi/simple/

ENV TZ=Asia/Shanghai