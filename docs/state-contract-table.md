# Published files and their state (measured 2026-12-11, commit `5f5737c`)

This is the table §1.1 of `docs/state-contract.md` refers to. Every published file in scope, the state-bearing
fields it carries today, how many distinct values those fields hold, whether it carries a bare `state` or
`status`, how many provenance or reason fields hold free text rather than a record, and the stage it migrates in.

Method: parsed every root `*.json` plus `health/*.json`, walked four levels, counted every field whose name ends
in `state`/`status`/`absent`/`probed` (or `_state`/`_status`/`_absent`/`_evidence`) with a scalar value, and every
`*_evidence`/`*_source`/`*_reason` holding more than 40 characters. Reproduce it with `scripts/state_table.py`, added in stage 2 with the guard.

> A note on this table's method, 2026-12-11: the four-level walk above missed `access_evidence` entirely in
> `match_satellite_verified.json` (it sits at `matches[].broadcasts[].access_evidence`, and the column read 0 over
> 805 sentences). The 805 in the row and in defect 7 was measured by a direct walk of the broadcast rows. A
> counting method is a claim about its own reach, and this one's reach was wrong.

## 1. The seven defects this contract answers, with the number measured today

| # | defect | measured 2026-12-11 on `5f5737c` | clause |
| --: | --- | --- | --- |
| 1 | `join_gap: 0` and `stats_fields_withheld_this_run: 0` green over empty rows | `match_stats.json`: 41 rows with empty `stats`, **40 with no `stats_absent`**; the file's own counters read `stats_empty: 86`, `stats_empty_unrecorded: 85` | §6.2, §7.2 |
| 2 | a row claiming a live read it cannot have made | `match_center.json`: **29 rows** `state: preseeded_from_channels` with `score_read_minutes` 1238 to 1418 on matches finished the day before, `read_at_utc` today | §5.5 |
| 3 | a guard writing the tree it guards | `check_match_satellite.py` wrote `data/satellite_coverage.json` on every run (fixed in the tree today by another lane; **no writer owns that file now**, so the comparison is frozen) | §10.2, §10.3 |
| 4 | a guard green on an empty list | `check_lane_steps.py` returned 0 over a missing `data/lane_steps/` (fixed in the tree today: it now fails and names the nine expected steps) | §7.2 |
| 5 | a test asserting a total over half-drawn data | not in `tests/` on `5f5737c`: the assertion lives in the build lane's tree and has not been committed, because a build does not push a red test. Confirmed by the main agent 2026-12-11. The clause is §7.1 | §7.1 |
| 6 | windows that do not cover the same set | two files, two different window sets. `scripts/build_match_details_feed.py`: id resolve window 10 days (`ID_RESOLVE_WINDOW_DAYS = 10`), refresh window 6 hours (`REFRESH_WINDOW_HOURS = 6`). `scripts/build_match_stats.py`: id horizon 3 days (`WINDOW_PAST_DAYS = 3`), backlog 24 hours (`BACKFILL_WINDOW_H = 24`), per-run cap 60 (`FINISHED_BACKLOG_PER_RUN = 60`). Neither file writes any of them into the published file. `match_stats.json` publishes 16 `no_fotmob_id` and 2 `outside_read_window`; `match_team_numbers.json` publishes **531** rows `head_to_head_absent: "not_probed"` with no reason | §8 |
| 7 | a status file green through failed publishes | `health/news_status.json` today: `ok: true`, `reason: build_ok`, `degraded: true`, `degraded_reasons: {not_publishable: 1, channel_silent: 4, paused: 2}` | §7.3 |

## 2. The vocabulary ills, with the rows that carry them

| ill | measured |
| --- | --- |
| one word, two meanings in one row | `match_center.json`: `state: not_started` on **424** rows, `status: not_started` on **467**, same word, different counts, same row |
| the state names the source | **155** rows: `single_source_filgoal_only` 49, `single_source_ys` 47, `single_source_ysscores_no_filgoal_row` 43, `single_source_365scores` 4, `single_source_filgoal` 1, `single_source_ysscores` 1, `single_source_cafonline` 1, `seeded_from_channel_scored` 1 |
| the correctly spelled state carries nothing | `single_source` bare: **9** rows, no source |
| five labels for "not from a full read" | **91** rows: `appended_by_mirror` 31, `preseeded_from_channels` 30, `seeded_from_channel` 17, `ticks_fill_only` 12, `seeded_from_channel_scored` 1 (plus `stub_channel_only` 21 and `stub_saudi_fd` 4 in `match_live.json`) |
| the field that should prove the source is prose | `match_satellite_verified.json`: **805** `access_evidence` strings, 521 of them starting `channels_frequencies.json: …`; 14 distinct wordings, none recountable by a guard. S5a turns all 805 into records (805/805 after the rebuild, 0 sentences) |
| absence words spread across files | 22 files carry **2,199** `*_reason` values, most of them sentences |

## 3. Every published file

| file | state-bearing fields | distinct values | fields | bare `state`/`status` | free-text provenance/reason fields | top-level numeric counters | stage |
| --- | --- | --: | --: | --- | --: | --: | --- |
| `channel_alias_ar.json` | status | 3 | 1 | yes | 0 | 0 | S5 |
| `channel_merge_log.json` | - | 0 | 0 | no | 0 | 2 | S5 |
| `channel_sat_map.json` | status | 2 | 1 | yes | 0 | 0 | S5 |
| `channel_ys_layer.json` | channel_state | 2 | 1 | no | 0 | 1 | S5 |
| `channels_frequencies.json` | status | 1 | 1 | yes | 0 | 0 | S5 |
| `competition_ids_canonical_map.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `competition_scorers.json` | status | 3 | 1 | yes | 3 | 1 | S6 |
| `competition_standings.json` | status | 4 | 1 | yes | 28 | 1 | S6 |
| `competition_standings_dedup.json` | status | 5 | 1 | yes | 28 | 0 | S6 |
| `crests_by_id.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `crests_extra.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `cup_panels.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `cup_panels_rendered.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `cycle_decisions.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `cycle_stamp.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `ds_cards.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `ds_history.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `ds_tables.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `expected_lineups.json` | ss_state, state, status | 8 | 3 | yes | 0 | 0 | S6 |
| `family_only_rows.json` | channel_state | 1 | 1 | no | 0 | 1 | S5 |
| `favorites_fixtures.json` | commentator_state, status | 4 | 2 | yes | 8 | 1 | S6 |
| `fixture_layer.json` | kickoff_state, map_kickoff_state | 4 | 2 | no | 1 | 0 | S6 |
| `frequencies.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `kickoff_map.json` | arbkoora_state, kickoff_state, single_source_state, status | 7 | 4 | yes | 1 | 4 | S6 |
| `league_scorers.json` | status | 5 | 1 | yes | 0 | 1 | S6 |
| `league_scorers_ar.json` | - | 0 | 0 | no | 0 | 2 | S6 |
| `league_scorers_eg.json` | status | 1 | 1 | yes | 0 | 1 | S6 |
| `league_table_map.json` | state, status | 6 | 2 | yes | 0 | 1 | S6 |
| `leagues.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `lineups_index.json` | state | 1 | 1 | yes | 0 | 2 | S6 |
| `live_news.json` | status | 2 | 1 | yes | 0 | 1 | S6 |
| `live_ticks.json` | lane_state, score_state, status | 4 | 3 | yes | 0 | 3 | S6 |
| `match_alerts.json` | state | 1 | 1 | yes | 0 | 6 | S6 |
| `match_center.json` | channel_state, coach_away_ar_absent, coach_home_ar_absent, commentator_page_state, commentator_state, commentator_state_absent, goals_state, kickoff_slot_state, kickoff_state, referee_ar_absent, round_ar_absent, said_by_absent, score_source_state, scorers_state, stadium_ar_absent, state, status | 50 | 17 | yes | 228 | 3 | S3 |
| `match_channels.json` | channel_state, commentator_state, match_state, status | 14 | 4 | yes | 34 | 1 | S5 |
| `match_events.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `match_h2h.json` | state | 2 | 1 | yes | 0 | 1 | S6 |
| `match_live.json` | kickoff_state, state, status | 12 | 3 | yes | 1 | 2 | S3 |
| `match_satellite.json` | channels_read_status, channels_state, state, status | 17 | 4 | yes | 0 | 0 | S5 |
| `match_satellite_verified.json` | status | 2 | 1 | yes | **805 → 0** (S5a) | 1 | S5 |
| `match_scorers.json` | scorers_state | 1 | 1 | no | 0 | 1 | S6 |
| `match_stats.json` | state, stats_state | 8 | 2 | yes | 10 | 1 | S4 |
| `match_table.json` | state | 3 | 1 | yes | 11 | 1 | S6 |
| `match_team_numbers.json` | head_to_head_absent, state | 5 | 2 | yes | 220 | 1 | S6 |
| `mobile_channels.json` | http_status | 1 | 1 | no | 0 | 0 | S5 |
| `news.json` | absent, lineup_absent, state | 12 | 3 | yes | 0 | 9 | S6 |
| `pair_overlay.json` | commentator_state | 2 | 1 | no | 0 | 0 | S6 |
| `pair_overlay_v4_delta.json` | commentator_state | 1 | 1 | no | 0 | 0 | S6 |
| `pair_overlay_v6_state.json` | commentator_state | 1 | 1 | no | 0 | 0 | S6 |
| `player_names_ar.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `sat_feeds.json` | status | 1 | 1 | yes | 0 | 0 | S5 |
| `schedule_merge_dec4_7.json` | state, status | 7 | 2 | yes | 8 | 4 | S6 |
| `sources.json` | state | 4 | 1 | yes | 0 | 0 | S6 |
| `state.json` | - | 0 | 0 | no | 0 | 2 | S6 |
| `team_country.json` | - | 0 | 0 | no | 0 | 3 | S6 |
| `team_name_map.json` | status | 2 | 1 | yes | 0 | 2 | S6 |
| `team_stats.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `ys_365_crosswalk.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `ys_lineups_history.json` | lineup_status | 3 | 1 | no | 0 | 0 | S6 |
| `ys_names.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `health/baseline.json` | absent | 1 | 1 | no | 0 | 1 | S6 |
| `health/channels_scope_baseline.json` | - | 0 | 0 | no | 0 | 2 | S6 |
| `health/commentator_reads.json` | - | 0 | 0 | no | 0 | 2 | S6 |
| `health/health.json` | absent, files_absent, probed, status | 5 | 4 | yes | 0 | 2 | S6 |
| `health/history.json` | - | 0 | 0 | no | 0 | 2 | S6 |
| `health/news_status.json` | - | 0 | 0 | no | 0 | 8 | S6 |
| `health/player_names_ar.json` | state | 1 | 1 | yes | 0 | 2 | S6 |
| `health/publish_integrity.json` | - | 0 | 0 | no | 0 | 1 | S6 |
| `health/stamp_audit_history.json` | - | 0 | 0 | no | 0 | 3 | S6 |

## 4. What the columns mean for the migration

* **bare `state`/`status` = yes** means the file must be split before it can be marked `state_contract: "1"`.
  There are no exceptions: a bare name is what let one word carry a lifecycle, a provenance and a source in the
  same row.
* **free-text provenance/reason fields > 0** means the file holds sentences where §5.2 wants a record. The
  count is the number of fields, not of rows; the rows are in §2 above for the files that matter.
* **top-level numeric counters** is the number of counters the file publishes, each of which has to be
  recomputable under §7.1 before the file can be marked.
* A file with none of the three columns set is already shape-compliant and only needs its marker.
