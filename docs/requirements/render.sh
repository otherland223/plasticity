#!/bin/bash
# The requirements as web pages, with links to tests and code. Usage: docs/requirements/render.sh FOLDER   (needs uv)
set -euo pipefail
cd "$(dirname "$0")/../.."
out=$(realpath -m "$1")
[ -e "$out" ] && [ -n "$(ls -A "$out")" ] && { echo "$out is not empty"; exit 1; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/project"
git ls-files -z --cached --others --exclude-standard -- docs/requirements src tests ':!*.woff2' |
  while IFS= read -r -d '' f; do [ ! -e "$f" ] || printf '%s\0' "$f"; done | tar --null -T - -c | tar -x -C "$tmp/project"
doc=$tmp/project/docs/requirements/requirements.sdoc
python3 tests/trace.py links "$doc"
sed -i "s/^VERSION: .*/VERSION: $(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)/" "$doc"
cp docs/requirements/strictdoc_config.py "$tmp/project/"
(cd "$tmp/project" && uvx -q strictdoc@0.33.1 export . --formats=html --output-dir "$tmp/out" > "$tmp/log" 2>&1) || { cat "$tmp/log"; exit 1; }
! grep -iE "^(warning|error)" "$tmp/log" || exit 1
cat docs/requirements/style.css >> "$tmp/out/html/_static/node_content.css"
rm -rf "$tmp"/out/html/_static/{mathjax,mermaid,plantuml,nestor}      # not used here
mkdir -p "$out"
cp -r "$tmp/out/html/." "$out/"
echo "$out/index.html"
