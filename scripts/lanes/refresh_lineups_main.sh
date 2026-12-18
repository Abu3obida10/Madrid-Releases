set -euo pipefail
trap 'rc=$?; echo "::error::line $LINENO exited $rc"; exit $rc' ERR
# 2026-12-09: one place decides whether the index is rebuilt for the window or for every day
# the centre carries, so the main build and the retry base can never disagree about it.
if [ "${FULL_INPUT:-false}" = "true" ]; then IDX="--full"; else IDX="--window 2"; fi
git config user.name "madrid-lineups-bot"
git config user.email "madrid-lineups-bot@users.noreply.github.com"
# 2026-12-07: the first attempt used to build on the checkout from job start, which can be
# many minutes old by the time this step runs, and every retry then reset to FETCH_HEAD. Start from
# origin's head so the index and the shards are built on the base we are actually pushing onto.
git fetch -q origin main
git reset -q --hard FETCH_HEAD
# 2026-12-09: the team blocks had no runner at all. This lane is the only workflow that
# runs build_match_details.py and it passes --skip-teams, so the blocks were last rebuilt on 2026-12-06 by
# hand and every fix in that writer froze the moment it was pushed - the same shape as a published file with
# no writer. Once a day is enough: 410 pages, about 75 seconds, one read per team. It runs after the reset
# and before make_state, so state.json's "teams" entry describes the index this run publishes.
# 2026-12-11 (parent): the gate reads the READ CLOCK, not the write stamp. `updated_at` moves only when the
# index's body moves, and a rebuild that reads the same 410 pages writes the same document - so the age this
# gate measured was the age of the last real change, not the age of the last read, and it fired on every
# run. `last_read_at` is written below by the run that read them, and the write stamp keeps its meaning.
TEAMS_AGE=$(python3 -c "import json,datetime as dt; d=json.load(open('team_blocks_index.json')) or {}; s=d.get('last_read_at') or d.get('updated_at') or ''; a=dt.datetime.now(dt.timezone.utc)-dt.datetime.strptime(s,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc); print(int(a.total_seconds()))" 2>/dev/null || echo 999999)
if [ "${TEAMS_AGE:-999999}" -gt 86400 ]; then
  echo "team blocks are ${TEAMS_AGE}s old: rebuilding"
  python3 scripts/build_match_details.py --teams-only --write
  # the builder also rewrites lineups_index.json, which this lane owns and rebuilds below from its own
  # window: a team rebuild is not a reason to publish an index built from no lineups at all
  git checkout -- lineups_index.json
  # The run that read the pages writes the read clock. `updated_at` is the write stamp and a rebuild that
  # found the same pages must leave it alone; this is the field that says the lane looked, so the next run
  # can tell a quiet day from a stopped lane. stamp_only_files.py keeps a file whose only change is this
  # one, because feed_stamp.body() leaves the read clock in the body.
  python3 scripts/write_read_clock.py team_blocks_index.json
fi
# The read is the only part that needs the network and the only expensive part: do it once, keep what it
# wrote, and put those files back on the new base if the push is rejected. No generated file is merged.
while read -r key; do
  [ -n "$key" ] || continue
  python3 scripts/build_match_details.py --write --only-match "$key" --skip-teams
done < /tmp/near.txt
# The predicted-XI source the shards read. Rebuilt here, before the index and the shards, so a shard
# never carries yesterday's XIs. 2026-12-07: until now nothing in the repo wrote this file, so the
# shards published `unavailable` for most fixtures.
# 2026-12-10 01:40 Cairo: `--days 2` covered today and tomorrow only, so the third day of
# a 72-hour window was never in the file at all - measured on 2026-12-09T23:39Z, 35 of the 88 fixtures in
# the next 72 hours were on 2026-12-12 and not one of them had a row. Three days is the window the brief
# asks for, and the page cap below still bounds the cost of a cycle.
# 2026-12-10 (parent): a sheet that arrives from a Latin source published the source's own transliteration
# as the Arabic name (44 players). The Arabic name is copied from 365 for the same athlete, joined by his
# 365 id; this writes that link for the players it does not hold yet, before the builder reads it. A player
# 365 cannot settle by id stays Latin, which is the answer the parent asked for over an invented name.
python3 scripts/player_id_365.py --build --write || echo 'player_id_365: the crosswalk was not refreshed this run'
# 2026-12-13 (parent): the window was three days ahead, so the file carried 79 fixtures while the
# centre held 172 inside seven. `--limit 200` was not the binding cap at 86 rows, and is raised to
# 400 so the wider window does not meet a ceiling nobody can see. If the cycle runs past its 45
# minutes because of the extra reads, the window goes back to five days.
python3 scripts/build_expected_lineups.py --days 7 --limit 400 --out expected_lineups.json | tee /tmp/lineups_build.log
# 2026-12-18 (parent 18:37 Cairo): "708 من 1008 جهة بترسم ملعب غلط - الإحداثيات 0..1 والمحورين مقلوبين." The
# conversion lives in pitch_coords.normalise and every writer calls it, but a shard is written once and read for ever,
# so the 700 sides written before it kept their unit square. This rewrites them from their own structure - which axis
# carries the formation's rows decides the transpose - and is a no-op on every shard already on the card's pitch.
# Measured on the tree of 2026-12-18: converted 699 sides in 350 files, and the guard went from failing 708 to 10.
python3 scripts/normalise_shard_coordinates.py --write | tee /tmp/coords_normalise.log
# 2026-12-13 (parent): the predicted XI is built beside this lane and read by nobody - the screen
# reads expected_lineups.json only. The merge runs after the builder, in the same cycle, because
# predicted_lineups_history.json is generated here and is not a committed file.
python3 scripts/merge_predicted_lineups.py --write
# 2026-12-10 04:34 Cairo: the resolver tries the exact ys->365 id pair first, so the
# crosswalk decides how often the exact rule can fire. Until this line nothing measured it: every row
# with a game id said `carried_from_previous_build`, which is how the id arrived, not how the fixture was
# resolved. This writes the gap - which side of which fixture has no pair, and which club it is - beside
# the file that depends on it, so the pairs can be added once instead of being rediscovered per match.
python3 scripts/crosswalk_gap_report.py --days 3 --write
# 2026-12-08: a confirmed sheet reached expected_lineups.json and stopped there - the two
# writers of lineups/ needed a FotMob match id (one of today's thirty-six fixtures had one) or a
# hand-committed export (generated before the elevens were announced). This writes the announced sides
# from the file the line above just built, so a sheet that is read is a sheet that is served.
python3 scripts/write_confirmed_lineups.py --write
# 2026-12-07: the export is produced by the lineups lane and reaches this repo only when it
# is committed by hand as data/expected_lineups_export.json. Merge it when it is present, immediately before
# the index rebuild; skip silently when it is not, because a fire without a fresh export must neither fail
# nor merge a stale one. The merge stamps the export's own generated time and what it touched.
if [ -f data/expected_lineups_export.json ]; then
  python3 scripts/merge_lineups_export.py --export data/expected_lineups_export.json --write
fi
# Owner 2026-12-16 (parent 18:49 Cairo): "حارس يمنع رجوعهم". The restatement above rewrites a row whose
# state or sentence does not match what it carries; this refuses the build if any row still disagrees, and
# names each one by key. Measured on the published file of 16:44:45Z: six rows, five of them saying
# «التشكيلة لسه ما نزلتش» while carrying eleven starters on one side.
python3 scripts/guard_a_row_says_what_it_carries.py --file expected_lineups.json
# The build above is committed only when it carries at least as many XIs as the file on main in the
# window (scripts/guard_expected_lineups.py). A refused build leaves the published file in place, so the
# shards below read a good file and the run stays green. It is not in KEEP: this run's own accepted copy
# is held apart and put back on a retry, never a copy from an older base.
git show HEAD:expected_lineups.json > /tmp/expected_published.json 2>/dev/null || echo '{}' > /tmp/expected_published.json
# 2026-12-10: the build can only write a row for a fixture match_center.json carries, and the centre is
# another lane's file - so the guard reads it, and reads yesterday's copy of it from HEAD, to tell a row the
# build lost from a fixture that left the universe and from the centre itself losing fixtures.
git show HEAD:match_center.json > /tmp/centre_prev.json 2>/dev/null || echo '{}' > /tmp/centre_prev.json
rm -f /tmp/expected_ok.json /tmp/expected_refused.json
GUARD_REFUSED=0
if python3 scripts/guard_expected_lineups.py --built expected_lineups.json --published /tmp/expected_published.json --centre match_center.json --centre-prev /tmp/centre_prev.json --record /tmp/guard_record.json; then
  cp expected_lineups.json /tmp/expected_ok.json
  python3 scripts/stamp_build_refusal.py --file expected_lineups.json --record /tmp/guard_record.json
else
  git checkout -q -- expected_lineups.json
  # 2026-12-10: this revert used to be the whole refusal, so twenty-three refusals in six hours
  # left the served file frozen and every run green. The verdict now goes into the file a reader opens,
  # and the run ends red below, because a freeze that looks like a success is how this went unseen.
  GUARD_REFUSED=1
  python3 scripts/stamp_build_refusal.py --file expected_lineups.json --record /tmp/guard_record.json
  cp expected_lineups.json /tmp/expected_refused.json
fi
python3 scripts/index_lineups_window.py --write $IDX

# 2026-12-09: the index stops reading a fixture the moment it leaves the build window,
# so a sheet that lands after the whistle is never seen and a predicted XI is never promoted to the
# announced one. One bounded look at +6h and +24h, recorded on the entry: two reads, not a poll.
# 48h rather than the script default: a fire that misses the +24h look still has the next day to take it
python3 scripts/lineup_post_whistle.py --write --lookback-hours 48
# 2026-12-07: lineups_index.json is deliberately NOT in KEEP. Restoring it after a reset put a
# copy built from an older base back on top of the publisher's commit, which is how this lane replaced
# 486 entries carrying oldest_checked_at with 471 that had none. The index is rebuilt below against the
# base we are actually pushing onto, so it only adds its own entries.
# 2026-12-07: data/fotmob_page_h2h.json is written a few lines above by the details build
# and then thrown away by the reset, and the git add below never staged it, so the match-details
# builder read only match_h2h.json and every page-read h2h block was lost on every cycle. It is a
# build input read from the tree, not a file the app fetches, so it is kept and committed here and
# never published to the worker.
# 2026-12-16 (parent 17:21 Cairo): `data/match_venue_ref.json` is the venue/referee lane's file. This lane
# rebuilds it through build_match_details and used to carry and commit it, which is how a push from here
# removed two keys the venue lane had already published (`counts`, `referee_settled_at_utc`). It is not in
# KEEP and it is not staged: the lane that owns it rebuilds it on its own base.
KEEP="lineups team_blocks data/fotmob_page_h2h.json"
rm -rf /tmp/keep && mkdir -p /tmp/keep
cp --parents -r $KEEP /tmp/keep/
# Owner 2026-12-16 (parent 01:09 Cairo): the carry is taken before the commit here, which is the right
# order - but a carry of zero files was never a refusal, and on the lane it cost a whole build (run
# 49670005072). It is named and it stops the retry here.
carried=$(find /tmp/keep -type f | wc -l)
echo "lineups: carrying $carried file(s) through a retry"
if [ "$carried" -eq 0 ]; then
  echo "::error::lineups: the carry holds no files, so a retry would publish the new tip instead of this build"
  exit 1
fi
# Parent 2026-12-13: ten attempts, not five. This lane builds for minutes while main takes a commit a
# minute, so a lost push is the normal case rather than an accident - and a build that is thrown away five
# times costs more than any red test. The built files are kept in /tmp/keep and put back on the new base
# after every rejection, so an attempt is a re-apply, not a rebuild.
ATTEMPTS=10
for i in $(seq 1 $ATTEMPTS); do
  if [ "$i" -gt 1 ]; then
    sleep $((i*3))
    git fetch -q origin main
    git reset -q --hard FETCH_HEAD
    cp -r /tmp/keep/lineups /tmp/keep/team_blocks /tmp/keep/data . 2>/dev/null || true
    [ -f /tmp/expected_ok.json ] && cp /tmp/expected_ok.json expected_lineups.json
    [ -f /tmp/expected_refused.json ] && cp /tmp/expected_refused.json expected_lineups.json
    # nothing generated is copied back: the index and the shards are rebuilt on this base, so the
    # publisher's entries, its aggregate fields and its checked_at values survive this lane's push
    python3 scripts/index_lineups_window.py --write $IDX

    # the same look on the retry base, so an entry this run wrote is not lost to a reset
    python3 scripts/lineup_post_whistle.py --write --lookback-hours 48
      fi
  # 2026-12-13 (owner): a predicted XI per fixture for the whole feed, computed from the confirmed XIs this
  # run just indexed. It runs on whatever base the loop is on, immediately before make_state counts it, and
  # writes only its own root file. The as-of rule (history strictly before kickoff) makes the output a
  # function of the index alone, and a body that did not move keeps its stamp, so a quiet cycle commits
  # nothing. The merge into expected_lineups.json is the 365 lane's step, not this one's.
  python3 scripts/build_predicted_lineups_history.py
  # 2026-12-13 (parent 11:10): a played fixture with no sheet, or with a sheet whose source the repo may
  # not show, gets one from 365scores. It runs before make_state and the predicted-XI build, so both count
  # the sheet this cycle wrote. It reads nothing when there is nothing missing: the scope is fixtures that
  # have kicked off and have no attributable sheet, so a day with none of those makes zero requests.
  python3 scripts/backfill_played_lineups_365.py --write
  # 2026-12-13 (parent 11:24): every player row that prints an Arabic name says where the spelling came
  # from. Ten refresh-lineups runs refused to push because 436 rows printed an Arabic name and said
  # `name_ar_source: missing`; `player_names_ar.json` records the source of every spelling it holds, so the
  # row can name it, and a spelling the map cannot name stops being printed instead of claiming nothing.
  python3 scripts/label_arabic_name_sources.py --write
  # Satellite verification is published only by match-channels-file.
  git restore --source=HEAD --staged --worktree -- match_satellite_verified.json
  python3 scripts/make_state.py
  python3 scripts/make_state.py --check
  # 2026-12-11 (parent): make_state.py runs derive_match_satellite.py and writes
  # match_satellite_verified.json into the checkout. This list never staged it, so push.sh refused every
  # attempt on a dirty tree - "uncommitted: match_satellite_verified.json" - and expected_lineups.json
  # has not published since 23:23:22Z.
  # 2026-12-16 (parent 17:21 Cairo): "اللينة تبطّل تلمسهم". `data/crosswalk_gaps.json` belongs to the
  # crosswalk lane and `data/match_venue_ref.json` to the venue/referee lane; both are written here as a
  # side effect of builders this lane runs, and both used to be staged and pushed from here. Measured on
  # run 2472: the push was refused with 30 removals in 3 files, 26 of them rows of crosswalk_gaps and 2
  # keys of match_venue_ref - content another lane had published, deleted by this one. A `removed:` line
  # would have made the guard green and the deletion permanent, so the files are restored to the base
  # copy instead and left to their owners.
  git checkout -- data/crosswalk_gaps.json data/match_venue_ref.json 2>/dev/null || true
  # 2026-12-17 (parent 11:28 Cairo): this lane does not own state.json or the satellite files, and it staged them
  # every cycle anyway. The push was then rebased onto a main where another lane had just written them, the rebase
  # conflicted on all three, and the shards never landed: run #2607 at 09:24:16Z, "refusing to push: rebasing this
  # commit onto origin/main failed", with conflicts in health/write_attempts/match_satellite_verified.json,
  # match_satellite_verified.json and state.json - the 16 hours the lineups index stood still.
  #
  # They are put back to origin/main's copy rather than unstaged: an unstaged edit stays in the tree, and the next
  # `git add -A` from anyone picks it up again. Restoring to the base copy leaves the tree clean by construction.
  # The debt this names: state.json needs one owner that refreshes it, and that owner is not this lane.
  for f in state.json match_satellite_verified.json health/write_attempts/match_satellite_verified.json; do
    git checkout origin/main -- "$f" 2>/dev/null || true
  done
  git add lineups lineups_index.json team_blocks team_blocks_index.json data/fotmob_page_h2h.json expected_lineups.json predicted_lineups_history.json state.json data/lineups_no_sheet.json data/lineups_files_manifest.json
  # the gate record is restored before staging: the reset above wiped it, and `git add` on a path that
  # does not exist fails the whole run (exit 128), which is what kept this lane red
  if [ -f /tmp/refresh_lineups_gate.json ]; then
    mkdir -p data/lane_steps && cp -f /tmp/refresh_lineups_gate.json data/lane_steps/refresh_lineups_gate.json
  fi
  git add health/write_attempts
  if [ -e data/lane_steps/refresh_lineups_gate.json ]; then git add data/lane_steps/refresh_lineups_gate.json; fi
  # 2026-12-11: player_id_365.py --build --write writes data/player_ids_365.json and nothing staged it,
  # so the tree was dirty at the commit and push.sh refused every attempt - the same shape as the satellite
  # file above, found by running the lane's own writers one at a time and reading git status after each.
  if [ -e data/player_ids_365.json ]; then git add data/player_ids_365.json; fi
  if git diff --cached --quiet; then echo "no change"; exit 0; fi
  # 2026-12-11 (parent): a file this run wrote is in the commit, or the run is red. This
  # lane stages a list rather than everything, and the list is how data/team_results_365.json
  # was written, read in the same job and never committed.
  python3 scripts/assert_nothing_written_is_left_unstaged.py
  # Parent 2026-12-16 18:06 (Cairo): a fixture that ages out of the 24-hour keep window leaves
  # the file, and the content guard refuses a removal that no `removed:` line declares - which is
  # the guard doing its job, not standing in the way. The removal is the clock, so the line names
  # the rows and nothing wider: `removed:` is per file and per key, so a row that left for any
  # other reason - the source stopped covering it, it never mapped - still stops the push. The
  # alternative, teaching the guard to accept removals by age, widens an exception inside the
  # guard, and an exception that widens once widens again.
  REMOVED=$(python3 scripts/aged_out_lineups.py --base-ref origin/main --hours 24 || true)
  MSG="lineups: today and tomorrow rebuilt near kickoff ($(date -u +%H:%MZ)) [skip ci]"
  if [ -n "$REMOVED" ]; then
    MSG="$MSG"$'\n\n'"removed: expected_lineups.json $REMOVED"
    echo "aged out of the keep window, declared: $REMOVED"
  fi
  # 2026-12-17 (parent 07:16 EET): the builder declares every row it drops because the keep-hours rule
  # ran out, and the content guard reads that declaration from the COMMIT MESSAGE, not from the log
  # (guard_content_not_lost.py:405). Without this the declaration reaches the log and nobody else, and
  # the push is refused as an undeclared deletion - which is what every run has done so far.
  if [ -f /tmp/lineups_build.log ]; then
    DECLARED=$(grep '^removed: ' /tmp/lineups_build.log || true)
    if [ -n "$DECLARED" ]; then MSG=$(printf '%s\n%s' "$MSG" "$DECLARED"); fi
  fi
  git commit -qm "$MSG"
  # the attempt's own output is kept: "lost five races" was printed for a run whose real failure was a
  # test, and a message that names the wrong cause sends the next person to the wrong file
  if PUSH_CMD='git push origin HEAD:main' SUITE_CMD='python3 scripts/run_tests.py tests.test_lineups_near_kickoff tests.test_lineup_shards tests.test_index_lineups_window tests.test_expected_lineups tests.test_page_cache tests.test_a_latin_sheet_gets_its_arabic_by_id tests.test_a_predicted_xi_never_reads_its_own_match tests.test_aged_out_lineups' bash scripts/push.sh 2>&1 | tee /tmp/push_attempt_$i.log; then
    python3 scripts/push_verify.py --files lineups_index.json state.json
    if [ "${GUARD_REFUSED:-0}" = "1" ]; then
      echo "::error::expected_lineups.json build REFUSED, the served file is frozen: $(python3 -c 'import json; r = json.load(open("/tmp/guard_record.json")); print("kept %s of %s, lost %s since %s" % (r["kept"], r["expected"], len(r["lost"]), r["at"]))')"
      exit 1
    fi
    exit 0
  fi
  # 2026-12-13 (parent): this loop treated every non-zero exit as a race and said so. Run 49137396153
  # printed "lost 10 push(es)" while the last attempt's own log held a TEST failure (59 rows the
  # published-file test refused) - a message naming the wrong cause, which is the failure push.sh's own
  # header warns about. push.sh documents one exit code per kind of failure: 1 is a lost race and is the
  # only one worth retrying; 2 is a check that refused before the push and cannot be cleared by retrying;
  # 3 and 4 are a rebase that needs the build redone on the new tip. The last attempt's log is printed in
  # every branch, so the reason is on the run page and not only in a file.
  rc=${PIPESTATUS[0]}
  case "$rc" in
    1|3|4)
      echo "push raced (push.sh exit $rc); keeping the built shards and putting them on the new base" ;;
    2)
      echo "::error::a check refused before the push (push.sh exit 2) - this is not a race and retrying cannot clear it"
      echo "--- the refusing attempt said ---"; tail -40 /tmp/push_attempt_$i.log || true
      exit 1 ;;
    *)
      echo "::error::push.sh exited $rc"
      echo "--- the failing attempt said ---"; tail -40 /tmp/push_attempt_$i.log || true
      exit 1 ;;
  esac
done
echo "::error::refresh-lineups lost $ATTEMPTS race(s) on main; the shards were built but not published"
echo "--- the last attempt said ---"
tail -25 /tmp/push_attempt_$i.log || true
exit 1
