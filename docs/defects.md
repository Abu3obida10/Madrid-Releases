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
