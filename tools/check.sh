#!/usr/bin/env bash
# Scan each fixture, build a page and run the headless checks. Needs Playwright with Chromium.
set -euo pipefail
cd "$(dirname "$0")/.."
S=skill/pathfinder/scripts
for fx in tests/fixtures/*/; do
  name=$(basename "$fx")
  out=".work/check/${name:?}"
  mkdir -p "$out"
  find "$out" -mindepth 1 -delete          # start from an empty folder
  echo "== $name"
  python3 "$S/scan_repo.py" --repo "$fx" --out "$out" --name "$name" > "$out/scan.log"
  python3 "$S/build_page.py" --dir "$out" --repo "$fx" > "$out/build.log"
  python3 "$S/check_page.py" "$out/pathfinder.html"
done
