# ==============================================================================
# Stage 1: Build React + Vite + Tailwind CSS Frontend
# ==============================================================================
FROM node:22-slim AS frontend-builder

WORKDIR /frontend

COPY package.json ./
RUN npm install --no-audit --no-fund --legacy-peer-deps

COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src

RUN npm run build

# ==============================================================================
# Stage 2: Python 3.12 + FastAPI + Media Tooling Runtime
# ==============================================================================
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PUID=1000 \
    PGID=1000 \
    TZ=UTC \
    CONFIG_DIR=/config \
    MEDIA_DIR=/data \
    STATIC_DIR=/app/static \
    HOST=0.0.0.0 \
    PORT=8008 \
    CENTERFOLD_LOG_LEVEL=INFO

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    gosu \
    curl \
    ca-certificates \
    libwebp-dev \
    libjpeg62-turbo-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --upgrade pip \
    && pip install -r /app/requirements.txt \
    && pip install --no-cache-dir --upgrade gallery-dl yt-dlp

COPY backend/app /app/app
COPY backend/tests /app/tests
COPY --from=frontend-builder /frontend/dist /app/static
COPY docker-entrypoint.sh /docker-entrypoint.sh

RUN chmod +x /docker-entrypoint.sh \
    && mkdir -p /config /data

VOLUME ["/config", "/data"]

EXPOSE 8008

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/api/v1/health" || exit 1

ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn app.main:app --host \"${HOST:-0.0.0.0}\" --port \"${PORT:-8008}\" --proxy-headers"]
