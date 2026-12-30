#!/bin/bash
# The quick checks: a few seconds, without rendering and without a browser. Usage: tests/check.sh
cd "$(dirname "$0")/.." || exit 1
git rev-parse -q --git-dir > /dev/null || { echo "this needs a clone made with git"; exit 1; }
bad=0
say() { if out=$("${@:2}" 2>&1); then echo "ok    $1"; else echo "WRONG $1"; echo "$out"; bad=1; fi; }
version() { # the same number in the program and at the top of the list of changes
  v=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
  grep -q "\"$v\"" src/plasticity/__init__.py || { echo "src/plasticity/__init__.py is not $v"; return 1; }
  grep -m1 '^## ' CHANGES.md | grep -q "^## $v, " || { echo "CHANGES.md does not start with $v"; return 1; }
}
links() { # every file that the documentation points to exists
  r=0
  for p in README.md SECURITY.md CHANGES.md docs/guide.md; do
    for l in $(grep -oE '\]\([^)#: ]+' "$p" | cut -c3-) $(grep -oE 'src="[^":]+"' "$p" | cut -d'"' -f2); do
      case $l in ../../*|https|http) ;; *) [ -e "$(dirname "$p")/$l" ] || { echo "$p: $l does not exist"; r=1; } ;; esac
    done
  done
  return $r
}
json() { for f in $(git ls-files '*.json'); do python3 -m json.tool "$f" > /dev/null || return 1; done; }
listed() { # GitHub runs every test file
  for f in tests/test_*.py; do grep -q "$f" .github/workflows/tests.yml || { echo "$f is not in tests.yml"; return 1; }; done
}
modules() { for f in src/plasticity/player/static/*.js docs/site/*.js; do node --check "$f" || return 1; done; }
say "Python" uvx -q ruff@0.15.0 check
say "JavaScript" modules
say "JSON" json
say "version and list of changes" version
say "requirements have code and tests" python3 tests/trace.py
say "every test runs on GitHub" listed
say "links in the documentation" links
say "the lock file is up to date" uv lock --check
exit $bad
