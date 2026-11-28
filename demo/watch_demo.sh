#!/usr/bin/env bash
set -euo pipefail

FEED_DIR="${1:-demo/watch_feed}"
mkdir -p "$FEED_DIR"
cp demo/environment-document.json "$FEED_DIR/01-baseline.json"

echo "Watching $FEED_DIR (copy demo/environment-document.after-dashboard-edit.json into $FEED_DIR to trigger I-002 violation)..."
exec flagproof watch --document-source "$FEED_DIR" --invariants flagproof.yaml --interval 5 --open-draft-pr
