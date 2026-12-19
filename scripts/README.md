# scripts/ — every file here is one of three things

A script in this directory is either **called by a lane** (a workflow, or a script a workflow calls), **a manual tool listed below with when to run it**, or **a delete candidate**. Nothing else belongs here.

Why the rule exists: `backfill_confirmed_lineups.py` died on its first line with a `TypeError` and every `--write` run of it failed, and nobody knew — no workflow called it, no run record named it, and nothing on the tree said it existed. It passed `--help` the whole time. A `--help` that exits 0 is not evidence that a script works.

Measured 2026-12-19 on `main` (14246c6): 479 Python scripts, 405 reachable from a workflow, 74 not. Every one of the 74 was executed (dry run, no `--write`; the ones without argparse in a throwaway copy of the tree). None died with `ImportError`/`TypeError`/`KeyError`. Three other kinds of death did turn up — they are the notes on the rows below.

## To wire into a lane

| script | why it is not wired yet |
|---|---|
| `canon_unresolved_flag.py` | recomputes `canon_unresolved` from the sides and says "every cycle" in its own docstring, yet no workflow calls it |
| `check_a_status_that_says_ok_says_when.py` | refuses a status file that says `ok: true` without a time - a gate, not a tool |
| `dispatch_steps_agree.py` | compares data/dispatch_steps.json with the workflows that exist (needs GITHUB_TOKEN) |
| `guard_a_backfill_entry_that_never_became_a_row.py` | exits 1 today: an entry in data/stats_backfill.json from 2026-12-08 never became a row |
| `guard_no_new_parse_on_the_serve_path.py` | a ratchet on parsing inside the served-file layer |
| `restore_ticks_from_history.py` | rebuilds a row per fixture from live_history - the only reader that gives the 14 days a purpose |
| `split_match_events_by_key.py` | writes one shard per match so a live tab fetches one match; it has a test but no lane |
| `worker_smoke.py` | reads every route the deployed worker serves and refuses to call a deploy healthy until each answers |

## Manual tools — run by hand, when the note says

| script | when to run it |
|---|---|
| `add_a_channel_row_with_its_own_line.py` | when a channel row needs a line its feed does not give it, or a row has none and the feed states one |
| `add_a_crosswalk_pair.py` | when a ys team id and a 365scores competitor id are proven to be the same club - one pair at a time |
| `add_channel_alias.py` | when a channel is spelled a second way on a source and the row must carry both spellings |
| `apply_ss_aliases.py` | after `lineups_lane/ss_alias_grow.py` has settled entries; it writes them into data/ss_aliases.json |
| `arabic_names_from_map.py` | after the Arabic map grows and the published files still carry rule-built names (dry run prints how many) |
| `attribute_a_goal_by_containment.py` | per fixture, when a goal post names a club shorter than the centre does (`--payload`) |
| `backfill_channel_tuning.py` | after a channel gets a line the already-published documents do not carry |
| `backfill_generated_utc.py` | after a new file joins the set the app reads, to give it `generated_utc` from its own stamp |
| `build_app_readers.py` | after the app's Kotlin tree gains or loses a file the app reads (`--tree`) |
| `build_channels_frequencies.py` | to compare the registry with the published channels_frequencies.json - it is NOT that file's writer |
| `build_competition_canonical.py` | when a competition needs a canonical id so every spelling resolves to it |
| `build_player_names_worklist.py` | to see which player names the map does not hold (report only, `--write` writes the worklist) |
| `build_scorers_from_365.py` | when a fixture has no ysscores page and its goal list must come from the 365 game detail |
| `build_team_archive.py` | to refresh the cumulative archive of finished matches from 365scores (`--center`) |
| `classify_index_outside_centre.py` | to see which index rows belong to a fixture the centre does not carry (never deletes) |
| `derive_form_h2h_archive.py` | to rebuild form and head-to-head from our own archive instead of the network (`--center`) |
| `files_read_without_writer.py` | to find a JSON file the scripts read and nothing writes (slow: scans the tree) |
| `fill_ys_team_ids.py` | after a standings build leaves rows without a centre team id |
| `fix_lineup_team_ids.py` | when a published lineup side carries a club id the centre does not use (dry run by default) |
| `flag_stats_ids.py` | when a detail document's stats block may have been read from another match's page |
| `ingest_ys_probe_pages.py` | after the browser probe has read ysscores match pages, to ingest them |
| `inventory_lane_staging.py` | to see which workflow stages the whole tree or stages a path another lane builds |
| `lineups_lane/prove_sorted.py` | to prove a served eleven is in display order, band by band |
| `lineups_lane/ss_alias_grow.py` | before `apply_ss_aliases.py`, to turn the resolver's own evidence into map entries |
| `lineups_lane/ss_name_guard.py` | inside the SofaScore pass, to decide whether a SofaScore team is the club our Arabic name means |
| `lineups_lane/ss_prep.py` | to start the SofaScore pass: picks the candidates and emits the resolver script (expects /tmp/expected_lineups.json) |
| `mark_lineup_source_url_absent.py` | after a lineup file is built without a source_url, to record why instead of inventing one |
| `normalise_espn_positions.py` | after the ESPN shards are re-read, to put the tree's four position groups on them |
| `published_file_ledger.py` | to rebuild the table of every published file, its writer, reader and stamp (slow) |
| `record_the_verdict_not_the_last_line.py` | after a guard's baseline is edited by hand, to re-run every line and record verdicts |
| `redact_banned_records.py` | after a host is banned, to rewrite the published records that carry it |
| `registry_channels_not_in_layer.py` | to see which registry channels the published satellite layer does not carry, and why |
| `repair_canon_time.py` | when one file's canon times disagree with the kickoff its rows publish (`path`) |
| `repoint_a_channel_id_whose_row_was_folded.py` | after a channel row is folded into another, to repoint every reference (`--from --to`) |
| `report_player_names_coverage.py` | to see per-player-name coverage of the blocks (report only) |
| `reread_stat_conflicts.py` | when stat rows say `conflict` and the sources can settle them |
| `resolve_competition_strings.py` | to see what the follow filter resolves each competition string to |
| `set_a_lane_cadence.py` | to change one lane's dispatch cadence in the deployed payload (`--payload --lane --every`) |
| `tests_for_the_files_i_changed.py` | before a push, to run the tests that own the files the branch changes |

## Delete candidates — archived on 2026-12-19, kept, not deleted

| script | why it is dead |
|---|---|
| `apply_channels_audit_20261214.py` | the 2026-12-14 audit was applied; it now refuses (REFUSED: beinsportsxtra8) |
| `apply_dispatch_guard_patch.py` | a one-off patch onto the dispatch guard; the change is in the repo now |
| `apply_goal_marker_patch.py` | a one-off patch that moved a source marker out of a scorer name |
| `apply_team_id_correction.py` | a one-off correction; it now refuses (ambiguous_names.row_bound). publish_stamp.py is its only referrer |
| `audit_crests.py` | reads /downloads/match_channels.json - written for a machine, not for this repo |
| `backfill_goal_names_from_centre.py` | its own docstring says One-time; it reports "nothing to write" |
| `build_team_crosswalk.py` | built player_stats/team_crosswalk.json once; nothing reads it |
| `fix_centre_repairs.py` | reads /downloads/match_center.json; the two repairs it names are done |
| `give_every_published_file_a_dispatch_path.py` | a one-off patch (needs --payload); the paths are in the workflows now |
| `measure_h2h_form_defects.py` | measured two defects that were then repaired; the measurement is empty today |
| `measure_id_prefix_mismatch.py` | measured a prefix mismatch that was repaired; nothing reads the result |
| `merge_postponed_duplicates.py` | retires 0 rows today - the duplicates it was written for are gone |
| `migrate_clock_zone_name.py` | a one-time schema migration (clock_zone -> source_display_zone), 3 files considered |
| `pin_evidence.py` | a module with no main block and no importer |
| `player_crosswalk.py` | a one-off 365 -> FotMob player crosswalk; no consumer |
| `port_cache_off_for_served_files.py` | a one-off port of the no-cache rule; it applied its 8 edits |
| `port_subreq_patch.py` | BROKEN: its anchor is absent from the payload ("appears 0 times"), so it reports a change it did not make |
| `publish_stamp.py` | its docstring calls it a deprecated shim; the rule lives in scripts/feed_stamp.py |
| `record_the_rows_dropped_before_the_ledger_existed.py` | a one-time ledger backfill; delete after one run |
| `repair_form_absence.py` | stamped the rows short a form block; a dry run writes nothing today |
| `repair_h2h_rows.py` | repaired the two h2h defects; a dry run writes nothing today |
| `repair_prefix_and_duplicate.py` | reports "nothing to repair" - the two rows it named are fixed |
| `republish_form_rows.py` | republished form rows that the lane now builds; a dry run writes nothing |
| `run_full_suite.py` | a second suite runner; suite.yml uses scripts/run_tests.py |
| `worker_allowlist_gap.py` | a report with no consumer; the allowlist lives in the worker |
| `worker_source_slice.py` | a helper for tests that no test imports today |
| `ys_backfill_past.py` | one deliberate backfill; it has run (36 fixtures) |

## Slow, not stuck

These three take longer than 45 s on a full tree. They are not hung: `files_read_without_writer.py`, `published_file_ledger.py`, `run_full_suite.py`.

## Scripts written for a machine, not for this repo

`audit_crests.py` and `fix_centre_repairs.py` read `/downloads/*.json`; `lineups_lane/ss_prep.py` reads `/tmp/expected_lineups.json`. They cannot run in CI as written and are on the delete list.


## Where the delete candidates went (2026-12-19)

The owner's rule is to ask before deleting, so nothing was deleted. Two things happened instead.

**Moved to `scripts/archive/` — 10 files.** Nothing calls them and no test imports them, so moving them cannot redden
anything. Each carries the header `# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.`
* `build_team_crosswalk.py`
* `fix_centre_repairs.py`
* `measure_h2h_form_defects.py`
* `merge_postponed_duplicates.py`
* `port_cache_off_for_served_files.py`
* `port_subreq_patch.py`
* `repair_form_absence.py`
* `repair_h2h_rows.py`
* `worker_allowlist_gap.py`
* `ys_backfill_past.py`

**Archived in place — 16 files.** These carry the same header with one difference: a test imports them, so moving them
to `scripts/archive/` would break the suite. They stay where the test finds them and the header says why. To move one
of these, move its test in the same commit.
* `apply_channels_audit_20261214.py`
* `apply_dispatch_guard_patch.py`
* `apply_goal_marker_patch.py`
* `apply_team_id_correction.py`
* `backfill_goal_names_from_centre.py`
* `give_every_published_file_a_dispatch_path.py`
* `measure_id_prefix_mismatch.py`
* `migrate_clock_zone_name.py`
* `pin_evidence.py`
* `player_crosswalk.py`
* `publish_stamp.py`
* `record_the_rows_dropped_before_the_ledger_existed.py`
* `repair_prefix_and_duplicate.py`
* `republish_form_rows.py`
* `run_full_suite.py`
* `worker_source_slice.py`

**One correction to the 2026-12-19 inventory.** `audit_crests.py` was listed as broken because it died on
`/downloads/match_channels.json`. It was fixed in the tree the same day - the paths are arguments now (`--channels`,
`--out`) and a missing input is exit 3 with `NOT MEASURED`, not a traceback. It is a manual tool, and it runs:
measured 2026-12-19 20:23Z against `match_channels.json`, 350 crests, two not square.


## The sixteen `guard_*.py` files that had no line in the guards lane (2026-12-19)

`scripts/guard_callers.py` exists so that "a guard nobody calls is not a guard, it is a file" cannot happen. Its
pattern was `_guard.py$`, `check_*`, `assert_*` - so a guard named with the `guard_` prefix was not a guard as far as
it was concerned. Sixteen of them had no line in `guards.yml` or `guards-worker.yml`. Each was run once, bare, on
b0fd80566.

**Added to the GUARDS list - 13.** Ten measured rc=0: `guard_a_row_says_what_it_carries` (0.2s),
`guard_content_not_lost` (0.8s), `guard_crosswalk_is_fresh` (0.1s), `guard_lineups_are_not_frozen` (1.2s),
`guard_lineups_dispatch_result` (0.2s), `guard_no_absent_reason_with_a_value` (1.1s),
`guard_no_new_refused_derived_values` (0.1s), `guard_no_unmarked_goal_mismatch` (1.0s), `guard_score_check_is_fresh`
(0.1s), `guard_workflow_lines_not_removed` (0.3s).

Three are red on purpose, and the lane reports them until the thing they name is fixed:
* `guard_commentator_attempts` (1.1s) - `never_attempted` grew from 0 to 133: a fixture nobody opened a page for.
* `guard_latin_digits` (3.7s) - 3 fields in `news.json` carry Arabic-Indic digits; `sweep_latin_digits.py --write` is the fix.
* `guard_the_served_file_is_the_one_in_the_repo` (12.2s) - `competition_standings.json` is 150.1 minutes old past a
  60-minute line (3 writes missed), `competition_scorers.json` 126.7 minutes past 55 and its lane has stopped.

**Not added - 3, with the reason in the SKIP block of `guards.yml`.** `guard_baseline` and `guard_verdict` are
libraries that other guards import, not scripts; run bare they only prove they import. `guard_expected_lineups` takes
`--built` and `--published` and exits 2 without them.

The pattern in `guard_callers.py` is widened to `^guard_[a-z_]+\.py$` in the same change, and the file exits 0.


## `guards.yml` is information, not a gate - and these are the guards that are the only guard for something

Measured 2026-12-19 on b0fd80566. The lane holds 71 guard lines. Nothing in the repo reads its result: no workflow
triggers on it, no script reads "guards report", and the lane's own header says "This lane is a REPORT, not the gate".
The header also names the gate it points at - `guards-tests.yml` - and that file exists in neither this repo nor the
private source repo, so the sentence points at nothing.

The rule from here: a guard that protects a published file belongs in the lane that writes that file, where a red
stops the publish. A guard that protects a shape or a contract belongs in a gate. A guard that stays in `guards.yml`
is a number somebody reads, and this table is the record of which ones are still only that.

**29 of the 71 are the only guard for at least one file they name** (a static read of each guard's own file
references; a baseline file counts as a file, so this is an upper bound rather than a defect count). Each of them is
information until it moves:

| guard | the file it is the only guard for |
|---|---|
| `assert_content_age.py` | `extra.json` |
| `canon_writer_guard.py` | `club_name_aliases.json` |
| `check_a_build_does_not_write_the_tree.py` | `satellite_coverage.json` |
| `check_a_status_that_says_ok_says_when.py` | `match_scorers_status.json` |
| `check_centre_channels_are_in_the_channel_file.py` | `channel_early_reads.json` |
| `check_every_lineup_file_is_indexed.py` | `2026_11_29_01_30_ys_867280_ys_1427963.json`, `lineup_shards_out_of_scope.json` |
| `check_every_written_file_has_a_reader.py` | `orphans_baseline.json`, `prayer_times.json`, `predicted_lineups_history.json` |
| `check_layer_freshness.py` | `ys_day_layer.json` |
| `check_no_livefeed_card_snapshot.py` | `livefeed.json`, `livefeed_card_snapshot_baseline.json` |
| `check_provenance.py` | `provenance.json` |
| `check_read_windows.py` | `commentator_absent.json`, `commentator_reads.json` |
| `check_row_provenance.py` | `match_satellite_baseline.json`, `row_provenance_baseline.json` |
| `check_update_manifest.py` | `files.json` |
| `guard_a_backfill_entry_that_never_became_a_row.py` | `stats_backfill.json` |
| `guard_a_row_says_what_it_carries.py` | `other.json` |
| `guard_announced_needs_a_name.py` | `announced_name_baseline.json` |
| `guard_channel_state_describes_the_channel.py` | `channel_state_baseline.json` |
| `guard_content_not_lost.py` | `channel_listing_layer.json`, `channel_merge_log.json`, `content_guard_allowed.json` |
| `guard_duplicate_name.py` | `arabic_names_by_id.json`, `duplicate_name_baseline.json` |
| `guard_lineups_are_not_frozen.py` | `lineups_freeze.json` |
| `guard_lineups_dispatch_result.py` | `lineups_dispatch.json` |
| `guard_no_new_refused_derived_values.py` | `derived_fields_dropped.json` |
| `guard_regressions.py` | `b.json` |
| `guards_gated_behind_a_flag.py` | `guards_report_modes.json` |
| `lane_failure_guard.py` | `refresh_lineups_gate.json` |
| `publish_guard.py` | `dispatch_steps.json` |
| `scope_record_guard.py` | `scope_dropped_channels.json` |
| `served_readers_guard.py` | `served_readers_evidence.json` |
| `state_contract_guard.py` | `state_contract.json` |

Three were moved out on the same day, because each had gone red on its first real run:
`guard_latin_digits` to `refresh-news-ticker.yml` (it stops the push), `guard_commentator_attempts` to
`refresh-commentators.yml`, and `guard_the_served_file_is_the_one_in_the_repo` to `freshness-gate.yml`.
