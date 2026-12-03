# syntax=docker/dockerfile:1
#
# Färdig image med lagtexterna, embeddings och embeddingmodellen inbyggda: servern
# behöver inget nätverk när den startar.
#
#   docker build -t brf-mcp .
#   docker run -i --rm brf-mcp
#
# Embeddingmodell väljs med --build-arg EMBED_MODEL=kblab|e5|bge-m3.

ARG EMBED_MODEL=kblab

# --- Beroenden för målplattformen (amd64 eller arm64) ------------------------------
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS deps
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# --- Data: hämtar källorna och bygger databasen -------------------------------------
# Körs på byggmaskinens egen plattform (inte i emulering) och bara en gång per bygge;
# databasen och modellen är desamma för alla plattformar.
FROM --platform=$BUILDPLATFORM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS data
ARG EMBED_MODEL
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0 \
    HF_HOME=/opt/hf BRF_MCP_DB=/data/brf.db BRF_MCP_EMBED_MODEL=$EMBED_MODEL
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable
# DATA_VERSION ändras i varje CI-körning så att hämtningen aldrig tas från byggcachen.
ARG DATA_VERSION=lokal
RUN echo "Datahämtning $DATA_VERSION" \
    && /app/.venv/bin/brf-mcp-ingest \
    && rm -rf /data/raw /data/*.tmp

# --- Körning -----------------------------------------------------------------------
FROM python:3.13-slim-bookworm
ARG EMBED_MODEL
LABEL org.opencontainers.image.description="MCP-server med lagtext och regler för bostadsrättsföreningar"
RUN useradd --system --uid 1000 --no-create-home brf
COPY --from=deps /app/.venv /app/.venv
COPY --from=data /opt/hf /opt/hf
COPY --from=data --chown=brf:brf /data /data
ENV PATH=/app/.venv/bin:$PATH \
    BRF_MCP_DB=/data/brf.db \
    BRF_MCP_EMBED_MODEL=$EMBED_MODEL \
    HF_HOME=/opt/hf \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    PYTHONUNBUFFERED=1
USER brf
ENTRYPOINT ["brf-mcp"]
