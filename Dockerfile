# The images of the API, of the storage consumer and of the migrations. Each has only its own
# packages and code (SEC-30). Built from the root of the repo, and .dockerignore lists what gets in.
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

# uv stays behind in this stage, and so does everything else that installs.
FROM python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/local/bin/python3 \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./

FROM build AS serve-packages
RUN uv sync --locked --only-group serve

FROM build AS store-packages
RUN uv sync --locked --only-group store

FROM build AS migrate-packages
RUN uv sync --locked --only-group migrate

FROM python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS base
# pip installs packages, which nothing here may do.
RUN python -m pip uninstall --yes --quiet --root-user-action=ignore pip
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

FROM base AS migrate
COPY --from=migrate-packages /opt/venv /opt/venv
COPY migrations ./migrations
USER 10001:10001
CMD ["alembic", "--config", "migrations/alembic.ini", "upgrade", "head"]

FROM base AS store
COPY --from=store-packages /opt/venv /opt/venv
COPY config ./config
COPY api ./api
COPY engine ./engine
COPY consumers ./consumers
USER 10001:10001
CMD ["python", "-m", "consumers.storage"]

FROM base AS serve
COPY --from=serve-packages /opt/venv /opt/venv
# A new volume takes over this owner.
RUN install --directory --owner=10001 --group=10001 --mode=0700 /spool
COPY config ./config
COPY models ./models
COPY engine ./engine
COPY api ./api
USER 10001:10001
CMD ["python", "-m", "api"]
