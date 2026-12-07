#!/usr/bin/env bash
# The only way this lane pushes main.
#
# Owner 2026-12-07 (parent), after a red suite reached main twice in one day because a pipeline's exit status was
# read from a grep of its output instead of from the process itself: grep finds the word FAILED, prints it, and
# exits 0, so "run the tests && push" pushed on a red suite. This script branches on exit codes only, sets -e and
# pipefail so a pipe cannot swallow a failure, and exits non-zero itself when the suite or the gate fails, so an
# `&&` chain that calls it stops.
#
# SUITE_CMD, GATE_CMD and PUSH_CMD exist so the guard can be tested by feeding it a failing suite; the defaults are
# what runs for real. It never pushes when a check fails, and it says which check failed and what it exited with.
set -euo pipefail

SUITE_CMD=${SUITE_CMD:-python3 -m unittest discover -s tests}
GATE_CMD=${GATE_CMD:-python3 scripts/team_country_gate.py --centre match_center.json --strict --baseline team_country_gate.baseline}
PUSH_CMD=${PUSH_CMD:-}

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

if [ -z "$PUSH_CMD" ]; then
  echo "checks passed; PUSH_CMD is empty so nothing was pushed" >&2
  exit 0
fi
bash -c "$PUSH_CMD"
