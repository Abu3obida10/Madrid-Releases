#!/bin/bash
# Publish step for data pushes: regenerate state.json AFTER the final write of every data file, verify, commit, push.
# Usage: scripts/publish.sh "commit message"
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/guard_regressions.py   # restore any file the local rebuild regressed; the live copy goes out instead
python3 scripts/make_state.py
python3 scripts/make_state.py --check
git add -A
git commit -m "$1"
python3 scripts/make_state.py --check   # state.json is part of this same commit, re-verified on the committed bytes
git push
