#!/bin/sh
set -eu
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  exec python3 -m game_intelligence serve --open
else
  exec python -m game_intelligence serve --open
fi
