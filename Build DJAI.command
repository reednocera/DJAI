#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$(dirname "$0")"
echo 'Building DJAI and preparing its local music models.'
echo 'The first model setup downloads several GB of source weights and conversion tools.'
echo 'Later launches use the saved models and do not upload your music.'
model_config="${DJAI_DATA_DIR:-$HOME/Library/Application Support/DJAI}/local-models.json"
if bash scripts/build-mac.sh && { [[ -f "$model_config" ]] || bash scripts/setup-local-models.sh; }; then
  open dist/DJAI.app
  echo 'DJAI is ready. Select Library analysis and start with a 20-song test.'
else
  echo 'Setup stopped. Copy the last error from this window for troubleshooting.' >&2
  read -r -p 'Press Return to close this window. '
  exit 1
fi
