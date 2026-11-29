#!/usr/bin/env bash
set -euo pipefail

# Build static frontend locally (zero Node memory spike on 2C2G server),
# sync to remote host, and build/start the lightweight Python Docker container.
REMOTE_HOST="${REMOTE_HOST:-root@8.133.164.205}"
REMOTE_DIR="${REMOTE_DIR:-/opt/kotobit}"

echo "==> Building static frontend locally..."
(cd frontend && npm run build)

echo "==> Syncing runtime files to ${REMOTE_HOST}:${REMOTE_DIR}..."
ssh "${REMOTE_HOST}" "mkdir -p ${REMOTE_DIR}/data ${REMOTE_DIR}/frontend"
rsync -az --delete \
  --exclude '__pycache__' --exclude '.pytest_cache' --exclude 'tests' \
  backend/ "${REMOTE_HOST}:${REMOTE_DIR}/backend/"
rsync -az --delete frontend/dist/ "${REMOTE_HOST}:${REMOTE_DIR}/frontend/dist/"
scp Dockerfile.prebuilt docker-compose.yml .env.example "${REMOTE_HOST}:${REMOTE_DIR}/"

echo "==> Building & starting Docker container on remote host..."
ssh "${REMOTE_HOST}" "cd ${REMOTE_DIR} && docker build -f Dockerfile.prebuilt -t kotobit:latest . && docker compose up -d --no-build"
echo "==> Done! Verify: curl -s http://${REMOTE_HOST#*@}/api/health"
