#!/usr/bin/env bash
# One live run: AI notes for every alert day, then the committed baseline.
# Needs ANTHROPIC_API_KEY in your shell; it is never written to disk.
set -euo pipefail
export PYTHONUNBUFFERED=1
unset VIRTUAL_ENV
cd "$(dirname "$0")/.."
exec > >(tee live_demo.log) 2>&1

if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
  echo "ANTHROPIC_API_KEY is not set; export it in this shell first" >&2
  exit 1
fi

echo "== 1. generate, load and build 120 days"
uv run obs generate
uv run obs load
uv run obs build -q

echo "== 2. AI notes for every alert day (one batch, capped at \$1)"
uv run obs triage --plan
uv run obs triage --require-complete --max-cost 1.00

echo "== 3. rebuild with the notes, score, save the baseline"
uv run obs build -q
uv run obs eval --save-baseline
