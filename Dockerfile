# Stage 1: Build static SPA bundle
FROM node:22-alpine AS frontend-builder
ARG NPM_REGISTRY=https://registry.npmjs.org
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --registry=${NPM_REGISTRY}
COPY frontend/ ./
RUN npm run build

# Stage 2: Lightweight Python runtime serving API + static SPA
FROM python:3.12-slim AS runtime
ARG PIP_INDEX_URL=https://pypi.org/simple
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    DATA_DIR=/data \
    PORT=8000

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -i ${PIP_INDEX_URL} \
    $(grep -v '^pytest' backend/requirements.txt)

COPY backend/app ./backend/app
COPY backend/seed ./backend/seed
COPY packs/kosys_scene_lessons.json ./packs/kosys_scene_lessons.json
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN mkdir -p /data/media/tts /data/media/clips

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
