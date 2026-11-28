#!/usr/bin/env bash
# macOS/Linux launcher mirroring scripts/start.ps1: DB (Docker) + API (8000) + web (3000), localhost only.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
outputs="$root/data/outputs"

if [ ! -x .venv/bin/python ]; then
  echo "Python 환경이 없습니다. 먼저 uv sync --python 3.11 을 실행하세요." >&2; exit 1
fi
if [ ! -d web/node_modules ]; then
  echo "웹 패키지가 없습니다. 먼저 (cd web && npm install) 을 실행하세요." >&2; exit 1
fi
if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo "Docker가 꺼져 있습니다. Docker Desktop을 켠 뒤 다시 실행하세요." >&2; exit 1
fi
for port in 8000 3000; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "포트 $port 를 이미 쓰고 있습니다. 이미 켜져 있으면 scripts/stop.sh 로 끈 뒤 다시 실행하세요." >&2; exit 1
  fi
done
mkdir -p "$outputs"

# 1. Database, waiting for the healthcheck in docker-compose.yml.
docker compose up -d --wait

# Local review provider needs its own Ollama server; never started for other providers.
if grep -qE '^IMPROVEMENT_PROVIDER=local_ollama' .env 2>/dev/null; then
  ollama="$(command -v ollama || echo "$HOME/.local/bin/ollama")"
  if [ -x "$ollama" ] && ! curl -fsS http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
    nohup "$ollama" serve > "$outputs/ollama.log" 2>&1 &
    echo "$!" > "$outputs/ollama.pid"
    echo "로컬 모델 서버(Ollama)를 시작했습니다."
  fi
fi

# 2. API and web app in the background; PIDs saved for stop.sh.
PYTHONUTF8=1 nohup .venv/bin/python -m uvicorn backend.main:app \
  --host 127.0.0.1 --port 8000 > "$outputs/api.log" 2>&1 &
api_pid=$!
(cd web && nohup npm run dev -- --port 3000 > "$outputs/web.log" 2>&1) &
web_pid=$!
printf '[{"process_id": %s}, {"process_id": %s}]\n' "$api_pid" "$web_pid" > "$outputs/server-processes.json"

# 3. Wait until both answer, so the printed links work right away.
for url in http://127.0.0.1:8000/health http://127.0.0.1:3000; do
  for _ in $(seq 60); do
    curl -fs -o /dev/null --max-time 5 "$url" && break
    curl -s -o /dev/null --max-time 5 -w '%{http_code}' "$url" | grep -q '^3' && break  # redirect = up
    sleep 2
  done
done

echo "웹 화면: http://localhost:3000"
echo "API 문서: http://127.0.0.1:8000/docs"
echo "종료: ./scripts/stop.sh   (DB까지 끄려면 ./scripts/stop.sh --db)"
