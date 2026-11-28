#!/usr/bin/env bash
# Stops only the processes start.sh started (with their children: npm runs node). --db also stops the DB container.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
state="$root/data/outputs/server-processes.json"
ollama_pid="$root/data/outputs/ollama.pid"

kill_tree() {
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$child"; done
  kill "$1" 2>/dev/null || true
}

if [ -f "$state" ]; then
  for pid in $(grep -oE '[0-9]+' "$state"); do kill_tree "$pid"; done
  rm -f "$state"
  echo "API와 웹 서버를 껐습니다."
else
  echo "이 스크립트로 켠 서버가 없습니다."
fi
if [ -f "$ollama_pid" ]; then
  kill "$(cat "$ollama_pid")" 2>/dev/null || true
  rm -f "$ollama_pid"
  echo "로컬 모델 서버(Ollama)를 종료했습니다."
fi
if [ "${1:-}" = "--db" ]; then
  (cd "$root" && docker compose stop)
  echo "DB를 껐습니다. (데이터는 남아 있습니다)"
fi
