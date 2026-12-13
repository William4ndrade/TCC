#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

HOST="${FLASK_HOST:-$(python3 -c 'import json;print(json.load(open("config.json"))["server"]["host"])')}"
PORT="${FLASK_PORT:-$(python3 -c 'import json;print(json.load(open("config.json"))["server"]["port"])')}"

echo "[start] Subindo Postgres (docker compose)..."
if ! docker info >/dev/null 2>&1; then
    echo "[start] Docker daemon não está rodando. Inicie o Docker Desktop e tente novamente." >&2
    exit 1
fi
docker compose up -d postgres

echo "[start] Aguardando Postgres ficar healthy..."
for i in $(seq 1 30); do
    STATUS="$(docker inspect -f '{{.State.Health.Status}}' tcc-postgres 2>/dev/null || echo "starting")"
    if [ "${STATUS}" = "healthy" ]; then
        echo "[start] Postgres healthy."
        break
    fi
    if [ "${i}" = "30" ]; then
        echo "[start] Timeout esperando Postgres (status=${STATUS})." >&2
        exit 1
    fi
    sleep 1
done

echo "[start] Verificando porta ${PORT}..."
PIDS="$(lsof -ti tcp:"${PORT}" -sTCP:LISTEN || true)"
if [ -n "${PIDS}" ]; then
    echo "[start] Porta ${PORT} em uso pelos PIDs: ${PIDS}. Encerrando..."
    kill ${PIDS} 2>/dev/null || true
    sleep 1
    STILL="$(lsof -ti tcp:"${PORT}" -sTCP:LISTEN || true)"
    if [ -n "${STILL}" ]; then
        echo "[start] Processo resistente. Enviando SIGKILL: ${STILL}"
        kill -9 ${STILL} 2>/dev/null || true
        sleep 1
    fi
fi

if [ -d "venv" ]; then
    source venv/bin/activate
elif [ -d ".venv" ]; then
    source .venv/bin/activate
fi

echo "[start] Iniciando Flask em ${HOST}:${PORT}"
exec python app.py
