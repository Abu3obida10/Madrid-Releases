#!/usr/bin/env bash
# The only way this lane pushes main.
#
# Owner 2026-12-07 (parent), after a red suite reached main twice in one day because a pipeline's exit status was
# read from a grep of its output instead of from the process itself: grep finds the word FAILED, prints it, and
# exits 0, so "run the tests && push" pushed on a red suite. This script branches on exit codes only, sets -e and
# pipefail so a pipe cannot swallow a failure, and exits non-zero itself when the suite or the gate fails, so an
# `&&` chain that calls it stops.
#
# 2026-12-10 (parent): the guard could not finish. The suite takes over two minutes and the push was its last
# line, so a caller with a shorter time limit never reached the push and every lane walked around the script.
# It resumes now: the suite and the gate run once, their result is written to a receipt keyed to the exact tree
# (`git rev-parse HEAD`, with a clean working tree), and a second call reads that receipt and pushes. Nothing is
# skipped - the receipt names the sha it belongs to, and a tree that moved needs the suite again.
set -euo pipefail

SUITE_CMD=${SUITE_CMD:-python3 -m unittest discover -s tests}
GATE_CMD=${GATE_CMD:-python3 scripts/team_country_gate.py --centre match_center.json --strict --baseline team_country_gate.baseline}
PUSH_CMD=${PUSH_CMD:-}
# Outside the tree on purpose: a receipt inside the tree would change the tree it is certifying.
RECEIPT_DIR=${PUSH_RECEIPT_DIR:-${TMPDIR:-/tmp}/madrid-push-receipts}

if ! sha=$(git rev-parse HEAD 2>/dev/null); then
  echo "refusing to push: not a git tree" >&2
  exit 1
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "refusing to push: the working tree has uncommitted changes, so no sha describes what would be pushed" >&2
  exit 1
fi

mkdir -p "$RECEIPT_DIR"
receipt="$RECEIPT_DIR/$sha.json"

if [ -f "$receipt" ] && grep -q '"result": "ok"' "$receipt"; then
  echo "receipt for $sha: the suite and the gate already passed on this tree"
else
  started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  status=0
  bash -c "$SUITE_CMD" || status=$?
  if [ "$status" -ne 0 ]; then
    echo "refusing to push: the suite failed (exit $status)" >&2
    exit 1
  fi
  status=0
  bash -c "$GATE_CMD" > /dev/null || status=$?
  if [ "$status" -ne 0 ]; then
    echo "refusing to push: the feed gate failed (exit $status)" >&2
    exit 1
  fi
  cat > "$receipt" <<JSON
{
  "sha": "$sha",
  "result": "ok",
  "suite": "passed",
  "gate": "passed",
  "started_at": "$started",
  "finished_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "note": "the suite and the gate ran on this exact tree (clean working tree at this sha)"
}
JSON
  echo "receipt written for $sha"
fi

if [ -z "$PUSH_CMD" ]; then
  echo "checks passed; PUSH_CMD is empty so nothing was pushed" >&2
  exit 0
fi
bash -c "$PUSH_CMD"
