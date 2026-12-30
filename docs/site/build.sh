#!/bin/bash
# The web pages: the start page, and the requirements in the folder requirements. Usage: docs/site/build.sh FOLDER   (needs uv)
set -euo pipefail
cd "$(dirname "$0")/../.."
out=$(realpath -m "$1")
docs/requirements/render.sh "$out/requirements"
player=src/plasticity/player/static
mkdir -p "$out/img" "$out/fonts"
cp docs/site/{index.html,site.css,site.js} "$player"/{answer,drawing}.js "$out/"
cp -r docs/site/stills "$out/"
cp docs/site/icon.svg docs/site/share.png "$out/img/"
cp "$player"/fonts/* "$out/fonts/"
python3 docs/site/answers.py examples/binary_search/eval.json > "$out/answers.json"
{ grep -ohE '(src|href)="[^"#]+"|url\("[^"]+"\)' "$out/index.html" "$out/site.css" | cut -d'"' -f2 | grep -v '^https:'
  grep -oE '"still": "[^"]+"' "$out/answers.json" | sed 's/.*"\(.*\)"/stills\/\1.webp/'; } |
  while read -r l; do [ -e "$out/$l" ] || { echo "the start page points to $l, which does not exist"; exit 1; }; done
echo "$out/index.html"
