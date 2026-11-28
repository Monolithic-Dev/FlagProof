#!/usr/bin/env bash
set -euo pipefail

if command -v uv >/dev/null 2>&1; then
  PY="uv run python"
  CLI="uv run flagproof"
else
  PY="python"
  CLI="flagproof"
fi

TMP1=$(mktemp -d)
TMP2=$(mktemp -d)
trap 'rm -rf "$TMP1" "$TMP2"' EXIT

set +e
$CLI verify --document demo/environment-document.json --invariants flagproof.yaml --out "$TMP1" --no-llm >/dev/null
RC1=$?
$CLI verify --document demo/environment-document.json --invariants flagproof.yaml --out "$TMP2" --no-llm >/dev/null
RC2=$?
set -e

test "$RC1" -eq 1
test "$RC2" -eq 1

# Compare structural outputs (verdicts, witnesses, summary) after masking wall-clock timestamps
$PY -c "
import json, pathlib, sys
d1 = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))
d2 = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding='utf-8'))
d1['generated_at'] = d2['generated_at'] = ''
for f in d1['findings'] + d2['findings']:
    f['created_at'] = ''
assert d1 == d2, 'Determinism mismatch in findings.json!'
print('Determinism check PASSED: identical findings, verdicts, and witnesses.')
" "$TMP1/findings.json" "$TMP2/findings.json"
