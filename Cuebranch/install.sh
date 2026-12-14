#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
bash build.sh
temp=$(mktemp -d)
ditto -x -k dist/Cuebranch.zip "$temp"
open "$temp/Cuebranch.app"
