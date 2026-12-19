# Open defects, recorded so they are not lost

Owner 2026-12-09 (parent 12:59): five regressions appeared between `c55667b` (centre `ok: true`) and `552b08a`
(`ok: false`) while the shape of `match_center.json` did not change (1064 rows, 400 finished). Recorded here as the
review lane reported them; not yet verified in this repo, and nothing here is fixed.

| # | file | what changed | first row named |
|---|------|--------------|-----------------|
| 1 | `competition_standings.json` | four competitions lost their table: Turkish Super Lig, Moroccan Botola, Algerian Ligue 1, Championship. `competition_without_table` 1.2% -> 5.0% | - |
| 2 | `competition_standings.json` | the competition labelled "مباراة ودية" (friendly) went from having content to empty | - |
| 3 | `match_scorers.json` | 12 rows lost the scorer's name (`scorer_name_unknown` and `scorer_name_ar_missing` 0% -> 2.4%) | `2026-12-02\|19:00\|ys:4032\|ys:7854` |
| 4 | `match_stats.json` | `empty_stats_section` 18.6% -> 25.3% while records went 381 -> 443 | `2027-01-07\|20:00\|ys:10260\|ys:10261` |

Priority is 1 before the others: four competitions printing "no table" on the screen is worse than twelve missing
scorer names. The four competitions are all non-English, so the first suspect is the name matching, not the source.

## A gate that reads a content stamp as if it were a refresh time

`scripts/feed_gate/validate_feeds.py` gives `match_stats.json` `max_age_min: 240`, and the age it measures comes from
the file's own marker. `updated_at` on that file is a content stamp (measured 2026-12-09: the same body written again
keeps it), so a lane that runs every 30 minutes and finds nothing new looks four hours and older to the gate. The file
writer sets `last_read_at` from its next run (2026-12-09); the published file will not carry the field until a run has
written it, and the gate does not read it yet.

## An unregistered root file that nobody owns

`manifest.json` sits at the repository root and is in no table `make_state.py` knows, so every run prints
`WARNING unregistered root file manifest.json ... LANDED IN THE FALLBACK GROUP`. It is a warning, not a failure, and
the lane it is attributed to is whichever commit last touched a root file. Recorded, not fixed.

## The lineup row cannot say "not published yet" apart from "read and empty"

Recorded 2026-12-09 (parent 13:00). `expected_lineups.json` writes `state: none` for two different facts:

* the source has not published a lineup yet - the normal state of a fixture hours before kickoff;
* the page was read and carried no XI - a source that says nothing about a match that is about to start.

Both rows carry `read_mode: live`, a `checked_at` and `source_has_lineups: false`. Nothing on the row separates them,
so the screen draws one sentence for both and the reader cannot tell "wait" from "this one is a fault". Measured
2026-12-09 12:59 EET on the served file: 34 rows in this state; 41 rows with no starters in total (34 `none` plus 7
`not_mapped`); 53 with both sides parsed.

The fix is a field, not a sentence: the sentence is already true for "no XI in the source", and what is missing is the
state. It is not written today because the distinction is time-based - a page with no XI an hour before kickoff is a
fault, three days before is normal - so the field needs a threshold agreed before it can be written, and a threshold
is a policy decision rather than a code one.


Recorded 2026-12-09 (parent 13:13). `ReallMadridNews` re-posts `RealMadridNewsHD`: the 08:02Z and 08:28Z posts on its
page are the same two stories the file carries under `RealMadridNewsHD`, signed `@RealMadridNewsHD`. The story dedupe
keeps one, which is correct, so the channel shows zero rows while it posts. That is not a lost source and not a read
fault: do not measure it as a loss and do not "fix" it.

**Warning, 2026-12-09: any "hours since last post" or `newest_on_wire` figure for a channel taken before c60 is not
reliable. The field returned the oldest post on the page, not the newest.**

Found while checking why 14 channels read zero: `channels.<name>.newest` was the oldest post on the page, because
`parse_channel` returns oldest first and the field read element 0. A reading from it was too old, so a quiet channel
looked dead. Measured: magicoo3 logged 12-08T21:40Z while its page carried a post from 08:26Z that morning.

## `stale_ms` counts a source's success as if it were a channel read

`worker.js` (dumped at `worker/madrid-live.deployed:506` and `:647`) computes the file's own age from
`Math.max(0, ...Object.values(this.st.ok).map(x => x.at || 0))`. That map holds Telegram channel reads and the
365scores source read together (`st.ok['365scores']` is written at `:1257`), so a successful 365 read makes the whole
file look fresh while no channel has been read. Measured 2026-12-09: the same map also drives `/debug`'s `health`
block (`:444`), where `configured` is `cf.has(k)` over the channel handles only and `last_attempt_at` reads `st.att`,
which is written only for channel handles (`:832`) - so `365scores` publishes `configured: false` and
`last_attempt_at: null` beside a current `last_success_at`. The worker is deployed from Cloudflare and the repo holds
a dump of the upload, so this is recorded, not fixed here. Sent to the publishing lane 2026-12-09.

## A test class that exists and never runs

`381d2d9ee` added `UnannouncedFixture` to `tests/test_live_kickoff_reconcile.py` below the
`if __name__ == '__main__':` block, so `python3 tests/test_live_kickoff_reconcile.py` called `unittest.main()` before
the class was defined. Discovery collected it, so the suite was green; a direct run of the file silently skipped it.
Fixed in `058b81202` by moving the block back to the end of the file.

## A counter compared under its old name, counted as absent under its new one

`validate_feeds.py` renames a baseline metric through `RENAMED_METRICS` (`not_probed` -> `not_probed_this_cycle`)
before it compares. A reader that lists the run's metric names and the baseline's names raw sees the renamed counter
as "counted, not compared" and reports one more uncounted metric than there is: measured 2026-12-09, the gate itself
printed six `metric_no_baseline` lines while a hand-written script printed seven. Any counter that is compared has to
pass through the same transform the comparison passes through, or the number that comes out is confident and wrong.

## An order-dependent failure in the stamp patch test, not called fixed

`tests/test_apply_frequencies_patch_stamp.py::TheFrequenciesPatchMovesTheStamp::test_a_patch_that_changes_nothing_keeps_the_stamps_where_they_were`
failed once in a full run on 2026-12-09 (with the thirty-nine files newly in the reading list), then passed when run
alone (2 passed) and passed in the next two full runs. Nothing was changed to make it pass, so the cause is order or
shared state between tests, not a fixed defect.

Owner 2026-12-09 (parent, 17:24): "متسميهوش «اتصلح» لحد ما يعدّي في الكامل ٣ مرات ورا بعض." It stays open until the
full suite is green three runs in a row with this file included. Naming it here rather than dropping it from the run
is the difference between a documented flake and a hidden one.

## A stamp that names a moment the field does not measure

Recorded 2026-12-09. `data/fotmob_match_ids.json` carried `generated_at: 2026-12-07T23:31:47Z` on the copy in the
tree while the match-details builder rewrote the file's `ids` on every cycle. Measured at 2026-12-09T13:53:42Z: 801 ids,
2 of them filled by that cycle, and a stamp two days old. The field was written once, by the resolver; the writer that
replaced the contents never touched it. Six readers take that field as the file's age - the details index's
`source_stamps` and its `checked_at_utc`, `build_match_h2h.py`, `build_match_stats.py`, `rekey_ys_lineups.py` and
`resolve_fotmob_team_ids.py` - so all six reported a two day old file that was forty seconds old.

The file is a build intermediate and is not served: `/v1/file/fotmob_match_ids.json` and `/fotmob_match_ids.json` both
answer 404. What reaches the app is `match_stats.json`, and 68 of its 443 rows carry a `fotmob_match_id` equal to one
of the `ys:` ids in their own match key.

Fixed at the writer: `id_map_written()` sets `generated_at` on every write and `resolved_by_build` keeps the per-write
detail.

The question is not about this file. Every stamp in the project has to answer "does this measure the moment my name
says, or a moment next to it?" A stamp set by whoever created the record and left alone by everyone who changed it
since is an age nobody can read. Counting every stamp in the tree is a separate pass.

## A source's match id published as a FotMob match id

Recorded 2026-12-09. `match_stats.json` fills `fotmob_match_id` from the row's `ys_match_id` under the label
`ys_id_same_numbering`, which assumes the two sites number matches the same way. On the served file, 68 of the 443
rows carry a value equal to one of the two `ys:` ids in their own match key - a team id, not a match id. None of the
68 has stats (39 `not_read`, 29 `fotmob_unreadable`), so removing those ids costs no numbers. The same rule reaches
30 more unproven rows, 22 of which do have stats. Fix pending the cost being agreed; the ids are removed and
`resolve_fotmob_ids.py` is left to prove them.

## `goal_count_rows_checked` covers 317 of the 376 fixtures the centre has a list for

Recorded 2026-12-14 (parent 09:40 Cairo), measured on the published `match_scorers.json` at commit `cb46454b6`:

| number | value |
|---|---|
| fixtures `match_center.json` has finished with a scorer list | 376 |
| fixtures present in `match_scorers.json` | 359 |
| fixtures missing from the file altogether | 17 |
| rows the file says it checked (`goal_count_rows_checked`) | 317 |
| rows present but carrying no `goal_count_state` | 42 |

So the ratio the file publishes as `goal_count_ratio` (0.9401) is measured over 317 of 376 fixtures, and the 59
missing ones are not a random 59: 17 are not in the file at all and 42 are in it with no state. A reader takes 0.94
as "94% of finished fixtures agree with the score"; the truth over the population the counter names is 348/376 =
0.926 (the 2026-12-14 rebuild, which checks all 376). The defect is in the published file, not in the counter's
arithmetic.

**Are the 17 new or old?** (parent 09:41 Cairo) All 17 are dated **2026-12-13** - the day the published file froze
at `2026-12-13T14:10:36Z`. They are not fixtures that slipped through a check; they are every fixture that finished
after the file stopped being written, which means **the gap grows by one day's fixtures for every day the scorer lane
stays frozen**, and a ratio published from that file decays on its own. The 42 rows that are present without a
`goal_count_state` are spread differently - 2026-12-06 (1), 12-07 (11), 12-10 (26), 12-11 (2), 12-13 (2) - so those
are rows that were written and never measured, a separate shape from rows that were never written.

`tests/test_match_scorers.py::test_the_card_keeps_its_named_goals` now asserts that the population the test measures
equals `goal_count_rows_checked`, which is what caught this: it is red on the file as committed and green on a full
rebuild. Fixing it means the file has to be rebuilt and republished by the lane that owns it, not edited by hand.

## 52 teams no fixture can anchor, and the route that would close them is refused

Recorded and closed 2026-12-14 (parent 09:44 Cairo). The 365 crosswalk carries 514 pairs after 121 learned from the
fixtures themselves; 52 teams a fixture needs are still not in it, on **26 fixtures** (each team appears in exactly
one), and every one of those fixtures has **both** teams unknown - so there is no known side to anchor the game on,
which is the only route that does not touch a name.

The parent's decision: **do not match a team by name.** A name match is what returned another club's fixture before,
and a missing match is better than a wrong one. The 26 fixtures stay without goals until a source carries a
competitor id for one of these teams.

The teams, with the number of fixtures each appears in (all 1):

آرارات أرمينيا (866109), أمريكا (6713), الإفريقي (102102), بارنسلي (8283), بافوس (2137), بالوسيور (1693), بران (8468),
بليموث أرجايل (8401), بنوم بنه (202520), بوراك (10116), بورتون ألبيون (9792), تامبينس (67386), تشيلتنهام (8680),
ثون (10191), جامايكا (5806), جوهور دار التعظيم (165228), جينت (9991), دايجون هانا سيتزن (133900), سالزبورج (10013),
سبارتا براغ (10247), سبورتنج براجا (10264), سسكا صوفيا (10144), سفاي راينج (542025), سيلتك (9925), سيول (92630),
شانغهاي (6628), شروسبري تاون (9896), شيسترفيلد (9786), غانغون (164734), فيرينتسفاروشي (8222), كاستيون (10279),
كرايوفا (480286), كرو ألكساندرا (9784), كوبنهاغن (8391), كولتورال (1753), كيرات (8037), لوجانو (7896),
ليخ بوزنان (2182), ليغانيس (7854), لينكولن ريد (545012), ماتشيدا زيلفيا (194011), ملبورن (6230), ميالبي (8127),
ميتييلاند (8113), ميرانديس (4032), نوردشيلاند (10202), نيقوسيا (8044), نيميجين (8464), هارتس (9860),
هايدوك سبليت (10154), ويغان أثليتيك (8528), يانغ أفريكانز (165084).

## Channel conflicts: two open, and the field the app actually reads

Recorded 2026-12-14 (parent 09:44 Cairo) from the served `match_channels.json` (`updated 2026-12-14T07:03:59Z`,
1,207 matches, 1,550 broadcast entries, `conflicts: 6`). The six are not six wrong values on screen - four are closed
by a two-source majority and two are open, both about a **commentator**, not a channel:

| fixture | state | what disagrees |
|---|---|---|
| Talaea El Gaish v Ittihad Alexandria (2026-12-03) | **open** | Goal.com: أحمد حمدي on ON Sport; ysscores: أيمن الكاشف on ON Sport. Both single-source, both kept |
| 1. FC Kaiserslautern v SC Freiburg (2026-12-02 17:00) | **open** | ys names أحمد الخير; the user-supplied X image names أحمد الحامد on the same channel number |
| Al Hilal v Horoya | resolved: 2-source | beIN 5 (2 sources) vs beIN 6 (1) |
| Inter v Genoa (2026-12-01) | resolved: 2-source | commentator: غازي العمري vs محمد أبو كبده |
| Toulouse v Paris Saint-Germain (2026-12-04) | resolved: 2-source | beIN SPORTS 1 (2 sources) vs beIN SPORTS 2 (1) |
| Mouloudia Alger v Zamalek (2026-12-04) | resolved | beIN SPORTS 2; the beIN-1 cluster was one copied lineage |

**The field the app reads for a channel name is not on this file.** `data/app_readers.json` records
`match_channels.json` in `_not_in_the_tree_checked` (230 files the app tree does not mention), and the file the
launcher reads for channels is `channels_frequencies.json` (`ChannelsBook.kt:21`), whose name field is `channel_ar` -
present on **337 of 340** channels. The three without it are `saudisport1`, `saudisport2`, `saudisport3`. So the
missing `display_ar` on `match_channels.json` broadcasts is not a screen defect; a missing `channel_ar` on those three
is, and it is three rows, not 1,550.

## The dashboard Quick Edit draft is stale, and a Deploy from it reverts the worker

Recorded 2026-12-14 (parent 10:14 Cairo). The code editor behind the dashboard's Edit code button for
`madrid-live` is not the live worker and is not `main`. Measured on 2026-12-14 09:58 EET: the draft held **3,229 lines
/ 301,610 characters** while the live `worker.js` was **3,290 lines / 307,131 characters** - neither the deployed build
nor the payload committed at `worker/madrid-live.deployed`. A Deploy pressed on that draft publishes it, so the worker
would go backwards by everything committed since the draft was taken.

The editor cannot be refreshed by an agent either: it is VS Code web running on Chrome's `EditContext`
(`document.activeElement` is `div.native-edit-context`), so a synthetic `paste`, a synthetic `input` event, a
`execCommand('insertText')` and setting the hidden `textarea.ime-text-area` value are all ignored, and there is no
keyboard route to select-all.

**Rule: deploy `worker/madrid-live.deployed` from `main` through the Workers API, never from the editor.**

Two smaller fields, measured the same day, are recorded here because a counter that lies is worse than no counter:

* `/debug`'s `mc_bytes` is `__ts.length`, the character count of the centre file, not its byte size. The slim centre is
  **76,862 bytes / 76,655 characters**, so a healthy worker reports `76655` where the byte size is wanted.
* `/debug`'s `rows_still_marked_live` is `st.liveNAll`, counted from the tracking map (`st.m`), not from the rows the
  document serves. On 2026-12-14 the served `live_ticks.json` carried six rows demoted to `FT` by the 60-minute claim
  rule while this counter still read 6.

## `/debug`'s `build` tag does not change between deploys, so a freshness watch on it is blind

Recorded 2026-12-14 (parent 10:31 Cairo). Measured on the real route the same day: `/debug`'s `build` read
`2026-12-14T00:17Z#the-finished-word-belongs-to-the-document` under **two different deploys** - the broken one
(`rslim is not defined`) and the fixed one after it. Any observer measuring freshness by `build` would have seen the
old and the new as identical.

The effect, both measured under that same `build`: before the fix `bridge_error` was `rslim is not defined` and
`translated` was **0 of 383**, with the centre raised; after the fix `bridge_error` is `null`, `translated` is **104**,
`centre_source` is `match_center.slim.json`, `mc_bytes` is **76,655**, `rows_still_marked_live` is **0** and
`rows_live_claim_expired` is **6**.

The cause: `build` is a string written by hand inside the module, not a fingerprint generated at deploy time.

The fix: `build` must be generated at deploy time from the shipped bytes themselves and change with every deploy.
The proposed shape is `<UTC stamp>#<first 8 of sha256 of the modules>#<first 8 of the commit>#<tag>`, with a separate
`build_code` in `/debug` so a reader can tell "new code" from "a new deploy of the same code".

The lesson: a counter that lies is worse than no counter. A `build` that does not move makes every freshness watch
blind, and the failure then reads as "nothing changed" rather than "something is wrong".

## `/debug` returns `null` for a field it has not filled yet, and a reader cannot tell that from "there is nothing"

Recorded 2026-12-14 (parent 10:38 Cairo). Measured on the real route at 08:36Z: the first `/debug` read right after a
deploy returned `centre_source = null` and `mc_bytes = null` on the **new** `build`. Fourteen seconds later, on the
**same** `build`, both fields carried their real values: `centre_source = "match_center.slim.json"` and
`mc_bytes = 76,655`.

The cause: those fields are filled inside the isolate that did the fetch. The first request after a deploy lands on a
fresh isolate that holds no state yet.

The effect: a freshness watch that reads `/debug` once after a deploy sees `null` and concludes the layer is down or
the centre was not read - while it is working. The observer reports a failure that is not there, or worse, learns to
ignore `null` and so loses the real alarm when the layer does go down.

The lesson: a field that is `null` for a moment after a deploy is not evidence that the value is absent. State built
on the first request has to be covered by a second read or by a field that says "not filled yet" - not by a silent
`null`. `null` meaning "I do not know" and `null` meaning "there is none" are not the same thing.

The rule for monitoring: before relying on a field in `/debug`, establish whether it is filled on the same request or
not.

## An age computed from the oldest witness reports the file as much older than it was read

Recorded 2026-12-14 (parent 10:47 Cairo). Measured on the centre the same day: three rows carried
`commentator_read_at_utc = 2026-12-14T04:48:10Z` (3.9 hours old) while the same rows said
`commentator_read_state: stale_read` and `commentator_read_age_hours: 64.5`.

The cause: `settle_commentator_read_state` takes `commentator_provenance.read_at_utc` first and falls back to
`commentator_read_at_utc`. On those rows the provenance was a read from `2026-12-11T15:53Z`, so the newest read was
counted as the oldest one.

The effect, twice over: the page was published with an age 18 hours larger than the truth, and the lane's queue put
those rows back to be read again every cycle - a repeated read of an external source paid for by a wrong number.

The size: **75 rows** carried a wrong read age, and on every one of them the provenance was older than the row's own
read.

The lesson: an age is the **newest** time on the row, not the first one found. The order in the code (provenance
first) is not evidence that it is the right order. And a value that is not a time must not be computed as one.

The pattern, and this file is worth more with it named than with the case: this is the fifth counter measured on
2026-12-14 that measures something other than what it claims - a `build` that did not move between deploys, a
`kickoff_passed_s`, a `rows_still_marked_live`, an `mc_bytes` in characters, and this age from the oldest witness.
The class is "a number nobody can act on", and the fix is always the same: measure the thing the name says, from the
value that carries it, and let a field that cannot be measured say so instead of reporting a number.

## The file guards judge a temporary copy, not the file that is published

Recorded 2026-12-14 (parent 12:02 Cairo). `scripts/build_competition_tables.py:3649` decides every refusal from

    if guard and os.path.exists(path):
        on_disk = json.load(open(path, encoding='utf-8'))

and `path` in the lane is a temporary file: the run log reads `written /tmp/tmpx0r9tegf/competition_scorers.json`.
So the guards compare the new document against an intermediate copy, never against the file on `main` that the app
reads. Two consequences, both measured the same day:

* A refusal stops a document the user never sees. `competition_scorers.json` and `competition_standings.json` were
  refused for sixteen hours while the published files did not change at all.
* The temporary path belongs to the run, so if the same path is written twice in one run the second write is judged
  against the first - a copy that is itself incomplete - rather than against what is published.

The lesson: a guard that judges a file must read the file that ships. A comparison against a scratch copy measures
the build's own steps, and a refusal on a scratch copy is a refusal on something nobody is looking at.

## The gate declares two tests it cannot run, and exits red on main

Recorded 2026-12-15 (parent 13:56 Cairo). On a clean `origin/main` worktree (`c6ab8ebf3`):

    python3 scripts/run_tests.py tests.test_a_restore_that_publishes_nothing_is_not_a_success
    tests: 1 passed, 0 skipped, 0 failed, 0 errors
      unseen  test_a_restore_that_publishes_nothing_is_not_a_success.py:61 test_the_restored_build_becomes_a_commit_that_carries_it (needs fixture(s) repo, which this gate does not provide) (declared, and the gate cannot run it)
      unseen  test_a_restore_that_publishes_nothing_is_not_a_success.py:74 test_a_restore_of_the_tip_onto_itself_stages_nothing_and_fails_the_attempt (needs fixture(s) repo, which this gate does not provide) (declared, and the gate cannot run it)
    FAILED: 4 test(s) declared and not collected - a test the gate cannot see is worse than none, because the count says the coverage is there

Two tests in that module take a `repo` fixture (`scripts/run_tests.py:178` is where the gate says it does not provide
one), so they are declared and never run, and the module is counted as coverage while measuring one test of three. The
same run exits 1, so the gate is red on main before anything in this change touched it.

The lesson is the one the gate's own sentence states: a declared test the gate cannot collect is worse than no test,
because the count claims coverage that was never exercised. Not fixed - the fix is either a `repo` fixture the gate
can build (a throwaway git repository, which both tests already construct for themselves) or the two tests moving to
the fixture the gate does provide.


## A field named for "a match is live now" that can be five minutes old

Recorded 2026-12-15 (parent 14:21 Cairo). `in_play` on `/debug` is computed in the worker's `tick`:

    const __inPlay = Object.values(st.m||{}).filter(m => m && !m.off &&
      ['LIVE','HT','1H','2H','ET','P'].includes(String(m.status365||m.status||'').toUpperCase())).length;
    st.inPlayState = __inPlay;
    st.inPlay = ((st.inPlayServedAt && (now - st.inPlayServedAt) < 300e3) ? st.inPlayServed : __inPlay);

So the published number is the count taken from the **served document** while that reading is under five minutes old,
and the live count only when it is older. Measured at 12:20:11Z: `in_play` 0 while `live_n` 1; twenty-four seconds
later both were 1, because a match had kicked off in between. A reader who asks "is a match live right now" gets a
value up to five minutes behind, and the same lag runs the other way: after the final whistle `in_play` can keep
saying 1 for five minutes.

The rule: a field whose name promises a fact and whose value lags is not a missing field, it is a field that lies. The
name has to describe what is measured, not what is hoped for. `in_play` keeps its name and its value untouched (every
reader of it is left working), and the live count is published beside it as `in_play_now` - one new field, no change
in behaviour.

`live_n` is not the same defect: it counts two words (LIVE, HT) and requires a read inside the hour, which is a
different question from `in_play`'s six words. The two disagreeing is design, not error; the five-minute lag is the
error.

## An empty result from a tool is not evidence of absence

Recorded 2026-12-15 (parent 14:24 Cairo). Three agents, one afternoon, one cause.

* An agent reported that `build-launcher-apk.yml` does not exist. It ran a listing that returned nothing and read
  the nothing as "missing". The file exists - on `ci/launcher-apk`, in the data repository, which is why a listing of
  the launcher tree could not have found it.
* Two agents cut patches against `TilawatWall.kt` at blob `a73a4b87`. The head carries `d022cf9b`, and the import
  those patches were written to add (`androidx.compose.foundation.gestures.scrollBy`) has been on line 12 of the head
  all along. Both patches failed to apply, and both failures looked like defects in the tree.
* The command shape that produced the first one is worth writing down: `git ls-tree <ref> -- '*Name.kt'` returns
  nothing even when the file is there. `ls-tree` without `-r` lists the top of the tree only, and its pathspec is a
  prefix, not a glob. The working forms are `git ls-tree -r <ref> | grep -E ...` and `git rev-parse <ref>:<path>`.

The rule:

> An empty result from a tool is not evidence of absence. The tool must say "not found" explicitly, or fail. A silent
> empty is read as "there is none", and work gets built on it.

In practice, for this repository: a listing step fails with the command named when its output is empty, and names the
missing file only when a lookup by object name says so. `build-launcher-apk.yml` runs
`source shape - the files this build needs are in the tree` before the compiler sees the tree for exactly this reason.

## The sha in an attachment's filename is not evidence of its contents

Recorded 2026-12-15 (parent 14:34 Cairo). Three patches arrived in one afternoon whose filenames carried a sha that
the file did not hash to: `arda-lineups-top-fields-8ac929e1` measured `0276d494`, `arda-clockonly-assets-ed99797d`
measured `9eb07a59`, `alert-log-851ee35e` measured `9efd749a`, `names-lane-stamp-2893a9de` measured `70b0a632`.

The suffix is written by the transport, not by the author: it is a hash of the blob that was moved. A filename
therefore records what was sent, and the author's sha records what was written. When the two disagree, the file that
arrived is not the file the author cut - and that is worth knowing before applying it, not after.

The rule:

> The sha in an attached file's name is not evidence of its contents. The only hash that counts is the one measured
> on disk (`sha256sum`) or on the tree (`git hash-object`). Every patch is measured before it is applied, and its
> number is stated.

The same reading applies to an `index` line inside a patch: it is the pre-image blob, so it names the tree the patch
was cut on. A blob that differs from the head means a different tree, not a broken patch.

## `git apply --check` is not a compile

Recorded 2026-12-15 (parent 14:44 Cairo). The `alert-log` patch applied clean and did not compile. Two lines, one
class:

    MatchAlerts.kt:166:52  Unresolved reference 'EXTRA_LEAD'
    MatchAlerts.kt:167:51  Unresolved reference 'EXTRA_AT'

`EXTRA_LEAD` and `EXTRA_AT` are `const val` inside `object MatchAlerts` (line 36, constants at 47-48). Lines 166 and
167 sit inside `class MatchAlertReceiver` (line 113), so an unqualified name does not resolve there. The same file
already writes the qualified form one line away, at 117: `intent.getLongExtra(MatchAlerts.EXTRA_AT, 0L)`.

`git apply --check` answers one question: do these hunks apply to this tree. It says nothing about whether the result
compiles, and a patch whose context matches perfectly can still name a symbol the enclosing scope cannot see.

The rule:

> A patch that applies is not a patch that builds. Before applying a patch that adds a reference to a constant, an
> import or a function, grep for that symbol in the tree and read the scope it lives in. One `grep -n "EXTRA_LEAD"`
> would have caught this in a second, and CI is not the place to find out.

What the same run did prove is worth keeping next to it. On a tree that does not compile, run 49540082872 reported:

    source shape - the files this build needs are in the tree : success
    compile the tree before anything else                    : failure (2 real errors)
    warm the Robolectric runtime jars                        : skipped
    unit tests (the verdict is the gate)                     : skipped
    assembleRelease / publish                                : failure / skipped

Run #101 on the same shape of tree reported 660 failures, 635 of them a Maven download. Two changes did that: warming
fails the run with one `::error::` naming the jar, and the compile runs before the suite. 660 misleading failures
became 2 named errors, and nothing was published from a tree that does not build.

## A gate that compiles half the tree says the tree compiles

Recorded 2026-12-15 (parent 14:59 Cairo). Run 49543146591 compiled the app clean and published an APK while the test
sources did not compile at all:

    AudioControlsBehaviorTest.kt:83:13  Argument type mismatch: actual 'String', but 'Function0<Any>' expected
    ReminderNotificationOnceTest.kt:47  Cannot access 'cancelAll(): Unit': it is protected in ShadowNotificationManager
    ReminderNotificationOnceTest.kt:53  same

The compile gate ran `gradle :launcher:compileDebugKotlin` - the app source set only. It passed. The suite step then
ran `testDebugUnitTest`, which compiles the test sources first, and died before running a single test:

    gradle exit: 1
    ZERO TESTS PARSED - a run with no results is never green
    tests=0 failures=0 errors=0 skipped=0 xml_files=0

1445 tests became none, and the APK shipped anyway, because publish is gated on `assembleRelease`, which succeeded.

The rule:

> A gate that compiles half the tree says the tree compiles. When a gate names a task, the task must cover every
> source set the build will later compile - otherwise the gate reports on the half it read and the other half fails
> where nobody is looking.

Two fixes came out of it, both in `build-launcher-apk.yml`:

* `compile the tree before anything else` now runs `:launcher:compileDebugKotlin :launcher:compileDebugUnitTestKotlin`.
* A new step, `the suite parsed tests`, reads `tests=<n>` out of the suite log, fails the run at zero, and
  `publish the apk on out-497` is gated on it. A run that parsed zero tests is not a green run; it is a run that did
  not happen, and it must not ship.

This is the fourth case of one pattern on this day: a gate that reports success about something it did not measure.
The others are the suite step that could not fail the run, the baseline that was committed with the wrong number, and
`names_applied_at` written only in the mode nobody calls.

## A field named "read" carrying the moment the row was written

Recorded 2026-12-15 (parent 14:52 Cairo). Third instance of one defect class, and the first one found by reading the
served file rather than the code.

`published_state.shape_row` built `reads.score` out of the row's own `read_at_utc` and `source_url`
(`scripts/published_state.py:640-645`, before this entry):

    reads = {}
    url = row.get('source_url')
    read_at = row.get('read_at_utc')
    if url and parse_instant(read_at):
        reads['score'] = source('unknown', url, read_at)

Measured on `match_center.json` generated 2026-12-15T11:34:47Z, over the 410 finished rows: 234 carry a score and no
`score_read_at_utc`; 233 of those 234 carry a `reads.score.read_at_utc` **equal to their own `read_at_utc` to the
second**, reader `unknown`. 163 of them carry `2026-12-15T11:32:26Z`, which is that run's build stamp, so a reader that
trusts the field calls a row nobody has read since 2026-12-05 fresh.

The three instances are the same shape: a clock that says when something was *written or served* standing in a field
that a reader takes to say when the data was *read*.

| field | what it actually measured | where it was fixed |
|---|---|---|
| `served_at_utc` on `live_ticks.json` | the instant the copy was handed out, on a document rebuilt per request | the freshness gate reads `source_read_utc` (PR #10) |
| `read_at_utc` on a centre row | the moment the build wrote the row | not a read clock: 267 of 410 finished rows share one value to the second, so nothing may be ordered or measured by it |
| `reads.score.read_at_utc` | `read_at_utc`, copied into a field named for a read | `shape_row` fills it from `score_read_at_utc`/`score_read_url`, and a row nothing read carries `reads: {}` (PR #13) |

Fixed in PR #13. The consequence for anything that counts reads: `reads{}` is now empty on every row no read has
touched, which is the honest state and a visible one, where the old entry was a false claim that made 234 rows look
read.

The rule this leaves: a field named for a read is filled by the read, and a build clock is never allowed to fill it,
however close the two moments happen to be.


## The content guard's ceiling is a constant while the thing it measures is not

`scripts/guard_content_not_lost.py:81` — `NOT_ALLOWED_CEILING`, raised 2 -> 3 on 2026-12-16 (parent 11:28 Cairo).

The ceiling counts the keys a commit would drop that have no allowance: a row that cannot prove it left (a future
fixture, a row whose kickoff cannot be read). It is a fixed number, and the number of such rows in the published file
is not fixed. It was 1 when the ceiling was written (measured across every run on 2026-12-15: the most was one, the
future fixture `2027-01-07|20:00|ys:10260|ys:10261`). Moving the channels feed before the drop in
`derive_match_satellite.py` took it to 3, because three matches the channels pass has channels for now publish:

    2026-12-20|14:00|ys:8472|ys:9826        beIN Sports 3, Es'hail-2 10810 H / Eutelsat 8 West B 11013 H
    2026-12-31|15:10|ys:1523706|ys:101911   Thmanyah 2, Arabsat Badr 8 11919 H
    2027-01-07|20:00|ys:10260|ys:10261      beIN Sports 2, Es'hail-2 10810 H / Eutelsat 8 West B 11013 H / Eutelsat 7 West A 12245 V

With the ceiling at 2 every build that carries those three is refused, and the refusal says nothing about a defect:
it is the guard's own constant that is out of date. Raising it to 3 clears today and leaves the same fault one
legitimate row away.

The fix is not a bigger constant. The ceiling should be generated from the file the commit is built on: the number of
rows of this kind that the base carries, so that a build carrying them again passes, and a build that drops them
stops and names each one. Until that is built, every legitimate row of this kind needs this constant raised by hand,
and each raise hides the next block behind the same silence.


## The lane gate is switched off, and the document still carries the field

Recorded 2026-12-17 (parent 10:04 Cairo). Found while rewriting `tests/test_the_gate_is_one_number.py` to call the
worker instead of slicing its text: the test asserted `lane_blocked.blocked: true` under a running pause, and the
worker answers

    {"known":true,"disabled":true,"disabled_reason":"egress_challenged","blocked":false,
     "detail_reads_this_hour":37,"egress":"worker", ...}

on every input. The gate was switched off on 2026-12-15 because the worker's egress is Cloudflare-challenged and no
backoff fixes it, and the field records that faithfully - `disabled: true` with the reason beside it.

What is not recorded anywhere is what a reader should conclude from `blocked: false`. It does not mean the lane is
healthy or that the pause is over: it means the check that would have said so is not running. The app and the gates
that read this field see a complete record and a false sense of a working gate.

The explicit state, for whoever reads this next: **the lane gate has been off since 2026-12-15, by decision, and no
guard has replaced it.** A field that says `disabled` is better than a field that is absent - it is what makes this
findable at all - but it is not a guard. Either a replacement gate is written (one that does not depend on the
challenged egress) or the field is removed and the absence is the statement. Not decided; recorded.
## A rule nobody declared is a rule somebody guesses

`scripts/guard_read_at.py` — `READ_RULE`, added 2026-12-17 (parent 10:25 Cairo).

`match_channels.json` writes `state_as_of` on all 1,285 of its rows and carries no read stamp at the root. The guard
looked for a read key at the root and nothing else, so it answered `missing_read_at` for a file that had just been
read. The obvious repair - search the document for a key with one of the read names - is the defect the guard was
written against: a search finds the name in a sentence, and a file that mentions `read_at_utc` in a note passes as
read.

So the rule is declared, one line per published file: `root` or `rows[].<key>`. The guard reads that path and nothing
else, and a published file with no rule in the table is red ("no read rule is known for it") rather than passing as
unread. The substring test that pins "a mention is not the key" is untouched and still passes, because nothing
searches any more.

The pattern generalises: where a check has to decide which field of a file carries a fact, write the field down per
file and let the unlisted ones show. A table with a decision in it can be argued with; a search that guesses cannot.
The same shape is in `scripts/make_state.py` (`MAIN`: every root file names its row collection, and an unregistered
file is an error on a branch, not a warning), and it was written there for the same reason.

## A stamp is measured from the data, and its absence shows

`scripts/build_expected_lineups.py` — `newest_check`, added 2026-12-17 (parent 10:27 Cairo).

`expected_lineups.json` is built from pages it reads, and it published no read stamp at all: no freshness guard could
watch it, and `guard_read_at.py` answered "no read" for a file made of reads. The tempting repair is to stamp the
build clock, which says when the file was written and nothing about what it read - the same defect as
`match_live.json`'s `generated_utc`, where a build that inherited a frozen source stamp looked fresh for eight days
in a log somebody read as evidence.

`last_read_utc` is the newest `checked_at` across the fixtures: the newest moment a row's page was read, taken from
the rows. When no row carries one, nothing is written and the file stays red. A stamp that cannot be measured is
absent, and absence is visible; a stamp that is invented is a claim, and a claim is what the next reader trusts.

Two rules follow, and both have been paid for today:
  * a field that says when something was read is derived from the rows at write time, never typed and never carried
    from the previous document;
  * "built at" and "read at" are two facts and need two fields. A file that carries only one of them will eventually
    claim the other.

## Eleven files published without a reader, or without a clock

`scripts/check_generated_utc.py --enforce` · `scripts/check_every_written_file_has_a_reader.py --ratchet` —
recorded 2026-12-17 (parent 10:45 Cairo), measured at `0226f4b06`.

Two guards named them. `check_every_written_file_has_a_reader.py --ratchet` reported 33 orphans there: 28 already
accepted, 9 new. `check_generated_utc.py --enforce` reported 2 of 17 app files with no stamp. Eleven findings, and the
first report of this named eight of them; the three it missed are the last three rows, and they are still undecided.
The date against each file is the day it entered the repo, read from `git log --diff-filter=A origin/main`.

| file | in the repo since | what the guard said | decided 2026-12-17 |
|------|------------------|---------------------|--------------------|
| `match_h2h.json` | 2026-12-15 (`b23d5a739`) | read by the app and carries no `generated_utc`, so the screen cannot measure its age | the builder writes it: `scripts/build_match_h2h.py` stamps `generated_utc` on every build (`721c08253`) |
| `match_goals.json` | 2026-12-15 (`b23d5a739`) | published, nothing in the worker reads it, not in the recorded baseline | accepted with a reason: the launcher reads it on the device (`f0397d6c5`) |
| `match_cards.json` | 2026-12-15 (`b23d5a739`) | same | same |
| `waaz.json` | 2026-12-15 (`b23d5a739`) | same | same |
| `match_center.slim.json` | 2026-12-15 (`b23d5a739`) | same | same |
| `health/lineups_freeze.json` | 2026-12-15 (`b23d5a739`) | same | same |
| `health/lane_staleness.json` | 2026-12-15 (`b23d5a739`) | same | same |
| `health/lineups_dispatch.json` | 2026-12-16 (`e7170a780`) | same | same |
| `player_names_ar.json` | 2026-12-15 (`b23d5a739`) | read by the app and carries no `generated_utc`; `scripts/build_player_names_ar.py` writes no clock at all | undecided. It is on the app list in `data/app_readers.json`, written by hand, and no Kotlin in the tree names the file; the entry needs checking before either a stamp or a removal |
| `health/centre_build_outcome.json` | 2026-12-15 (`a66f70652`) | published, nothing reads it, not in the baseline | undecided. Written by `scripts/the_centre_says_what_it_did.py` in `refresh-centre.yml` |
| `health/channels_platform_lost.json` | 2026-12-16 (`7d6202fda`) | same | undecided. Written by `scripts/channel_merge.py` |

"No reader" here means no worker route, and that is not the same sentence as "nobody reads it". Removing these four
app files from publishing would empty screens on the device with no cause to find, so the baseline line says which
reader is missing rather than treating the file as dead.

The count is the part worth keeping. Eleven file findings came out of two guard commands; the lane had eighteen
failing commands at the same commit, twelve already red in its own baseline, five red and not recorded there at all,
and one it could not measure. A count of failing guards, a count of findings, and a count of findings already forgiven
are three different numbers. Reporting one as another is how a report gets read as better than the state it describes.
Report all three, and name which guard produced which line.

The two clocks are one rule now, and it was paid for twice in the same day: every published file carries a write stamp
and a read stamp, under different names, never the same field. `match_h2h.json` had neither the field nor a builder
writing one, so 446 fixtures on the screen had an age nobody could measure.

## The red the guards lane carries, and the checks that measure nothing

`scripts/guards_baseline.json` - rewritten 2026-12-17 (parent 11:32 Cairo). The lane reports one number,
`12 recorded red`, and that number was wrong in a way worth keeping: the file held fourteen entries, and
its `first_message` was named for the first message and held the last one, so `orphan_details_guard.py` -
which prints `GREW duplicate_of_served 1, recorded 0` and then two `ok` counters - was recorded as
`ok ... placeable 0`. Read back, it looked like a guard saying OK while exiting 1, and a decision was taken
to remove two working guards on the strength of it. The field is `verdict_message` now, `run()` returns
the line that justifies the exit code, and a guard that prints no such line is recorded as what it is:
a check that measured nothing.

**Recorded red: 12.** Each line below is the message the guard itself printed, not a reason anybody wrote.

| guard line | rc | the line that justifies it |
|---|---|---|
| `scripts/centre_guard.py` | 1 | GREW     centre_guard: centre_only 2, recorded 0 in /tmp/wt_pub/scripts/centre_guard.baseline |
| `scripts/check_centre_channels_are_in_the_channel_file.py` | 1 | FAIL     check_centre_channels_are_in_the_channel_file: 6 row(s): a channel is published on a row the channel file says has none |
| `scripts/check_every_written_file_has_a_reader.py --ratchet` | 1 | ::error::health/centre_build_outcome.json is published and nothing reads it, and it is not in the recorded baseline |
| `scripts/check_generated_utc.py --enforce` | 1 | ::error::player_names_ar.json is read by the app and carries no generated_utc, so the screen cannot measure its age |
| `scripts/check_layer_freshness.py --all` | 1 | ::error::competition_standings.json: its source was last read 2026-12-16T16:43:50Z, 16.9 hours ago, over the 3.0 hour limit - the lane is not reading its source |
| `scripts/check_provenance.py` | 1 | ::error::provenance says versionCode 294, the file says 684 |
| `scripts/check_row_provenance.py` | 1 | ::error::row provenance: match_channels.json: 9 row(s) fail identity with no line in the baseline; match_center.json: 93 row(s) fail record_value with no line i |
| `scripts/check_update_manifest.py` | 1 | GONE     check_update_manifest: apk_branch_carries_a_build is recorded in /tmp/wt_pub/scripts/check_update_manifest.baseline but this run did not count it |
| `scripts/guard_duplicate_name.py --base-url https://madrid-live.mostafahassan1582000.workers.dev --ratchet` | 1 | GREW     duplicate-name guard: 2 name(s) gained a repeat and are not in the baseline: |
| `scripts/guards_gated_behind_a_flag.py` | 1 | FAIL     guards_gated_behind_a_flag: 5 flag(s) off or dead |
| `scripts/lineup_coords_guard.py` | 1 | GREW     lineup_coords_guard: coords_axis 668, recorded 515 in /tmp/wt_pub/scripts/lineup_coords_guard.baseline |
| `scripts/orphan_details_guard.py` | 1 | GREW     orphan_details_guard: duplicate_of_served 1, recorded 0 in /tmp/wt_pub/scripts/orphan_details_guard.baseline |

**Recorded unmeasured: 1.** These are not forgiven reds - they are checks nobody can act on, because the guard printed no line that says what failed. Every one of them is an item of work, and the list is meant to empty.

| guard line | rc here | why it is not a measurement |
|---|---|---|
| `scripts/workflow_lane_guard.py` | 2 | printed no verdict line; the recorder now writes `measured: false` instead of the last `ok` line |

Four numbers, and the difference between them is the point: how many are forgiven, how many are defects,
how many were found today, and how many were measured at all. A lane that prints one of them is read as
the other three.

## A field written in eight places is eight answers

2026-12-17 (parent 11:40 Cairo), recorded while renaming `ys_match_id` to `s365_match_id`. The 365 match number was written by hand in eight places: four in `scripts/build_match_scorers.py`, three row builders in `scripts/build_match_h2h.py`, and `scripts/live_from_lane.py:1725`, `scripts/live_job.py:629` and `:682`, plus `scripts/split_two_legged_ties.py:239`. A field written eight times can hold eight answers, and one of those sites writes `after or None` - it can empty the value the other seven just set.

`scripts/name_the_s365_id.py` is the one function now, called from `build_match_events.py` and `build_match_scorers.py` - the two files that publish 487 rows carrying the number. The remaining writers still set `ys_match_id` alone, and that is the debt: until they call the same function, a guard on the value is a guard on whichever of the eight wrote last.

**Blocked, in order (parent 11:47 Cairo):** the `s365_match_id` rows in `match_scorers.json` (298) cannot be measured until the `refresh-match-scorers` lane runs, and that lane is failing (`ok false`, "line 85 exited 3"). So: `s365` in `match_scorers` waits on the lane fix, and the lane fix waits on the token. The order when the token arrives: patch 2 -> patch 3 -> run `refresh-match-scorers` -> measure `s365`. `match_events.json` (189 rows) is not blocked by this; it is the file to measure after the next `refresh-match-events` run.

**Stamped so far (2026-12-17):** `build_match_events.py` and `build_match_scorers.py` (the 487), `live_job.py` (2 sites), `live_from_lane.py` (the `after or None` site), `build_match_h2h.py` (at its write, naming only the rows that carry one), `build_favorites.py` (a copy site, no source invented), `split_two_legged_ties.py` (both fields empty on a new leg), `team_key_check.py` (a copy site). Still to move: the 21 dictionary literals, most of them readers and audit scripts.

## A guard that never ran, inside the lane it was meant to guard

2026-12-17, measured on `refresh-centre` run `50030395507` (job `154226588107`), then reproduced locally.

`build_center_slim._row()` was written as `return { ...fields... }`, so the dictionary was returned on the spot and the
`assert_card_fields(row)` and `return row` below it could never execute. The guard added at 11:15 to stop the
projection dropping a field the card reads had therefore never run once, and the lane failed its unit tests on
`test_no_code_after_a_return` from that commit onward: `['scripts/build_center_slim.py:118: statement after a Return']`.

The consequence was not a red card, it was a stale one. `match_center.json` stood at `2026-12-17T09:31:15Z` while
three runs reported green, because the failing step was `Unit tests` - the build, commit and push steps never ran.
Fixed in `10e14b1e8` (`row = {` instead of `return {`), and the lane published `10:43:04Z` on the first run after it.

The same commit left three tests red in `test_the_worker_reads_a_slim_centre`, because the two fields it added to the
projection were not added to the test's expected row: the field list existed in two places. Fixed in `9c1d3365b` by
asserting `want == set(CARD_FIELDS)`, so the two lists cannot drift apart without a failure.

A guard that a test says exists, and a lane that never reaches it, are the same as no guard. The check that would have
caught it on the day is the one that did: `test_no_code_after_a_return`, which fails on code that can never run.

## #5 A guard that cannot run refuses the push, and reads as a finding

Found 2026-12-17 (parent 16:41 EET) by four tests in `tests/test_push_script.py`, each reporting `5 != 0`.

`scripts/push.sh` ran `python3 scripts/guard_content_not_lost.py --base origin/main` and treated any non-zero exit as
"this commit would remove content origin/main already carries", then exited 5. In a tree that carries no `scripts/`
directory at all - the temporary repo those tests build - `python3` exits 2 with `can't open file` and the push is
refused by a guard that never opened a file. The lane would report a content removal that does not exist, and the
four tests watching the push path were red for a reason that had nothing to do with the push.

This is the same shape as the guard rule settled the same day: a guard that cannot read its own input says WARN and
carries on; only a guard with a verdict stops the writer. Fixed in `c54dfd72`: the missing script is named on stderr
and the push continues, and the refusal path is unchanged for a guard that runs and refuses.

The general lesson is the one that keeps costing: `if ! command; then refuse` cannot tell "the check failed" from
"the check did not run". The exit code of a program that could not start is not a verdict.

## #6 A fixture with an absolute date dies in silence

Found 2026-12-17 (parent 16:41 EET) by five tests in `tests/test_the_builder_loop_records_a_score_conflict.py`,
each reporting `0 != 1`.

`CENTRE_ROW` was pinned to `2026-12-12T17:00Z`, and the builder under test takes candidates from a `--hours-back 48`
window. Five days later the row was outside the window, the loop built zero rows, and five tests failed on a loop
that was working. The code had not changed; the fixture had stopped measuring, and it kept producing a failure that
looked exactly like a defect.

Fixed in `1bf18e68`: the kickoff is three hours before the moment the test runs, and the match key, the canned API's
`startTime` and the second game's start are all built from it, so the key and the games cannot drift apart.

The rule is now a guard, `scripts/fixture_dates_are_relative.py`, with its baseline in `tests/fixture_dates.baseline`.
It is deliberately narrower than "any date older than seven days": measured on this tree, 420 test files carry a data
date older than seven days (3186 dates), and almost all of them are values in a document that a function reads and
returns - an old value is a fine value. A fixture only dies when the code under test compares its date with the
clock, so the guard reads a file only when it does both: carries an old data date and passes a window or reads a
clock. That is nine files today. They are baselined by name, counted rather than forgiven, and each one comes off by
making its date relative.

## #7 A patch that reports a change it did not apply

Found 2026-12-19 while inventorying `scripts/` (74 of 479 scripts are called by nothing; every one was executed as a
dry run). `scripts/port_subreq_patch.py` exits 1 on its own anchor check: the text it searches the deployed payload for,
`this.bump('alarms'); st.lastTickAt=now;`, "appears 0 times". The payload changed under it, and nothing told anyone.

The distinction that matters: a script that falls over is visible in a log. This one is shaped like a patch that
reports success - it prints what it would edit and exits, and a reader who trusts the exit path believes the
subrequest-budget change is in the live payload. It is not.

The same inventory found three more of the class, all outside this repo's reach: `scripts/audit_crests.py` and
`scripts/fix_centre_repairs.py` read `/downloads/*.json`, and `scripts/lineups_lane/ss_prep.py` reads
`/tmp/expected_lineups.json` - written for a machine, not for the tree, so neither CI nor a fresh checkout can run them.

The rule recorded in `scripts/README.md`: every script here is called by a lane, listed there as a manual tool with
when to run it, or a delete candidate. A patch script that is none of the three is the one that lies quietly.

## #8 A published field renamed where it is published, and the guard that read the old name

Found 2026-12-19. The worker's `live_ticks.json` payload began naming the folded 365 score
`score_365_folded_not_the_match_score` instead of `score_365_folded`, with no change in this repo: `git grep` for the
new name on `origin/main` finds it in no `.py` or `.js` file, and `scripts/live_from_lane.py` still reads
`score_365_folded` and copies each tick through as it arrives. Measured across the file's own history:

```
61be88c9f5 (14:46:27Z)  91 rows · score_365_folded not null 0 · the new name on 91 rows
f829a5691e (14:41:24Z)  91 rows · score_365_folded not null 89 · the new name on 0 rows
served /live_ticks.json?cb=… at 15:24:29Z: the old name 0 times, the new name 4 times
```

The feed gate then reported `live_ticks.json: field_lost_records - score_365_folded carried by 39 -> 0 while records
went 39 -> 91 and no row left the file`. Both statements are true: the field is not lost, it is renamed at the
publisher, and the gate compares names because names are all it has. The rows are there.

The defect is the gap between what is published and what the repo says is published: a field can be renamed in the
payload while every reader in the repo still asks for the old name, and the only signal is a counter that reads zero.
The fix belongs where the rename happened, not in the gate - but the gate's message should say "the field is absent
under this name", which is a measurement, rather than "39 rows lost it", which is a claim about the rows.

## #9 A tracked file two lanes write in the same window: `health/content_guard_allowed.json`

Found 2026-12-19. `health/content_guard_allowed.json` is tracked in this repo and `scripts/guard_content_not_lost.py`
rewrites it **after** the lane has committed, by design - its own comment says so: "the lane stages its files, asserts
nothing is left unstaged, commits, and only then calls this guard, so the file is written after the commit and can
never ride it". That leaves every lane with an unstaged tracked file at push time. While one lane is retrying, another
lane commits its own copy of the same file:

```
live-lane-mirror run 50504104583 (15:19:42Z)  wrote its copy of the record, push rejected (main had moved)
another lane's commit 87c6f81f79 (15:19:46Z)  committed its own copy of health/content_guard_allowed.json
retry 15:19:5xZ                               rebase: error: cannot rebase: You have unstaged changes
```

Seven runs failed in a row from 14:49Z to 15:19Z on that, with the build green each time: 74 tests, content guard
passed. `match_live.json` stood at `generated_utc 14:46:26Z` with twelve rows still publishing `live`, so the screen
said "live" over 36-minute-old reads.

This is not a `push.sh` defect and `push.sh` is not the right fix, though it now carries the tree (`2ed50672a1`) so a
collision no longer costs a run. The defect is two writers on one tracked file: a per-run record that every lane
appends to cannot live in the tree as a single committed file. Either it goes outside the tree (a workflow artifact,
like `/tmp/push-receipts`), or it is written once per lane under its own name (`health/content_guard_allowed/<lane>.json`)
so two lanes never write the same path. Until one of those is done, every lane keeps a tracked file dirty at push time
and the only thing standing between it and a blocked run is the rebase rescue.

## #10 The athlete id is not written on the row, so nothing downstream can key on it

Found 2026-12-19. Two published files carry scorer rows and neither reliably carries the id of the player it names:

```
match_scorers.json       1434 scorer entries · player_365_id on 38 · a Latin name on 176 · the rest Arabic only
competition_scorers.json 1369 rows           · player_id on 1172 · 197 rows in 6 competitions with none
```

Every consequence of this follows from that one fact. The photo is built from the 365 athlete id, so a row without it
has no photo to build (the photo the screen shows for those rows comes from the ys id instead, which is why the
published file has 0 rows without a photo and 197 rows with no 365 link). The name correction table is keyed by
athlete id, so a row without one can only be matched on its Arabic name - which is the name in doubt - and a match on
it would be a guess dressed as a fix. And the app cannot join a scorer to anything the athlete endpoint says.

This is the same defect in both files, and the fix is in the writers that build the rows: the id the source gave has
to be written on the row it named, before anything downstream is asked to use it. Until then, `scorer_name_corrections`
applies where an id exists (9 of its 15 entries, in `competition_scorers.json`) and cannot be applied where it does
not - `match_scorers.json`, where the 15 do not live.
