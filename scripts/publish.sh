#!/bin/bash
# Publish step for data pushes: regenerate state.json AFTER the final write of every data file, verify, commit, push.
# Usage: scripts/publish.sh "commit message"
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/guard_regressions.py   # restore any file the local rebuild regressed; the live copy goes out instead
# The feed gate blocks: a served file that fails a check is not published. docs/feed-gate.md owns the rules; the
# crest URL sample is left to the feed-gate workflow so a publish never waits on 20 fetches. Owner 2026-12-07:
# a gate that only reports is a dashboard.
python3 scripts/feed_gate/validate_feeds.py --dir . --health health/health.json --baseline health/baseline.json \
  --commit "$(git rev-parse --short HEAD 2>/dev/null || echo pending)" \
  --ref "$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)" --no-http
python3 scripts/make_state.py
python3 scripts/make_state.py --check
git add -A
git commit -m "$1"
python3 scripts/make_state.py --check   # state.json is part of this same commit, re-verified on the committed bytes
git push
