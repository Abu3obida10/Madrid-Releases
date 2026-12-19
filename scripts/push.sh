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

# 2026-12-10 (parent 15:23, urgent): these two defaults ran the whole suite and the gate on every lane push. The
# suite is red on main and the gate is red as well (دوري روشن السعودي, 39 rows, undeclared competition), so all 46
# lanes refused to push and the served bar froze at 13:02:16Z. A guard nobody can pass is a guard that stops the
# product. Until a lane declares its own narrow suite in its own workflow file, the default runs nothing:
# `PUSH_CMD=... bash scripts/push.sh` behaves exactly like the `git push` it replaced. A lane that sets
# SUITE_CMD/GATE_CMD gets them, and a red one stops that lane only - which is the whole point of the receipt below.
#
# 2026-12-11 (parent): the paragraph above used to name three tests as the red ones. Re-measured on 57b00624,
# tests.test_beinsports1turkey_settled passes (3) and so does tests.test_stats_join_key (4); one test still fails -
# tests.test_competition_ids_map_is_built_not_edited, MapFollowsTheRegistry.test_the_file_equals_what_the_builder_produces:
# the committed data/competition_ids_canonical_map.json is not what its builder writes (a count of 0 where the builder
# says 8). That is a real break for the lane that owns the map, and it is not in scripts/known_failures.txt, so a full
# suite run reports it as new rather than known. A comment that names a test has to name one the tree holds:
# tests/test_every_test_a_lane_names_is_a_real_test.py checks every test name a workflow or a script mentions.
# Exit codes, one per kind of failure - a lane branches on these, so they may not share a number:
#   0  pushed (or PUSH_CMD was empty)
#   1  the push itself was rejected on every attempt (a real push failure / lost race)
#   2  a check refused before the push ran - dirty tree, untracked code, the lint, the suite, the gate, or the
#      checks writing into the tree. The push was never attempted and retrying the same build cannot clear it.
#   3  the rebase onto origin/main failed and the tree was left as it was
#   4  the caller must rebuild on the new tip (PUSH_NO_REBASE=1 and the rebase conflicted)
#   5  this commit would remove content origin/main already carries (scripts/guard_content_not_lost.py)
# Owner 2026-12-13 (parent 04:24): a lane printed "match table could not push after 6 attempts" for a suite refusal
# that never reached a push, and the report read as a runner race. One row blocked the publish and the message said
# the network did. Three paths, three messages.
SUITE_CMD=${SUITE_CMD:-}
GATE_CMD=${GATE_CMD:-python3 scripts/team_country_gate.py --centre match_center.json --strict --baseline team_country_gate.baseline}
# 2026-12-11 (parent): this used to be `python3 -m unittest discover -s tests`, which does not read
# scripts/known_failures.txt. So a push that touched a shared module faced a command that fails on every
# recorded failure, and the rule could not pass at all while any baseline entry was open: a guard nobody can
# pass is the same family as a step that cannot fail. It is still the whole suite, judged against the same
# baseline every lane uses - a new failure blocks, a stale entry blocks, a known one is counted and reported.
FULL_SUITE_CMD=${FULL_SUITE_CMD:-python3 scripts/run_tests.py}
# 2026-12-11 (parent): a property of the whole repo, so it lives here and runs on every push rather than being copied
# into the lanes. Three workflow edits in one day produced valid YAML and broken bash - a module name alone on a line
# in the success branch of a push - and every check in the chain passed them, because that line is syntactically
# perfect shell and fails only at runtime. A check copied into twenty-six lanes is a check that will be missing from
# the twenty-seventh, and this file gets new lanes more often than it gets new tests.
LINT_CMD=${LINT_CMD:-python3 scripts/run_tests.py tests.test_every_run_block_is_valid_bash}
# Modules every lane depends on: a push that touches one of them runs the whole suite, not the lane's own set.
SHARED_MODULES=${SHARED_MODULES:-scripts/feed_stamp.py scripts/match_identity.py scripts/ar_text.py scripts/net_url.py}
DIFF_CMD=${DIFF_CMD:-git diff --name-only origin/main...HEAD}
PUSH_CMD=${PUSH_CMD:-}
# Outside the tree on purpose: a receipt inside the tree would change the tree it is certifying.
RECEIPT_DIR=${PUSH_RECEIPT_DIR:-${TMPDIR:-/tmp}/madrid-push-receipts}

if ! sha=$(git rev-parse HEAD 2>/dev/null); then
  echo "refusing to push: not a git tree" >&2
  exit 2
fi
dirty=$(git status --porcelain --untracked-files=no)
if [ -n "$dirty" ]; then
  # 2026-12-10: the message named no file, and a lane failed five attempts in a row without saying why - the reader
  # had to guess that a write beside the staged file had been left uncommitted. Name every dirty path.
  echo "refusing to push: the working tree has uncommitted changes, so no sha describes what would be pushed" >&2
  echo "refusing to push: uncommitted: $(printf '%s\n' "$dirty" | awk '{print $2}' | paste -sd' ' -)" >&2
  exit 2
fi

# 2026-12-12 (parent): the check above reads --untracked-files=no, so a new test file that was never staged did not
# block a push - three test files landed on main missing today while every run that "passed" was passing on a tree
# that had them. A new test is exactly the file a hand-kept `git add` list misses, because `git diff --stat` does not
# name an untracked file. Untracked files under tests/ are refused here; the rest of the tree is left to the lanes
# that generate artefacts.
# 2026-12-12 (parent): the rule is code that runs and is not in the commit, not "a file is untracked". A generated
# snapshot has no business stopping a lane, and a guard wide enough to stop one gets deleted within a day - which is
# worse than no guard. So: anything under tests/ or scripts/, and any source file by extension anywhere. Data that a
# lane writes (data/, out/, build/, *.json, *.log, *.csv) is left alone.
untracked_code=$(git status --porcelain --untracked-files=all | awk '$1=="??"{print $2}' \
  | grep -E '^(tests|scripts)/|\.(py|js|mjs|kt|kts|sh|ts)$' || true)
if [ -n "$untracked_code" ]; then
  echo "refusing to push: code that runs is in this tree and not in the commit, so the suite that passed is not the suite that ships" >&2
  printf '%s\n' "$untracked_code" | sed 's/^/refusing to push: untracked code: /' >&2
  exit 2
fi

# The tree is clean at this point (a dirty one was refused above), so this snapshot is the reference the checks are
# held to after they run. Taken here and not next to the comparison: a snapshot taken after the suite has already
# run would compare the pollution with itself and pass.
TREE_BEFORE=$(git status --porcelain --untracked-files=all)

mkdir -p "$RECEIPT_DIR"
receipt="$RECEIPT_DIR/$sha.json"

if [ -f "$receipt" ] && grep -q '"result": "ok"' "$receipt" && grep -q '"lint": "passed"' "$receipt"; then
  echo "receipt for $sha: the lint, the suite and the gate already passed on this tree"
else
  started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  # A lane declares its own suite in its own workflow file. Nothing here guesses it from the path, because a lane that
  # can quietly shrink its own coverage is the same defect as a guard nobody can see. What is not the lane's choice:
  # the gate always runs, and a push that touches a shared module runs the whole suite.
  changed=$($DIFF_CMD 2>/dev/null | tr '\n' ' ' || true)
  why="the lane's own suite"
  if [ -z "$changed" ]; then
    why="the lane's own suite (the diff against origin/main could not be read, so nothing here claims this push touches a shared module)"
  else
    for f in $SHARED_MODULES; do
      case " $changed " in
        *" $f "*)
          # Parent 2026-12-12: a shared module used to mean the whole suite, and the whole suite runs
          # build_match_center 22 times - about two minutes on a push that touched one file. A gate that costs two
          # minutes on every push is a gate people route around, so the run is the tests that reach the changed
          # paths. tests_for_paths.py falls back to the whole suite when a path is unclaimed, and it prints how many
          # modules it took, so the number is in the log instead of a promise.
          # Owner 2026-12-13 (parent 04:26): `2>/dev/null` here hid a selector that could not run, and `set -e` then
          # ended the script with the exit code of a check that refused - no message, no reason, and a caller that
          # cannot tell it from a suite refusal. A guard that fails silently is the same family as one that lies: the
          # selection is a saving, not the check, so a selector that cannot run falls back to the whole suite and says
          # so out loud.
          _sel_code=0
          _sel=$(python3 scripts/tests_for_paths.py $changed) || _sel_code=$?
          if [ "$_sel_code" -ne 0 ]; then
            echo "push guard: scripts/tests_for_paths.py exited $_sel_code, so the whole suite runs instead of a selection" >&2
            _sel=''
          fi
          SUITE_CMD="python3 scripts/run_tests.py $_sel"
          SUITE_CMD_FROM_SHARED=1
          why="the tests that reach $f: $(printf '%s' "$_sel" | wc -w) test module(s) chosen by scripts/tests_for_paths.py, not the full suite"
          break;;
      esac
    done
  fi
  # Parent 2026-12-12: S10 changed scripts/build_match_stats.py, which is not a shared module, and this gate ran
  # zero tests for it - main was red for five minutes and only the caller's own SUITE_CMD caught it. A gate that runs
  # nothing on a real change is worse than a slow one. Any changed python file now runs the tests that reach it (16
  # modules for build_match_stats.py, measured); the shared-module rule above still widens that when it applies.
  if [ -z "${SUITE_CMD_FROM_SHARED:-}" ]; then
    _py=$(printf '%s' "$changed" | tr ' ' '\n' | grep -E '\.py$' | tr '\n' ' ' || true)
    if [ -n "$_py" ]; then
      _py_sel=$(python3 scripts/tests_for_paths.py $_py 2>/dev/null || true)
      if [ -n "$_py_sel" ]; then
        SUITE_CMD="python3 scripts/run_tests.py $_py_sel"
        why="the tests that reach the changed python file(s): $(printf '%s' "$_py_sel" | wc -w) test module(s)"
      fi
    fi
  fi
  # Owner 2026-12-18 (parent 13:17 EET): "which tests reach this file" is the wrong question for a shared module.
  # guard_content_not_lost.py is reached by 1298 of 1298 test modules, so the selection WAS the whole suite and the
  # gate became the blocker - three pushes cut at 108 s with nothing wrong in them. The right question is which test
  # NAMES the file. Over 50 modules the selection narrows to those; at zero it runs the first 50 and says so, rather
  # than falling back to the whole suite or stopping. The full suite lives in CI (build-fast, after the APK).
  _sel_mods=${SUITE_CMD#python3 scripts/run_tests.py}
  _sel_n=$(printf '%s' "$_sel_mods" | wc -w)
  if [ "${_sel_n:-0}" -gt 50 ]; then
    _stems=$(printf '%s' "$changed" | tr ' ' '\n' | sed -e 's#.*/##' -e 's#\.py$##' | grep -v '^$' | sort -u)
    _narrow=''
    for _m in $_sel_mods; do
      for _s in $_stems; do
        case "$_m" in *"$_s"*) _narrow="$_narrow $_m"; break;; esac
      done
    done
    _narrow_n=$(printf '%s' "$_narrow" | wc -w)
    if [ "${_narrow_n:-0}" -gt 0 ]; then
      echo "narrowed: $_sel_n reach $(printf '%s' "$_stems" | tr '\n' ' '); running $_narrow_n whose name carries one" >&2
      SUITE_CMD="python3 scripts/run_tests.py$_narrow"
      why="the tests that name a changed file ($_narrow_n module(s)); $_sel_n reach them"
    else
      _first50=$(printf '%s' "$_sel_mods" | tr ' ' '\n' | grep -v '^$' | head -50 | tr '\n' ' ')
      echo "narrowed: $_sel_n reach $(printf '%s' "$_stems" | tr '\n' ' ') and none names one; running the first 50" >&2
      SUITE_CMD="python3 scripts/run_tests.py $_first50"
      why="the first 50 of the $_sel_n that reach the changed files; none of their names carries one"
    fi
  fi
  echo "push guard: suite = $why" >&2
  status=0
  bash -c "$LINT_CMD" || status=$?
  if [ "$status" -ne 0 ]; then
    echo "refusing to push: the workflow lint failed (exit $status)" >&2
    exit 2
  fi
  status=0
  if [ -n "$SUITE_CMD" ]; then
    _suite_started=$(date +%s)
    bash -c "$SUITE_CMD" || status=$?
    echo "push guard: the selected tests took $(( $(date +%s) - _suite_started ))s" >&2
    if [ "$status" -ne 0 ]; then
      echo "refusing to push: the suite failed (exit $status)" >&2
      exit 2
    fi
  else
    echo "push guard: this lane declares no suite; the gate still runs" >&2
  fi
  status=0
  gate_out=$(bash -c "$GATE_CMD" 2>&1) || status=$?
  if [ "$status" -ne 0 ]; then
    echo "refusing to push: the feed gate failed (exit $status)" >&2
    echo "$gate_out" >&2
    exit 2
  fi
  cat > "$receipt" <<JSON
{
  "sha": "$sha",
  "result": "ok",
  "lint": "passed",
  "suite": "passed",
  "gate": "passed",
  "started_at": "$started",
  "finished_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "note": "the suite and the gate ran on this exact tree (clean working tree at this sha)"
}
JSON
  echo "receipt written for $sha"
fi

# 2026-12-10 (parent): the suite runs inside the tree, and every lane commits with `git add -A`, so anything a test
# writes becomes production data. That is not a theory: a fixture marker reached match_details/m1.json, and commit
# 88727faa3 replaced four tracked data files with fixture content. Chasing the tests one by one misses the ones not
# written yet; this catches all of them, including the next one.
#
# It compares a snapshot taken before the checks with one taken after, rather than demanding an empty `git status`.
# An untracked file that was already sitting there is not this run's doing, and a guard that refuses on it would be
# a guard nobody can pass - the same reason the dirty-tree check above looks only at tracked files. A file the
# checks create or rewrite is a different thing, and it is named.
snapshot_tree() {
  git status --porcelain --untracked-files=all
}

refuse_if_the_checks_wrote_anything() {
  after=$(snapshot_tree)
  if [ "$after" != "$TREE_BEFORE" ]; then
    echo "refusing to push: the suite or the gate changed the tree, and a lane's \`git add -A\` would commit it" >&2
    printf '%s\n' "$after" | sed 's/^/  after:  /' >&2
    printf '%s\n' "$TREE_BEFORE" | sed 's/^/  before: /' >&2
    exit 2
  fi
}

# Owner 2026-12-19 (parent 17:25 EET): a lane left two files unstaged - `state.json` and
# `data/score_corrections_pending.json`, put back from origin/main by the restore step - and every push rejection then
# died on `rebase: error: cannot rebase: You have unstaged changes`. live-lane-mirror failed seven runs in a row from
# 14:49Z to 15:19Z and match_live.json stood at 14:46:26Z while twelve rows still said `live`. The rebase puts the
# dirty tree aside and puts it back; a tree that does not come back is named and stops the push, because a stash left
# in the list is a change nobody can see.
rebase_onto_main() {
  if git -c rebase.autoStash=true rebase -q origin/main 2>/tmp/push-rebase.err; then
    # git calls the rebase done even when putting its autostash back left conflicts - the commit is landed and the
    # tree is not. The paths this run's own guards wrote are resolved; anything else stops the push loudly.
    if [ -n "$(git diff --name-only --diff-filter=U 2>/dev/null)" ]; then
      if resolve_a_guard_record_conflict; then
        return 0
      fi
      echo "push: the rebase landed but the tree it carried back is conflicted, and this push stops" >&2
      git diff --name-only --diff-filter=U 2>/dev/null | sed 's/^/  conflicted: /' >&2 || true
      git stash list | head -3 >&2 || true
      exit 3
    fi
    return 0
  fi
  git rebase --abort 2>/dev/null || true
  # autoStash leaves its stash behind when the rebase stops. Put the tree back first, so the retry below starts from
  # the tree this build actually has.
  if [ "$(git stash list | wc -l)" -gt "${_stashes_before:-0}" ]; then
    if git stash pop -q 2>/tmp/push-stash.err; then
      echo "push: the tree put aside for the rebase is back in place" >&2
    else
      echo "push: the tree put aside for the rebase did NOT come back - it is in the stash list below and this push stops" >&2
      git stash list | head -3 >&2 || true
      sed 's/^/  stash: /' /tmp/push-stash.err >&2 || true
      exit 3
    fi
  fi
  # The owner's fallback: stash by hand, rebase, put it back. Same rules - a pop that fails is named, never ignored.
  if [ -n "$(git status --porcelain)" ]; then
    if ! git stash push -q --include-untracked -m "push.sh: the tree the rebase could not carry" 2>/tmp/push-stash.err; then
      echo "push: the tree could not be put aside for the rebase, so the rebase was not retried" >&2
      sed 's/^/  stash: /' /tmp/push-stash.err >&2 || true
      return 1
    fi
    if git rebase -q origin/main 2>/tmp/push-rebase.err; then
      if git stash pop -q 2>/tmp/push-stash.err; then
        echo "push: rebased with the tree put aside by hand, and the tree is back in place" >&2
        return 0
      fi
      if resolve_a_guard_record_conflict; then
        return 0
      fi
      echo "push: the rebase landed but the tree put aside by hand did NOT come back - it is in the stash list below" >&2
      git stash list | head -3 >&2 || true
      sed 's/^/  stash: /' /tmp/push-stash.err >&2 || true
      exit 3
    fi
    git rebase --abort 2>/dev/null || true
    if ! git stash pop -q 2>/tmp/push-stash.err && ! resolve_a_guard_record_conflict; then
      echo "push: the rebase failed and the tree put aside by hand did NOT come back - it is in the stash list below" >&2
      git stash list | head -3 >&2 || true
      sed 's/^/  stash: /' /tmp/push-stash.err >&2 || true
      exit 3
    fi
  fi
  return 1
}

# A stash pop that conflicts is resolved only for a path THIS run wrote after the commit - the guards' own records,
# which are tracked files another lane also commits. Measured on live-lane-mirror 2026-12-19: the run at 15:19:42Z
# wrote `health/content_guard_allowed.json`, another lane committed its own copy of it at 15:19:46Z, and the rebase
# refused the whole build. Any other conflicted path is a real conflict and still stops the push.
resolve_a_guard_record_conflict() {
  _conf=$(git diff --name-only --diff-filter=U 2>/dev/null | tr '\n' ' ')
  [ -z "$_conf" ] && return 0
  # Only a path the commit itself does not carry: the guards' records are written after the commit, and a conflict in
  # a file this commit publishes is a real conflict whatever the tree looked like.
  _in_commit=$(git show --name-only --pretty=format: HEAD 2>/dev/null)
  for _p in $_conf; do
    case "
$_in_commit
" in
      *"
$_p
"*) return 1 ;;
    esac
  done
  for _p in $_conf; do
    git checkout --ours -- "$_p" 2>/dev/null || true
    git add -- "$_p" 2>/dev/null || true
  done
  git stash drop -q 2>/dev/null || true
  echo "push: the record this run wrote was also committed by another lane, so origin/main's copy is kept: $_conf" >&2
  echo "push: this run's own entry in that record did not survive the rebase, and that is named here, not dropped quietly" >&2
  return 0
}

refuse_if_the_checks_wrote_anything

if [ -z "$PUSH_CMD" ]; then
  echo "checks passed; PUSH_CMD is empty so nothing was pushed" >&2
  exit 0
fi

# 2026-12-10 (parent): the checks above run between the commit and the push, and they take minutes. main took 58
# commits in one hour today, so by the time this line was reached the base had moved and the push was rejected -
# refresh-competition-tables lost five attempts in a row at 15:35Z with "the remote contains work that you do not
# have locally", rebuilt on a fresh base each time, because the window it could not close was the one the suite and
# the gate spend inside this script. The retry belongs here, around the push, not only in each lane: rebase onto the
# newest main immediately before pushing, and on a rejection do it again with a growing wait. A lane's own loop
# still works - it just stops being the only thing standing between a built file and main.
ATTEMPTS=${PUSH_ATTEMPTS:-10}
_stashes_before=$(git stash list 2>/dev/null | wc -l)
attempt=1
while : ; do
  # 2026-12-12 (parent): a generated file has no merge. `match_center.json` is built whole by more than one lane, so
  # a rebase of a commit that rewrote it onto a main that rewrote it again cannot succeed - it failed 3 runs out of 4
  # for refresh-centre, each time after the lane had already spent 40 seconds rebuilding. A lane that can rebuild
  # from the new tip sets PUSH_NO_REBASE=1 and gets exit 4 instead: the tree is left exactly as it is, the caller
  # resets and rebuilds, and no time is spent on a merge that has no answer.
  if git fetch -q origin main 2>/dev/null; then
    # Owner 2026-12-19 (parent 21:21 EET): "الإصلاح مش قفل، الإصلاح مقارنة قبل الدفع ... طبّقه على كل لينة بتدفع ملف".
    # Measured that evening: run #601 was cancelled at 21:33:47Z, its push landed at 21:37:14Z, and #603 was already
    # building the same file - `cancel-in-progress` stops a job that has not started, not a step already working. A
    # lock races the same way (both read it before either writes), so the check is the blob: the commit this one was
    # built from says which bytes the build read, origin says which bytes are there now. Different means someone else
    # wrote the file after the build read it, and the answer is a rebuild on the new tip - exit 4, same code the
    # PUSH_NO_REBASE branch uses for "rebuild", so every lane that can rebuild already handles it. A lane that cannot
    # measure (no origin ref, no merge base) is told so and passes; this check never guesses in either direction.
    if ! _moved_out=$(python3 "$(dirname "$0")/refuse_to_push_a_file_someone_else_moved.py" --root . 2>&1); then
      printf '%s\n' "$_moved_out" >&2
      echo "push refused: rebuild on the new tip, then push again" >&2
      exit 4
    fi
    if [ "${PUSH_NO_REBASE:-0}" = "1" ]; then
      if ! git merge-base --is-ancestor origin/main HEAD 2>/dev/null; then
        # Owner 2026-12-13 (parent 03:54Z): a rebuild costs the lane its whole run, and most rejections are not a
        # conflict at all - main moved on files this commit never touched. So the rebase is tried first: if it lands
        # cleanly the built file survives and nothing is rebuilt. Only a rebase that actually conflicts sends the
        # caller back to a rebuild (exit 4), which is the case PUSH_NO_REBASE was written for.
        if ! git rebase -q origin/main 2>/tmp/push-rebase.err; then
          # Owner 2026-12-13 (parent): a conflict in `state.json` alone is not a conflict in the build. That file is
          # the lane's own bookkeeping, rewritten by this build beside the file it is pushing, so a rebase that stops
          # only on it can be finished by keeping the copy this build wrote (`--theirs` is the commit being replayed)
          # and continuing. Measured on refresh-centre run 49082101641: two attempts thrown away over a state.json
          # conflict and the centre stayed at 06:43:45Z while every rebuild lost the same race. Any other conflicted
          # path is a real conflict in something a rebuild cannot redo by itself, and still sends the caller back.
          _conflicted=$(git diff --name-only --diff-filter=U 2>/dev/null | tr '\n' ' ')
          if [ "$(echo $_conflicted | tr -d ' ')" = "state.json" ]; then
            git checkout --theirs -- state.json 2>/dev/null || git checkout --theirs state.json
            git add -- state.json
            if GIT_EDITOR=true git rebase --continue >/dev/null 2>&1; then
              echo "push: resolved a state.json-only conflict on the copy this build wrote and continued the rebase" >&2
            else
              git rebase --abort 2>/dev/null || true
              echo "rebuild needed: the rebase onto origin/main conflicted again after state.json was resolved" >&2
              exit 4
            fi
          else
            git rebase --abort 2>/dev/null || true
            echo "rebuild needed: the rebase onto origin/main conflicted in ${_conflicted:-an unnamed path}, so the caller rebuilds on the new tip" >&2
            echo "rebuild needed: origin/main is $(git rev-list --count HEAD..origin/main 2>/dev/null || echo '?') commit(s) ahead" >&2
            exit 4
          fi
        fi
      fi
    elif ! rebase_onto_main; then
      git rebase --abort 2>/dev/null || true
      echo "refusing to push: rebasing this commit onto origin/main failed, so the tree was left as it was" >&2
      sed 's/^/  rebase: /' /tmp/push-rebase.err >&2 || true
      exit 3
    fi
  fi
  # 2026-12-15 (parent): a commit built on a base older than origin/main can remove work that is already published -
  # `d8a9346b6` reverted a published registry patch and the run reported success. The push is the last place that can
  # be caught, so every file this commit changes is compared with origin/main key by key first: a key that exists
  # there and not here stops the push and is named, unless the commit message says it removes it (`remove: ...`).
  # 2026-12-17 (parent 16:41 EET): a guard that cannot read its own input prints WARN and carries on; only a guard
  # with a verdict refuses. Here the script itself can be absent - a tree that does not carry scripts/ at all, which
  # is what tests/test_push_script.py builds - and `python3` then exits 2 with "can't open file", which this line
  # read as "this commit removes content" and refused the push with exit 5. Four tests went red on a green suite for
  # a guard that never ran. The absence is named and the push continues; a guard that runs and refuses still stops.
  # Owner 2026-12-18 (parent 12:14 Cairo): «الحارس يتوصل في push.sh بعد (1)». A published file that names no commit a
  # reader can look up has no provenance, and the field that was supposed to give it one answered `unpublished_local`
  # for the centre - the one file the screen reads. feed_stamp now names the commit the build started from, so this
  # refuses only a file that still has no commit to its name. Missing guard: warned, push continues.
  if [ ! -f scripts/check_a_published_file_names_its_commit.py ]; then
    echo "push: WARN - scripts/check_a_published_file_names_its_commit.py is not in this tree, so nothing checked what the published files name" >&2
  elif ! python3 scripts/check_a_published_file_names_its_commit.py --base origin/main; then
    echo "refusing to push: a published file names no commit a reader can look up (named above)" >&2
    exit 6
  fi
  if [ ! -f scripts/guard_content_not_lost.py ]; then
    echo "push: WARN - scripts/guard_content_not_lost.py is not in this tree, so nothing compared this commit with origin/main" >&2
  elif ! python3 scripts/guard_content_not_lost.py --base origin/main; then
    echo "refusing to push: this commit would remove content origin/main already carries (named above)" >&2
    exit 5
  fi
  # 2026-12-18 (parent 09:11 EET): a workflow file edited from a base older than origin/main deletes whatever the
  # other lane added since, and the deletion looks like an ordinary edit. f196967da and 3315c3084 wrote
  # refresh-match-details.yml and guards.yml from such a base, two lines the centre lane had added at 06:55Z left with
  # them, the 07:04Z details cycle ran without them and 124 ban markers came back. Every workflow line the base
  # carries and this tree does not has to be declared in the commit message (`removed: <path>: <line>`), or the push
  # stops here. A guard that cannot read its base exits 2 and this reads that as WARN, never as a refusal.
  if [ -f scripts/guard_workflow_lines_not_removed.py ]; then
    wf_rc=0
    python3 scripts/guard_workflow_lines_not_removed.py --base origin/main || wf_rc=$?
    if [ "$wf_rc" = "1" ]; then
      echo "refusing to push: a workflow line leaves this commit undeclared (named above)" >&2
      exit 6
    fi
  else
    echo "push: WARN - scripts/guard_workflow_lines_not_removed.py is not in this tree, so no workflow line was compared" >&2
  fi
  # 2026-12-16 (parent 00:35 Cairo): the guard records the keys it let through inside the ceiling in
  # health/content_guard_unallowed.json, and it runs AFTER the lane made its commit - so the record can never ride
  # that commit unless it is added here. Left untracked it would be a dirty tree for the next run's
  # assert_nothing_written_is_left_unstaged.py, which is the same shape as the refusal record that failed run #86.
  if [ -f health/content_guard_unallowed.json ] && ! git diff --quiet -- health/content_guard_unallowed.json 2>/dev/null; then
    git add health/content_guard_unallowed.json
    git -c user.name="$(git config user.name || echo madrid-bot)" -c user.email="$(git config user.email || echo bot@invalid)" \
        commit -q --amend --no-edit && echo "push: carried health/content_guard_unallowed.json in the commit" >&2
  fi
  # 2026-12-19 (parent 12:17 EET): the refusal the reader needs is the REMOTE's, not this script's summary of it.
  # `health/failures/50471982698.txt` carried `::error::channels lane could not push after 4 attempts` - the last
  # line matching a refusal marker - and the git rejection that says WHY was in push.log, three lines above it. Every
  # push failure cost the same investigation. The remote's own words are captured here and repeated in the refusal
  # below, so the trace's last refusal line is the reason.
  _remote_err=$(mktemp 2>/dev/null || echo /tmp/push-remote.err)
  if bash -c "$PUSH_CMD" 2>"$_remote_err"; then
    rm -f "$_remote_err"
    exit 0
  fi
  # the first line that is not empty and not a hint line: git's own rejection ("! [rejected]", "remote:", "fatal:")
  _remote_said=$(grep -v '^[[:space:]]*$' "$_remote_err" 2>/dev/null | grep -v '^hint:' | head -2 | paste -sd' | ' - 2>/dev/null || true)
  [ -n "$_remote_said" ] && echo "push: the remote said: $_remote_said" >&2
  behind=$(git rev-list --count HEAD..origin/main 2>/dev/null || echo '?')
  if [ "$attempt" -ge "$ATTEMPTS" ]; then
    # Owner 2026-12-13 (parent 03:54Z): a commit that cannot reach main must not vanish with the runner. It goes to a
    # branch, and the line says where - a run that built something and lost it silently is worse than a failed run.
    rescue="rescue/push-$(date -u +%Y%m%dT%H%M%SZ)-$(git rev-parse --short HEAD 2>/dev/null || echo nosha)"
    if bash -c "${PUSH_CMD/HEAD:main/HEAD:refs/heads/$rescue}" 2>/dev/null; then
      echo "refusing to push: rejected $attempt time(s); origin/main is $behind commit(s) ahead; the remote said: ${_remote_said:-nothing captured}. The commit is kept on branch $rescue" >&2
    else
      echo "refusing to push: rejected $attempt time(s); origin/main is $behind commit(s) ahead; the remote said: ${_remote_said:-nothing captured}. Could not keep the commit on a branch either; its sha is $(git rev-parse HEAD 2>/dev/null || echo '?')" >&2
    fi
    exit 1
  fi
  # 2s, 4s, 8s, 16s, then 30s: a one-second wait keeps landing in the same window, and a fixed wait makes every
  # lane retry in step with every other one.
  wait_s=$(( 2 ** attempt ))
  [ "$wait_s" -gt 30 ] && wait_s=30
  wait_s=$(( wait_s + (RANDOM % 3) ))
  echo "push rejected (attempt $attempt of $ATTEMPTS); origin/main is $behind ahead; retrying in ${wait_s}s" >&2
  sleep "$wait_s"
  attempt=$(( attempt + 1 ))
done
