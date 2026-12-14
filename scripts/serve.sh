#!/usr/bin/env bash
# Run one private Web service and its single-GPU worker in the foreground.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${ARK_PYTHON:-.venv/bin/python}"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONUNBUFFERED=1
if [[ -f runtime/fonts.conf ]]; then
  export FONTCONFIG_FILE="$PWD/runtime/fonts.conf"
fi
if [[ -x runtime/chrome-linux/headless_shell ]]; then
  export ARK_CHROMIUM="${ARK_CHROMIUM:-$PWD/runtime/chrome-linux/headless_shell}"
  export LD_LIBRARY_PATH="$PWD/runtime/browser-libs:${LD_LIBRARY_PATH:-}"
fi
"$python_bin" -c 'from arkpicture.store import initialize; initialize()'
"$python_bin" -m arkpicture.worker &
worker_pid=$!
"$python_bin" -m uvicorn arkpicture.web:app --host 127.0.0.1 --port "${ARK_PORT:-7860}" &
web_pid=$!
cleanup() {
  kill "$web_pid" "$worker_pid" 2>/dev/null || true
  wait "$web_pid" "$worker_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 0' INT TERM
wait -n "$worker_pid" "$web_pid"
