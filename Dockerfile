# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /build
# Dependencies change less often than code, so they get their own layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY LICENSE NOTICE README.md ./
COPY vendor ./vendor
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
# The MCP Registry checks that this matches the name in server.json.
LABEL io.modelcontextprotocol.server.name="io.github.BorjaOuterelo/wikianywhere"
COPY --from=build /build/.venv /build/.venv
# The state folder is writable by any user ID, because a NAS may need its own.
RUN mkdir /vault && mkdir -m 1777 /state
ENV PATH="/build/.venv/bin:$PATH" \
    HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    WIKIANYWHERE_HOST=0.0.0.0 \
    WIKIANYWHERE_PORT=8765 \
    WIKIANYWHERE_STATE_DIR=/state \
    WIKIANYWHERE_VAULT=/vault
USER 1000:1000
VOLUME ["/state"]
EXPOSE 8765
HEALTHCHECK --interval=1m --timeout=5s --start-period=15s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=4)"]
ENTRYPOINT ["wikianywhere"]
CMD ["serve"]
