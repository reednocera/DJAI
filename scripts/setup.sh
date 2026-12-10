#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v ffmpeg >/dev/null || { echo 'FFmpeg is required for audio decoding.' >&2; exit 1; }
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt
