#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin ]]; then
  echo 'A macOS host is required to produce DJAI.app. See docs/macos.md.' >&2
  exit 1
fi
python_command="${DJAI_BUILD_PYTHON:-python3.12}"
command -v "$python_command" >/dev/null || { echo 'Install Python 3.12, or set DJAI_BUILD_PYTHON to its executable.' >&2; exit 1; }
for tool in ffmpeg ffprobe; do
  command -v "$tool" >/dev/null || { echo 'Install FFmpeg (for example: brew install ffmpeg).' >&2; exit 1; }
done
"$python_command" -c 'import sys; assert sys.version_info[:2] == (3, 12), "Build using Python 3.12"'
"$python_command" scripts/backup-library.py
"$python_command" -m venv .venv-mac
.venv-mac/bin/python -m pip install -r requirements-desktop.txt
.venv-mac/bin/python -m pytest -q
.venv-mac/bin/python scripts/make-mac-icon.py
.venv-mac/bin/python -m PyInstaller --noconfirm --clean packaging/DJAI.spec
codesign --verify --deep --strict --verbose=2 dist/DJAI.app
.venv-mac/bin/python scripts/check-mac-bundle.py dist/DJAI.app
architecture="$(.venv-mac/bin/python -c 'import platform; print(platform.machine())')"
ditto -c -k --sequesterRsrc --keepParent dist/DJAI.app "dist/DJAI-macOS-${architecture}.zip"
echo "Built dist/DJAI.app and dist/DJAI-macOS-${architecture}.zip"
echo 'This development build is not notarized. See docs/macos.md before sharing it.'
