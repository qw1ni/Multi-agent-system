# syntax=docker/dockerfile:1
# Все сервисы ИАС в одном контейнере: парсер, оркестратор, конвертер, MiniLM, API и сайт.
# Сборка из корня репозитория:
#   docker buildx build --platform linux/amd64 -f docker/app.Dockerfile -t ias-app .

FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS client
WORKDIR /client
COPY client/ias_university_materials/package.json client/ias_university_materials/package-lock.json ./
# Lock-файлы записаны npm 11; npm 10 из node:22 считает их рассинхронизированными
RUN npx -y npm@11.6.2 ci --no-audit --no-fund
COPY client/ias_university_materials/ ./
RUN npm run build

FROM node:22-bookworm-slim AS server
WORKDIR /server
COPY server/package.json server/package-lock.json ./
RUN npx -y npm@11.6.2 ci --no-audit --no-fund
# Без openssl Prisma генерирует движок под openssl 1.1, а в итоговом образе 3.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssl \
    && rm -rf /var/lib/apt/lists/*
COPY server/prisma ./prisma
COPY server/prisma.config.ts ./
RUN DATABASE_URL="postgresql://postgres:postgres@localhost:5432/university_library_db" npx prisma generate

FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 openssl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node:22-bookworm-slim /usr/local/bin/node /usr/local/bin/node

WORKDIR /app
COPY docker/requirements/ /tmp/req/
# Колёса заранее скачаны на хосте в docker/wheels (pip download под linux x86_64)
RUN --mount=type=bind,source=docker/wheels,target=/tmp/wheels \
    python -m venv biblio_parser/.venv \
    && biblio_parser/.venv/bin/pip install --no-index --find-links /tmp/wheels/parser -r /tmp/req/parser.txt
RUN --mount=type=bind,source=docker/wheels,target=/tmp/wheels \
    python -m venv agents/.venv \
    && agents/.venv/bin/pip install --no-index --find-links /tmp/wheels/agents -r /tmp/req/agents.txt
# cpu — колёса из docker/wheels/converter. cu126 — GTX 1060 (Pascal): CUDA 13 эту карту уже не содержит.
ARG TORCH_VARIANT=cpu
RUN --mount=type=bind,source=docker/wheels,target=/tmp/wheels \
    python -m venv doc_converter/.venv \
    && if [ "$TORCH_VARIANT" = "cu126" ]; then \
         LINKS="--find-links /tmp/wheels/converter --find-links /tmp/wheels/converter-cu126"; \
         SPEC="+cu126"; \
       else \
         LINKS="--find-links /tmp/wheels/converter"; \
         SPEC="+cpu"; \
       fi \
    && doc_converter/.venv/bin/pip install --no-index $LINKS "torch==2.14.1${SPEC}" "torchvision==0.29.1${SPEC}" \
    && printf 'torch==2.14.1%s\ntorchvision==0.29.1%s\n' "$SPEC" "$SPEC" > /tmp/torch-constraint.txt \
    && doc_converter/.venv/bin/pip install --no-index $LINKS --constraint /tmp/torch-constraint.txt -r /tmp/req/converter.txt

COPY --from=server /server/node_modules server/node_modules
COPY --from=client /client/build client/build
COPY server/ server/
COPY biblio_parser/ biblio_parser/
COPY agents/ agents/
COPY doc_converter/ doc_converter/
COPY ai_service/ ai_service/
COPY telegram_token.txt alert_chat.txt alert.env ./
COPY docker/run_all.sh docker/static.js docker/
COPY llm/ llm/

EXPOSE 3000 5001
CMD ["bash", "docker/run_all.sh"]
