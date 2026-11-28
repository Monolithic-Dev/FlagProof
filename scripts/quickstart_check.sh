#!/usr/bin/env bash
set -euo pipefail

WORKDIR=$(mktemp -d)
trap 'rm -rf "$WORKDIR"' EXIT

git clone --recurse-submodules . "$WORKDIR/repo"
cd "$WORKDIR/repo"
uv sync --all-extras --no-dev
NO_BROWSER=1 make demo
test -f out/findings.json
test -f out/report.html
echo "Quickstart clean-clone check PASSED."
