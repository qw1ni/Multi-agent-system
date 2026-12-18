#!/usr/bin/env bash
# Запуск всех сервисов ИАС внутри контейнера. Если любой процесс упал,
# контейнер завершается, и Docker поднимает его заново (--restart unless-stopped).
set -uo pipefail
cd /app

export DB_HOST="${DB_HOST:-ias-db}"
export DB_PORT="${DB_PORT:-5432}"
export DATABASE_URL="${DATABASE_URL:-postgresql://postgres:postgres@${DB_HOST}:${DB_PORT}/university_library_db?schema=public}"
export DOMAIN="${DOMAIN:-*}"
export DOCLING_DEVICE="${DOCLING_DEVICE:-cpu}"
export DOCLING_THREADS="${DOCLING_THREADS:-$(nproc)}"

echo "Жду PostgreSQL на ${DB_HOST}:${DB_PORT}..."
until (exec 3<>"/dev/tcp/${DB_HOST}/${DB_PORT}") 2>/dev/null; do
    sleep 2
done
echo "PostgreSQL доступен"

start() {
    local name="$1" dir="$2"
    shift 2
    (cd "$dir" && exec "$@") 2>&1 | sed -u "s/^/[${name}] /" &
}

start server    /app/server        node --import dotenv/config src/server.js
start parser    /app/biblio_parser .venv/bin/python -m app.main
start orch      /app/agents        env ORCHESTRATOR_HOST=127.0.0.1 ORCHESTRATOR_PORT=8003 \
                                   .venv/bin/python -m orchestrator.server
start converter /app/doc_converter env CONVERTER_HOST=127.0.0.1 CONVERTER_PORT=8004 \
                                   .venv/bin/python -m converter.server
start minilm    /app/ai_service    env HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
                                   ../doc_converter/.venv/bin/python -m uvicorn app.main:app \
                                   --host 127.0.0.1 --port 8002
start client    /app               node docker/static.js
start alert     /app/agents        .venv/bin/python -m orchestrator.notify_down

wait -n
echo "Один из сервисов завершился — перезапуск контейнера"
exit 1
