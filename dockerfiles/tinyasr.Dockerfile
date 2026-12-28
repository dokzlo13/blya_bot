# syntax=docker/dockerfile:1

# TinyASR is GPL-3.0-or-later. The helper also installs its corresponding
# Rust source, headers, license and build script in /opt/tinyasr/src.
FROM rust:1.99.0-slim-bookworm AS tinyasr
RUN apt-get update && apt-get install --no-install-recommends --yes git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY utils/build_tinyasr.sh /build_tinyasr.sh
RUN /build_tinyasr.sh /opt/tinyasr

FROM python:3.13-slim-bookworm AS builder
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/

WORKDIR /build/blya_bot
COPY blya_bot/pyproject.toml blya_bot/uv.lock ./
COPY blya_bot/src/ ./src/
RUN UV_PROJECT_ENVIRONMENT=/app/.venv uv sync --frozen --no-dev --no-editable --extra tinyasr

# Keep the morphology dependencies in a separate build-only environment.
WORKDIR /build/dictgen
COPY dictgen/pyproject.toml dictgen/uv.lock ./
COPY dictgen/src/ ./src/
RUN uv sync --frozen --no-dev --no-editable
COPY fixtures/bad_words.txt /build/fixtures/
RUN .venv/bin/python -m dictgen -i /build/fixtures/bad_words.txt -o /build/fixtures/dict.bb --morphing

FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install --no-install-recommends --yes tini libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY LICENSE ./
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /build/fixtures/dict.bb /app/fixtures/dict.bb
COPY --from=tinyasr /opt/tinyasr /opt/tinyasr

ARG ENVIRONMENT
ENV ENVIRONMENT=${ENVIRONMENT:-production} \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:/app:${PATH}" \
    RECOGNITION__ENGINE=tinyasr \
    RECOGNITION__ENGINE_OPTIONS='{"model_path":"/opt/tinyasr","language":"ru"}'

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "blya_bot"]
