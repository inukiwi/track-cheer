# Build frontend
FROM node:22-alpine AS build-stage
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

# Backend
FROM python:3.12-slim AS runner-stage
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

COPY --from=ghcr.io/astral-sh/uv:0.12.17 /uv /uvx /bin/

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY --from=build-stage /frontend/dist ./static
COPY docker-entrypoint.sh /app/docker-entrypoint.sh

RUN useradd --create-home --uid 10001 --shell /bin/sh appuser \
    && mkdir -p /app/uploads/cheer_recordings \
    && chmod +x /app/docker-entrypoint.sh \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8196

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8196'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health/ready', timeout=3)"

ENTRYPOINT ["/app/docker-entrypoint.sh"]
