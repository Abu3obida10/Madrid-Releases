#!/usr/bin/env bash
# Land a build branch on main the one way this repository allows, and prove it afterwards.
#
# Owner's rule, 16 December: «التسليم من فرع بناء لـmain بيبقى merge --no-ff، مش fast-forward.
# أبدًا.» and after every merge `git merge-base --is-ancestor 74e1eff main` must be yes.
#
# Main asked for this to live in a script rather than in anyone's attention: a rule kept in
# the head is a rule that gets broken once and nobody notices, because a fast-forward looks
# exactly like a merge in `git log --oneline`. This refuses to fast-forward even when git
# would allow it, and it checks the ancestor *after* the merge, not before.
#
# Usage:
#   .ci/merge_to_main.sh --branch build-671 [--remote origin] [--dry-run]
#
# Exit codes: 0 landed and verified · 1 refused or verification failed · 2 usage.

set -euo pipefail

BRANCH=""
REMOTE="origin"
DRY=0
ANCHOR="74e1eff"

while [ $# -gt 0 ]; do
  case "$1" in
    --branch) BRANCH="${2:-}"; shift 2 ;;
    --remote) REMOTE="${2:-}"; shift 2 ;;
    --anchor) ANCHOR="${2:-}"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [ -z "$BRANCH" ]; then
  echo "usage: $0 --branch <build-branch> [--remote origin] [--dry-run]" >&2
  exit 2
fi

git fetch --quiet "$REMOTE" main "$BRANCH"
git rev-parse --verify --quiet "refs/remotes/$REMOTE/main" >/dev/null \
  || { echo "no $REMOTE/main" >&2; exit 1; }

BRANCH_SHA=$(git rev-parse "$REMOTE/$BRANCH")
MAIN_SHA=$(git rev-parse "$REMOTE/main")

echo "branch $BRANCH = $BRANCH_SHA"
echo "main          = $MAIN_SHA"

# 1. The merge has to be a real merge commit. A branch that is merely ahead of main would be
#    fast-forwarded by a plain `git merge`, which produces no merge commit at all.
if git merge-base --is-ancestor "$MAIN_SHA" "$BRANCH_SHA"; then
  echo "main is an ancestor of $BRANCH: a plain merge would fast-forward, so --no-ff is required"
else
  echo "main and $BRANCH have diverged: the merge is already a real merge"
fi

if [ "$DRY" -eq 1 ]; then
  echo "dry run: nothing merged"
  exit 0
fi

git checkout --quiet main
git pull --quiet --ff-only "$REMOTE" main
git merge --no-ff --no-edit "$BRANCH" -m "merge $BRANCH ($BRANCH_SHA) into main --no-ff"

# 2. Prove it was a merge commit, not a fast-forward: the commit has two parents and the
#    branch tip is one of them.
PARENTS=$(git rev-list --parents -n 1 HEAD | wc -w)
if [ "$PARENTS" -lt 3 ]; then
  echo "REFUSING: HEAD has no second parent, so this was not a --no-ff merge" >&2
  exit 1
fi
if [ "$(git rev-parse HEAD^2)" != "$BRANCH_SHA" ]; then
  echo "REFUSING: the second parent of HEAD is not $BRANCH_SHA" >&2
  exit 1
fi
echo "merge commit has two parents; second parent is $BRANCH_SHA"

git push --quiet "$REMOTE" main

# 3. The rule, checked on what was actually pushed, not on the local commit.
git fetch --quiet "$REMOTE" main
if git merge-base --is-ancestor "$ANCHOR" "$REMOTE/main"; then
  echo "git merge-base --is-ancestor $ANCHOR $REMOTE/main = yes"
else
  echo "REFUSING: $ANCHOR is not an ancestor of $REMOTE/main after the merge" >&2
  exit 1
fi

echo "landed: $(git rev-parse "$REMOTE/main")"
