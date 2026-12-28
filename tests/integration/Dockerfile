# The integration tests. Compose runs them on the internal network, because no port is published.
# Built from the root of the repo. .dockerignore lists the only files that can get in.
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/local/bin/python3 \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked

# uv stays behind in the build stage.
FROM python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY pyproject.toml ./
COPY config ./config
COPY api ./api
COPY consumers ./consumers
COPY models ./models
COPY schemas ./schemas
COPY sim ./sim
COPY engine ./engine
COPY experiments ./experiments
COPY learning ./learning
COPY tests ./tests
# A new volume takes over this owner.
RUN install --directory --owner=10001 --group=10001 --mode=0700 /load
USER 10001:10001
CMD ["pytest", "-m", "integration", "-p", "no:cacheprovider", "-p", "no:hypothesispytest", "--durations=5", "-v", "tests/integration"]
