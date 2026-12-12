FROM ghcr.io/astral-sh/uv:python3.13-trixie

COPY ./theprawnresearch/pyproject.toml /theprawnresearch/pyproject.toml
COPY ./theprawnresearch/uv.lock /theprawnresearch/uv.lock
WORKDIR /theprawnresearch
RUN uv sync --frozen --no-install-project -i https://mirrors.aliyun.com/pypi/simple/

COPY ./theprawnresearch /theprawnresearch
RUN uv sync --frozen -i https://mirrors.aliyun.com/pypi/simple/

ENV TZ=Asia/Shanghai