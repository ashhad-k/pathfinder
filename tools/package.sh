#!/usr/bin/env bash
# Zip the skill folder into dist/pathfinder.skill
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
rm -f dist/pathfinder.skill
(cd skill && zip -qr ../dist/pathfinder.skill pathfinder -x '*__pycache__*' -x '*.DS_Store')
echo "dist/pathfinder.skill  $(du -h dist/pathfinder.skill | cut -f1)"
