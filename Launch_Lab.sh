#!/usr/bin/env bash
# Posture AI — universal launcher (Linux / macOS).
#
# Works from ANY folder: ./Launch_Lab.sh or bash Launch_Lab.sh
# It finds Python, creates .venv, installs the lab dependencies, downloads
# the MediaPipe pose model (the AI), wires the environment, and starts the
# lab. Nothing else to install by hand.
#
# Only prerequisite: Python 3.10+ (python3 on PATH).
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
MODEL_URL="https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task"
MODEL="$ROOT/models/pose_landmarker_full.task"

# --- 1) Find Python: existing venv, then python3, then python ---
PY=""
if [ -x "$ROOT/.venv/bin/python" ]; then PY="$ROOT/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then PY="python3"
elif command -v python >/dev/null 2>&1; then PY="python"
else
  echo "[ERROR] Python 3.10+ was not found."
  echo "        Install it (e.g. apt install python3-venv / brew install python),"
  echo "        then run this file again."
  exit 1
fi

# --- 2) Virtual environment (first run only) ---
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  echo "Creating virtual environment .venv ..."
  "$PY" -m venv "$ROOT/.venv"
  PY="$ROOT/.venv/bin/python"
fi

# --- 3) Dependencies (only when missing) ---
if ! "$PY" -c "import posture_ai, mediapipe" >/dev/null 2>&1; then
  echo "Installing dependencies (first run only, a few minutes) ..."
  "$PY" -m pip install --upgrade pip >/dev/null
  "$PY" -m pip install -e ".[lab]"
fi

# --- 4) Pose model: the AI itself (first run only, ~9 MB) ---
if [ ! -f "$MODEL" ]; then
  echo "Downloading pose model (MediaPipe, ~9 MB, first run only) ..."
  mkdir -p "$ROOT/models"
  if command -v curl >/dev/null 2>&1; then curl -L "$MODEL_URL" -o "$MODEL"
  else wget -O "$MODEL" "$MODEL_URL"; fi
fi

# --- 5) Environment: absolute paths, so data always lands in this repo ---
export POSTURE_AI_POSE_MODEL="$MODEL"
export POSTURE_AI_LAB_DB="$ROOT/data/lab/posture_lab.sqlite"

echo "Starting the posture lab on http://127.0.0.1:8000 ..."
( sleep 2
  if command -v open >/dev/null 2>&1; then open http://127.0.0.1:8000
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open http://127.0.0.1:8000; fi
) >/dev/null 2>&1 &
exec "$PY" -m posture_ai.lab.web_ui
