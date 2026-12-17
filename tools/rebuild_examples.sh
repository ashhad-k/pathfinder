#!/usr/bin/env bash
# Rebuild the demo pages in docs/ from the pinned commits. Needs git and network access.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
S=$ROOT/skill/pathfinder/scripts
W=$ROOT/.work/examples
mkdir -p "$W"

fetch() {   # name, url, commit
  local name=${1:?} url=${2:?} commit=${3:?}
  if [ ! -d "$W/$name-src/.git" ]; then git clone --quiet "$url" "$W/$name-src"; fi
  git -C "$W/$name-src" fetch --quiet origin "$commit"
  git -C "$W/$name-src" checkout --quiet "$commit"
}

build() {   # name, knowledge folder, scan options...
  local name=${1:?} kd=${2:?}; shift 2
  local out="${W:?}/${name:?}-kd"
  mkdir -p "$out"
  find "$out" -mindepth 1 -delete          # start from an empty folder
  cp -r "$kd"/. "$out/"
  python3 "$S/scan_repo.py" --repo "$W/$name-src" --out "$out" "$@" > "$W/$name-scan.log"
  python3 "$S/build_page.py" --dir "$out" --repo "$W/$name-src" | grep -E "references:|thin|EMPTY|Wrote" || true
  cp "$out/pathfinder.html" "$ROOT/docs/$name.html"
}

fetch django-crm https://github.com/MicroPyramid/Django-CRM f63fe8cf22bd818cea45427b48ef59da24206ff1
build django-crm "$ROOT/examples/django-crm" --name "BottleCRM (Django-CRM)"

fetch flask https://github.com/pallets/flask 49943b5a94413a530761350f04e896f76e8d620e
build flask "$ROOT/skill/pathfinder/examples/flask-sample" --include src/flask --include examples/tutorial/flaskr
