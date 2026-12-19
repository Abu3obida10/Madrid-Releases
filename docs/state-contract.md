# The publish-state contract (v1)

Draft for review, 2026-12-11. Nothing in `scripts/` implements this yet. Stage 1 is the dictionary module
(`scripts/published_state.py`); no published file changes until the contract is reviewed.

Every defect measured on 2026-12-11 is one defect: **a published value that says "fine" without a measurement
behind it.** The counters were green over forty empty rows, a row claimed a live read it could not have made, a
guard returned 0 over an empty list, a status file said `ok: true` through nine failed publishes. This contract
is the single rule that every published file answers to, so the next defect of that family is caught by the
file's own shape rather than by somebody noticing.

Read it with `docs/state-contract-table.md` open: that table names every published file, the state fields it
carries today, and the stage it migrates in.

---

## 1. Scope (§S)

1.1 Every JSON file this repo serves: the root `*.json` files registered in `scripts/make_state.py` `MAIN`, plus
`health/*.json`. Measured 2026-12-11 at commit `5f5737c`: **80 files**. **42** of them carry at least one
state/absence field; counting the provenance and reason fields as well, they hold **97 distinct state-bearing
field names** and **735 distinct (field, value) pairs**. Twenty-three of those names appear in more than one file, and
fifteen of them carry a different value set in each.

1.2 `state.json` is the index of those files, not served data. It is governed by §9.

1.3 A file that is in scope and has no `state_contract` marker is **not migrated**. That is a recorded fact, not a
pass: `state.json` counts both sides (§9.2), so the number moves in front of people every cycle.

---

## 2. Three axes, never mixed (§X)

A published row can say three different things about a field. Today one field name carries all three:

| axis | question it answers | example |
| --- | --- | --- |
| **value** | what is it | `finished`, `2-1`, `beIN 1` |
| **absence** | why is there no value | `no_source_id`, `outside_window` |
| **provenance** | which read produced it | `365scores /ar/match/… read 14:38Z` |

2.1 **One field carries one axis.** Measured violation: `match_center.json` `state` holds `not_started` (424 rows,
a lifecycle value), `single_source_ys` (47, provenance), `preseeded_from_channels` (30, how the row arrived), and
`single_source_cafonline` (1, provenance that also names the reader). Four meanings, one name.

2.2 **A lifecycle word is never a state word.** `not_started` is what the match is, not why a field is empty. The
lifecycle vocabulary is closed and lives in the dictionary (§4.3).

2.3 **A state describes what happened, not what was intended.** A row nobody read says `none`, and a row read
from one source says `single_source`, even when we are confident a second source will agree. A state that
describes an expectation is a state that will be right later and wrong now, and a reader cannot tell which one
they are looking at.

2.4 **Provenance is never a sentence.** A `source` value that reads like prose (`"channels_frequencies.json:
satellite li…"`, 521 rows in `match_satellite_verified.json`) is not a source, because nothing can check it.
Provenance is a record (§5).

The evidence field is the same rule (S5a). Measured 2026-12-11 on the served tree: `match_satellite_verified.json`
carried **805** `access_evidence` values, all of them sentences, in **14** distinct wordings - and no guard could
recount one of them, because a sentence has nothing to recount. The record is now

```json
"access_evidence": {"reader": "channels_frequencies", "read": "channels_frequencies.json",
                    "read_at_utc": "2026-12-11T15:00:00Z",
                    "looked_up": {"key": "beinsports", "matched_by": "channel_id"},
                    "state": "tuned", "witnesses": 2}
```

and for a row with no tuning line, `state` is one of the six with a reason code from the same closed list:
`app_only_channel` and `terrestrial_channel` (the channel is not on a satellite by nature), `no_publishable_line`
(lines exist, none carries a recorded source), `no_satellite_line` (the feed looked and found none), and
`no_registry_id` under `no_source_id` (no id and no name in the registry - we had nothing to ask with). The old
sentence is not thrown away: it moves to `detail`, where §3.5 allows it. Measured after the change, rebuilding the
same file from the same inputs: **805 rows, 805 records, 0 sentences** - `tuned` 672, `app_only_channel` 105,
`no_registry_id` 13, `no_satellite_line` 7, `terrestrial_channel` 5, `no_publishable_line` 3, and the four
counters (`access_evidence_records`, `_prose`, `_unconverted`, `_unmapped`) recomputed from the file by the
guard.

---

## 3. The absence dictionary (§A)

Exactly six words, one meaning each, one name each. They are defined once in `scripts/published_state.py` and
imported. No file re-spells them, and no file adds a seventh.

| state | meaning | the positive test | it replaces (measured today) |
| --- | --- | --- | --- |
| `absent` | The source was read and states there is nothing. A stated negative, or an item the source does not cover at all. | the page carries a block that says none, or the source's own scope excludes the item | `not_published` (338), `not_published_yet` (192), `not_announced_yet` (91), `source_publishes_no_commentator` (73), `page_has_no_referee` (53), `not_announced` (28), `page_has_no_broadcast_block` (14), `not_listed` (70), `page_has_no_stadium` (6), `not_played` (1) |
| `not_read` | A read was due for this item and did not happen, or it happened and failed. | a request was issued and returned an error, a block, or an unparseable body | `not_read` (61), `not_checked` (140), `unreadable` (59), `could_not_read` (27), `fotmob_unreadable` (1), `page_read_failed` (5), `source_not_currently_readable` (2), `http_404`/`403` reason strings (51) |
| `not_probed` | No read was ever issued for this item. Nobody tried. | no request exists for this item in any cycle we can see | `not_probed` (327), `not_attempted` (222), `not_checked` (where nothing was ever issued), `not_in_this_run` (5) |
| `no_source_id` | We hold no id that addresses the source for this item, so no read can be issued. | the reader could not build a URL, because the id is missing | `no_fotmob_id` (16), `no_link` (5), `no-source` (59), `no_source_id` |
| `outside_window` | The item is addressable and readable, and sits outside the window this lane reads. | a window is declared and this item's time falls outside it | `outside_read_window` (2), `outside_window`, `beyond_backlog`, `older_than_window` |
| `no_data_at_source` | The read succeeded and the source returned an empty payload where data was expected. | the tab/array exists and is empty | `no_rows` (82), `stats_empty` (86), `empty_payload`, `zero_rows`, `no_data` |

3.1 **Boundaries, so no two readers classify one case differently.**

* `absent` vs `no_data_at_source`: did the source *state* the absence, or just return nothing? A page that says
  "no referee appointed" is `absent`. A stats tab that answers with an empty array is `no_data_at_source`.
* `not_read` vs `not_probed`: was a read **issued**? Issued and failed is `not_read`. Never issued is `not_probed`.
* `no_source_id` vs `not_probed`: no id is `no_source_id`. A probe is impossible, not skipped, and saying
  "not probed" would send a reader to re-run a lane that cannot run.
* `outside_window` vs `not_probed`: a window that names the item makes it `outside_window`. No decision at all is
  `not_probed`. The difference is whether a person can point at the rule that skipped it.
* `absent` vs a value: `zero_zero` (19 rows in `match_center.json`) and `not_started` (424) are values. A 0-0 draw
  is a score, and a match that has not kicked off is a lifecycle.

3.2 **Precedence.** When more than one applies, the first that holds wins, in this order:
`no_source_id` > `outside_window` > `not_probed` > `not_read` > `no_data_at_source` > `absent`.
The order is structural-first: the reasons a read cannot exist outrank the reasons it failed, which outrank what
the source answered.

3.3 **Level two: reason codes.** The six say why there is no value. They are too coarse to act on, so every
absence also carries a **reason code** from a second closed list in the same module, each mapped to exactly one
state:

```
absent            source_states_none · page_has_no_block · out_of_scope · not_published_yet · no_arabic_form
not_read          http_403 · http_404 · http_5xx · timeout · unparseable · reader_crashed · blocked · read_failed · unwitnessed
not_probed        no_probe_issued · lane_does_not_probe · retired_lane
no_source_id      no_fotmob_id · no_ys_id · no_registry_id · no_page_link
outside_window    before_read_window · after_read_window · beyond_backlog
no_data_at_source empty_payload · zero_rows · tab_missing
```

3.4 **The retry hint is a field, not a seventh word.** "The source has not published yet" is a *reason*
(`not_published_yet`) under `absent`, never a new absence. What to do next is a separate closed field,
`retry_hint`: `after_kickoff` · `next_cycle` · `after_publish` · `after_window_opens` · `never`. A seventh word
is the first step of the same slide this contract exists to stop: every new source would ask for its own.

3.5 Free text is allowed only in a `detail` field beside the code, never as the record. Today 22 files carry
2,199 `*_reason` values, most of them English or Arabic sentences, and a sentence cannot be counted, compared
between cycles, or asserted by a guard.

---

## 4. Naming (§N)

4.1 **No bare `state` and no bare `status`.** A field name says what it describes: `match_status`,
`stats_state`, `channel_state`, `provenance_state`. Measured today: bare `state` appears in 21 files (12,726
occurrences) and bare `status` in 25 files (10,325), with different meanings in each. `match_center.json` carries
both, and 424 rows say `not_started` in one and 467 in the other, two numbers for one word in one row.

4.1b **`status` is the lifecycle's name, in every file.** Decided 2026-12-11 (owner): the channels lane's
`matches[].status` becomes **`kickoff_time_sources`** - the axis is how many sources agree on the kickoff time, its
values come from the §4 dictionary (`single_source` · `two_source` · `confirmed` · `conflict` · `no_source`), and
`status` stays the lifecycle's name alone. `kickoff_state` stays a separate field: it answers a different question
(is there a time at all), and folding the two together loses the distinction between "no time" and "one source"
(§4.6). Open item, recorded not fixed: `build_favorites.kickoff_agreement` (`agree`/`disagree`/`unknown`) is the same
axis under a third name with a different vocabulary, and no new field may take that name. A field whose meaning is "how well the kickoff time is
corroborated" is not a `status`, even in a file that has no lifecycle in it: the dictionary registers `status` as the
lifecycle vocabulary (§4.4), so a guard that applies the dictionary to `match_channels.matches[].status` refuses 779
correct rows, and the reader who learns `status` in one file learns it wrong in the other. Measured 2026-12-11:
`match_channels.json` carries `matches[].status` = `single-source`/`confirmed` (779 rows), and the same file carries
`kickoff_agreement` and `kickoff_state` - three fields for kickoff corroboration, and one of them named after the
lifecycle it is not. The rename is its own stage: the three fields do not hold the same vocabulary (the centre's
`kickoff_state` says whether a time exists, `build_favorites` writes `kickoff_agreement` as
`agree`/`disagree`/`unknown`), so merging them is a decision about meaning, not a rename.

4.2 **One meaning, one spelling.** `single_source` and `single-source` are one word (1,695 + 3,608 rows today).
`single_source_ysscores` and `single_source_ysscores_no_filgoal_row` are one meaning with a source name welded on.
The dictionary module holds the spellings; a file that invents a variant fails §11.4.

4.3 **A state never names a source.** `single_source_365scores` (4), `single_source_cafonline` (1),
`single_source_ys` (47), `single_source_filgoal_only` (49), `single_source_ysscores_no_filgoal_row` (43): every
new source adds a state. The source is a field (`source.reader`), and the state is `single_source`. The nine rows
that carry bare `single_source` are the only ones with no source at all: the one state spelled correctly is the
one that carries no information.

4.4 **Lifecycle vocabulary** (closed, one list, in the dictionary): `scheduled` · `live` · `finished` ·
`postponed` · `cancelled` · `abandoned` · `unknown`. `not_started` becomes `scheduled`, and the Arabic `لم تبدأ`
(168 rows) is a display string, never a state.

4.5 **"Not from a full read" is one word.** `seeded_from_channel` (17), `preseeded_from_channels` (30),
`appended_by_mirror` (31), `ticks_fill_only` (12), `seeded_from_channel_scored` (1), `stub_channel_only` (21),
`stub_saudi_fd` (4): five labels for one thing, and none of them says what the read was. One word,
`provenance_state: carried`, plus the read record that carried it (§5.4).

4.6b **Two axes, two fields, even when both are about the kickoff.** `kickoff_time_sources` says how many sources
agree on the time; `kickoff_state` says whether a time exists at all (`time_unread`, `corroborated`,
`not_announced`). Merging them into one word would make "nobody has read a time" indistinguishable from "one source
states a time", which is the difference between `no_data_at_source` and `single_source` - two different answers to two
different questions.

4.6 **A per-field vocabulary may exist, and it may not contain an absence word.** A parse state such as
`scorers_state: parsed / needs_review / not_parsed` is a value-quality vocabulary, not an absence, and it is
registered per field in the module. `not_parsed` (12) must become `not_read` with a reason code if the page was
never parsed because it could not be read, or stay a quality value if the parse ran and is doubtful.

---

## 5. Provenance: the source is the read that produced the value (§P)

5.1 `source` describes **the read that produced the value**, never the read that was supposed to produce it. The
rule is enforced in code, not in this document: a value cannot be written without a read record, and the guard
re-derives the record from the row (§11.1).

5.2 A read record is an object, never a string:

```json
"source": {"reader": "365scores", "url": "https://www.365scores.com/ar/football/match/…",
           "read_at_utc": "2026-12-10T18:04:11Z", "cycle": "2026-12-10T18:03:00Z", "http": 200}
```

5.3 `reader` comes from a closed registry of readers in the module (one name per script or feed). A value's
reader must be a reader that can produce that kind of value: the registry declares what each reader emits.

5.4 **Carried is declared.** A value copied from an earlier cycle carries the earlier cycle in `cycle` and the row
carries `carried_from`. Measured case: `match_center.json` rows whose `values.*.value_state` is `stale` with
`value_age_hours: 109.4`. The value is legitimate; presenting it as this cycle's read is not.

5.5 **A read cannot produce what its own timestamps contradict.** The measured case: 29 rows in
`match_center.json` carry `state: preseeded_from_channels`, `score_read_minutes: 1418`, and a `read_at_utc` of
today, on a match that finished yesterday. A score read 1,418 minutes after kickoff is a result read, not a live
read, and the row must say so: `source.reader: result-page`, not a live feed.

5.6 `read_at_utc` is never after the file's `generated_at`, and always inside the file's declared read window
(§8).

5.7 **A value this pipeline computed names where it came from, on the row.** Owner 2026-12-19 (parent 16:37
Cairo): «خليها عُرف في كل حقل محسوب» - a value that was derived rather than read is not a read, and a reader who
cannot tell the two apart will take a measurement for a witness. Two spellings, one rule:

* a marker in `derived_markers[]` carries `derived_from`, and the vocabulary says what kind of derivation it was:
  `status_change` (the lane turned HT, so half-time was inferred), `file_clock` (the input is the file's own
  `generated_utc`, not a read - e.g. a delayed row aged past its window, `scripts/live_from_lane.py`
  `age_a_delayed_row_past_its_window`);
* a row field carries `<field>_derived_from`, e.g. `channel_ar_derived_from: channels[0]`,
  `commentator_ar_derived_from: commentators[] agree on one name`.

The measured case that made this a rule: five rows in `match_live.json` said `scheduled`/`delayed` at a file stamp
199 minutes after their kickoff, because the word was only ever re-tested on a read that had stopped happening. The
value was derived from the clock and nothing on the row said so.

---

## 6. Every absence has a reason (§R)

6.1 A field that is empty carries an absence object beside it:

```json
"stats": null,
"stats_absent": {"state": "outside_window", "reason": "before_read_window",
                 "detail": "kicked off before the 3-day window this lane reads; data/stats_backfill.json does not name it"}
```

6.2 **A field that is empty with no absence object is a defect.** Measured today: `match_stats.json` has 41 rows
whose `stats` is empty and 40 of them carry no `stats_absent`. The counters read `stats_empty: 86` and
`stats_empty_unrecorded: 85`, so the file already knows the number and publishes it beside a green
`stats_fields_withheld_this_run: 0`.

6.3 The state and the reason come from the dictionary. `detail` is free text and never the only record.

6.4 **An empty list is not an absence.** `channel_others: []` means "none", and it must say which of the six it
is. `[]` with no marker is a defect like any other empty field.

---

## 7. Counters count what they claim (§C)

7.1 Every counter is registered in the module: `COUNTERS[file][name] = derivation(rows) -> int`. The guard
recomputes it and fails on a mismatch (§11.3). An unregistered counter is a claim nobody can check.

7.2 **A counter of a gap must have the witness on the rows it counts.** `join_gap: 0` and
`stats_fields_withheld_this_run: 0` were green while 40 rows carried empty `stats` with no reason. A counter
named `*_gap`, `*_missing`, `*_absent`, `*_empty`, `*_withheld`, `*_unrecorded` must name the row-level field it
counts, and that field must be present on exactly the rows it counts.

7.3 **A top-level `ok` is the AND of its declared sub-conditions.** Measured today: `health/news_status.json`
publishes `ok: true`, `reason: build_ok`, `degraded: true`, `degraded_reasons: {not_publishable: 1,
channel_silent: 4, paused: 2}`. A reader who takes `ok` gets a green over three named faults. Either `ok` is
false, or the faults are not conditions of `ok` and the field is renamed to say what it does answer.

7.4 A counter that cannot be computed from the file is not written. `null` with a reason is honest; `0` is a
measurement.

---

## 8. Windows cover the same set (§W)

8.1 A file that reads by window declares all of its windows:

```json
"windows": {"id": {"from": "…", "to": "…"}, "read": {…}, "backlog": {…}}
```

8.2 **The sets must agree**: `read ⊆ id`, `backlog ⊆ id`, and `read ∪ backlog = id`. Measured violation in
`scripts/build_match_stats.py`: the id horizon is 3 days (`WINDOW_PAST_DAYS = 3`), the backlog window is 24 hours
(`BACKFILL_WINDOW_H = 24`), and a run reads at most 60 finished matches (`FINISHED_BACKLOG_PER_RUN = 60`). Three
windows, three different sets, and none of them is written in the published file: `match_stats.json` publishes 16
`no_fotmob_id` and 2 `outside_read_window` rows, and `match_team_numbers.json` publishes 531 rows
`head_to_head_absent: "not_probed"` with no reason at all.

8.3 **A difference is written, not silent.** Where the sets differ on purpose, the file carries
`window_gaps: [{from_window, to_window, count, state, reason}]`, and the guard recomputes the count.

8.4 A window that shrinks is a regression: the guard compares against the best recorded window, the same way
`check_match_satellite.py` compares coverage.

---

## 9. The index and the marker (§M)

9.1 A migrated file carries `"state_contract": "1"` at the top level.

9.2 `state.json` carries `state_contract: {migrated: n, not_migrated: m, files: {name: "1"|null}}`, rebuilt by
`make_state.py` from the bytes on disk. The number of unmigrated files is published, so it cannot sit still
without being seen.

9.3 A migrated file carries `state_contract_audit: {checked_at, violations: {clause: count}}`, written by the
guard's own publish step, not by the builder. A file that claims to be migrated and carries no audit block is
unmigrated.

---

## 10. Guards do not write (§G)

10.1 A guard returns a verdict. It never opens a file for writing, deletes, moves, or runs a writer.

10.2 Nothing reachable from `scripts/make_state.py` writes the tree. `make_state.py` runs `derive_match_satellite.py`,
`check_match_satellite.py` and `canon_writer_guard.py` on every lane, and `check_match_satellite.py` used to write
`data/satellite_coverage.json` on every run: every lane started from a dirty tree, `push.sh` refused it, and the
guard that exists to stop a partial publish stopped every publish for 27 minutes.

10.3 A guard that must record a measurement writes it in its own commit, from a step that stages what it writes,
never as a side effect of a check. Today the baseline is read by the guard and written by nobody, so the coverage
comparison is frozen at whatever it was the last time something wrote it.

10.4 The static check: a script named `check_*` or `*_guard*` that opens a path for writing, calls `os.remove`,
`shutil.move`, or a subprocess of a writer, fails the suite. `push.sh` keeps its runtime snapshot as the second
net.

---

## 11. The guard, and the five things that make it fail (§F)

`scripts/state_contract_guard.py`, run from `guards.yml` (which `scripts/guard_callers.py` enforces) and from
`feed-gate.yml`'s cycle step. It writes nothing. It exits non-zero on:

11.1 **The declared source is not the read that produced the value.** A value whose `source` is missing, is a
string, names an unregistered reader, has `read_at_utc` after `generated_at`, sits outside the declared read
window, or claims a read the row's own timestamps contradict (§5.5).

11.2 **An absence with no dictionary reason.** An empty field with no absence object; an absence object whose
`state` is not one of the six; a `reason` that is not in the registry or maps to a different state; a state word
that is not in the field's registered vocabulary.

11.3 **A counter that counts something other than what it claims.** Recomputed from the rows and compared; a gap
counter with no witness field; a top-level `ok` that is true while a named sub-condition is false.

11.4 **A name outside the contract.** Bare `state`/`status` in a migrated file; two spellings of one word; a state
that names a source.

11.5 **Windows that do not cover the same set** without a declared gap (§8).

The three failures the owner named are 11.1, 11.2 and 11.3. 11.4 and 11.5 are what makes a file migratable at
all, so a file that claims `state_contract: "1"` is held to all five.

11.6 **A guard prints its own counter, every run: `judged N · accepted N · refused N`.** A guard that states an
opinion without saying what it looked at has not been heard. Measured 2026-12-11: `check_match_satellite.py`
counted zero rows because its accept branch did `continue` before the count, so it returned green over something it
never measured; once that was fixed it blocked every publish for 27 minutes and the news strip for six hours. Both
failures are the same failure: a verdict with no number beside it. A guard whose three numbers are all zero has
judged nothing and must say so rather than pass.

---

## 12. Stages (§S)

No stage begins before the one before it is green on the served tree.

| stage | what | acceptance number |
| --- | --- | --- |
| **S0** | This contract and the table. Review. | the owner has read it |
| **S1** | `scripts/published_state.py`: the six states, the reason registry, the lifecycle list, the reader registry, the per-field vocabularies, `state_contract` version. Tests. No published file touched. | module imports; zero published diffs |
| **S2** | `scripts/state_contract_guard.py` in report mode, wired into `guards.yml`; baseline written to `health/state_contract.json` in its own commit. | the **before** numbers, per file, published |
| **S3** | `match_center.json` + `match_live.json`: `state` split into `match_status` + `provenance_state` + per-field absence. | 424 lifecycle words moved out of `state`; 29 unbacked read claims gone; 0 bare `state` |
| **S4** | `match_stats.json`: `stats_absent` on every empty row; counters registered. | 40 unrecorded empties → 0; `stats_empty` recomputes |
| **S5** | `match_satellite_verified.json` + `channels_frequencies.json`: `access_evidence` becomes a record; `status` vocabularies unified. | 805 free-text evidence strings → 0; `single_source`/`single-source` one spelling |
| **S6** | The rest, by family (channels, competitions, lineups, news, teams), each with its own number, each flipping its file from report to enforce. | 80/80 files marked, guard green on the served tree |

12.1 **No `--enforce` on a guard that has not been measured on a real published file.** Report first, the numbers
published, and at least one clean cycle after that before enforcement. Evidence: 17 of the repo's 27 guards changed
on 2026-12-11 and most of them were measured once, at most; a guard that turns red on its first run over data
nobody has measured stops the feed instead of the defect. The two failures this rule exists to prevent are both in
11.6: a guard green over nothing, and a guard red over everything.

S3 to S6 change served data. Each one lands behind its own guard, and the number is measured on the served file
after the publish, not on the branch.

---

## 13. Every source has a consumer (§13)

13.1 A file that is written and read by nothing is not data, it is a hope. Every published file names its
consumers: the scripts that read it, and the screens that read it.

13.2 **The app's readers are written down, not guessed.** `data/app_readers.json` maps a published file to the
Kotlin file that reads it, with the app branch in the entry. The guard cannot read Kotlin, so this file is the
bridge; an entry with no source is a lie and the guard refuses it.

13.3 **`sources_without_consumer N` is printed every run**, beside `judged / accepted / refused`. Measured
2026-12-11: 79 published files, **27** with no consumer at all. In one day six things were written and never read:
`MATCH_CENTER_CHANNELS_ARRAY` set by nobody, `player_names_ar.json` copied instead of asked for, `live_news.json`
and `match_live.json` with no reader in the app, `ys_match_page.json` a writer with no reader until the day before,
`almasryalyoum.com` a working source outside the container list. Six in one day is not six mistakes; it is no table
saying who reads what.

13.4 **A mention is not a consumer.** A workflow step that says `git add live_news.json` names the file and reads
nothing. The count of workflow mentions is published beside the verdict and never counted as a reader, because the
guard cannot tell a `jq` from a `git add` without parsing shell. The difference between "nobody reads it" and "a
workflow step names it" is written down, not folded into one number (§8.3).

13.5 A file with no writer in `scripts/` is the mirror defect and is counted separately (`files_without_a_writer`).
It is not this section's verdict, but it is the same question asked the other way.

## 14. What is still open

13.1 **Decided 2026-12-11 (owner, through the main agent): six words, no seventh.** "The source has not
published yet" is `absent` with reason `not_published_yet` and a `retry_hint` beside it (§3.4). Closed.

13.2 `provenance_state` vocabulary: `two_source_agree` / `single_source` / `carried` / `stub` / `none`. The
current file has 15 values. The five above cover every measured case, but the mapping of each of the 15 to one of
the five is a decision that changes what the app shows, and it belongs in S3 with the rows counted.

13.3 Who writes `data/satellite_coverage.json` now that no check does. Today nobody does, and the comparison is
frozen. Either a step owns it (S5) or the field goes.

---

## Annex A: the fifteen states of `match_center.json`, mapped (§13.2)

Measured on `5f5737c`. 806 rows. This is the decision S3 needs, written as a table so it can be accepted or
changed row by row rather than re-argued.

`provenance_state` takes five values: `two_source` · `single_source` · `carried` · `stub` · `none`.
`carried` is the one word for "not from a full read" (§4.5). The reader moves out of the state into
`source.reader`.

| today | rows | what the row actually says | `provenance_state` | `source.reader` comes from | what the row must also carry |
| --- | --: | --- | --- | --- | --- |
| `not_started` | 424 | nothing about provenance. It is the lifecycle, and 424 rows carry no `read_at_utc` and no `source_url` at all | `none` | nothing to name: no read produced these rows | `match_status: scheduled`; every empty field gets `not_probed` + `no_probe_issued` |
| `two_source_agree` | 136 | two readers agreed | `two_source` | `source_url` (133 rows carry one) and `read_at_utc` | a second reader, named. Today "two" is asserted and only one url is kept |
| `single_source_filgoal_only` | 49 | one reader, filgoal | `single_source` | `source_url` + `read_at_utc` | reader `filgoal` in `source.reader` |
| `single_source_ys` | 47 | one reader, ys | `single_source` | `source_url` + `read_at_utc` | reader `ys` |
| `single_source_ysscores_no_filgoal_row` | 43 | one reader, ysscores; the "no filgoal row" is a fact about a second reader | `single_source` | `source_url` + `read_at_utc` | reader `ysscores`; the absence of the second reader is a field, not a state |
| `single_source_365scores` | 4 | one reader, 365scores | `single_source` | `source_url` + `read_at_utc` | reader `365scores` |
| `single_source_filgoal` | 1 | one reader, filgoal | `single_source` | `source_url` + `read_at_utc` | reader `filgoal` |
| `single_source_ysscores` | 1 | one reader, ysscores | `single_source` | `source_url` + `read_at_utc` | reader `ysscores` |
| `single_source_cafonline` | 1 | one reader, cafonline | `single_source` | `source_url` + `read_at_utc` | reader `cafonline` |
| `single_source` | 9 | one reader, unnamed. All 9 are `not_started` with `kickoff_state: unrecorded` | `single_source` | **unknown: must be filled, or the row is a §11.1 failure** | the reader. This is the one state spelled right and it is the one carrying no information |
| `appended_by_mirror` | 31 | copied in from `match_channels.json` | `carried` | `carried_from: match_channels.json` and that file's read | the cycle it was carried from; 17 of 31 carry no `source_url` |
| `preseeded_from_channels` | 30 | seeded from the channel layer before any read of its own | `carried` | the seed's read | 29 of them carry `score_read_minutes` 1238 to 1418 on finished matches: under §5.5 that is a result read, so `source.reader` is a result page, never a live feed |
| `seeded_from_channel` | 17 | seeded, never read | `carried` | nothing: `read_at_utc` is null on all 17 | `not_probed` + `no_probe_issued` on every field |
| `seeded_from_channel_scored` | 1 | seeded, and a score came from somewhere else | `carried` | the score's own read record | two reads in one row: the seed and the score, kept apart |
| `ticks_fill_only` | 12 | filled from the live tick feed, not from a match page | `carried` | the tick read | `fields_from: ["score"]`, because a tick fills the score and nothing else |

**Decided 2026-12-11 (owner, through the main agent).** The three rows below are settled as follows, and the
rule behind all three is §2.3:

1. **`not_started` (424): they stay in the centre.** A fixture the app must show is not absent because nobody read
   it. `provenance_state: none`, `match_status: scheduled`, every empty field `not_probed` with `no_probe_issued`.
   Dropping them is wrong: a centre with no tomorrow is not a centre.
2. **`two_source_agree` with one `source_url` (133 rows) drops to `single_source`**, and the agreement becomes a
   verification field. A row does not claim what it cannot show. It returns to `two_source` only when the second
   reader's url and read time are on the row.
3. **The nine bare `single_source` rows publish with `source.reader: unknown`** and a visible absence record. They
   are not dropped and not re-read now. A row that says "I do not know the source" is cleaner than a row that
   names a source that is not its own.

The three rows that were the decision:

1. **`not_started` (424).** Mapping it to `provenance_state: none` is honest: no read produced those rows. The
   alternative is to keep them out of the centre until a read exists, which changes what the app lists. The
   contract takes the first; the second is the owner's call.
2. **`two_source_agree` (136).** "Two sources agreed" is a claim with one url on 133 rows. Either the second
   reader's url and read time are recorded on every such row, or the state becomes `single_source` and the
   agreement is recorded as a cross-check field. Today the file asserts two and proves one.
3. **`single_source` bare (9).** The reader is unknown and cannot be recovered from the row. These nine are
   either re-read (so the reader is known) or published as `single_source` with `source.reader: unknown` and an
   `absent` record for the reader itself, which is a visible hole rather than a silent one.

---

## Annex B: the row shape that makes §6.2 possible (the decision S3 needs)

The baseline measured 63,226 empty fields with no absence record, 45,610 of them in `match_center.json`. That
number is not 63,226 records to write. It is one shape decision.

**A row does not carry one absence record per field.** It carries one per *group of fields that are read
together*. A referee read produces `referee_ar`, `referee_latin` and the page it came from in one read; if the page
has no referee, all three are empty for one reason, and writing that reason three times invites the three to
disagree.

Before (a real row, `match_center.json`, 2026-12-11):

```json
{"match_key": "2026-11-29|16:00|ys:101745|ys:101667",
 "state": "preseeded_from_channels", "status": "finished",
 "referee_ar": null, "referee_latin": null, "stadium_ar": null,
 "coach_home_ar_absent": "not_published", "coach_away_ar_absent": "not_published",
 "referee_ar_absent": "not_read", "round_ar_absent": "not_read",
 "score_read_minutes": 1418, "read_at_utc": "2026-12-11T14:38:15Z"}
```

After:

```json
{"match_key": "2026-11-29|16:00|ys:101745|ys:101667",
 "match_status": "finished",
 "provenance_state": "carried",
 "carried_from": {"file": "match_channels.json", "cycle": "2026-11-29T14:00:00Z"},
 "reads": {
   "score": {"reader": "filgoal-result", "url": "https://…", "read_at_utc": "2026-11-29T18:05:00Z", "cycle": "…"}
 },
 "fields": {
   "referee":   {"state": "absent", "reason": "page_has_no_block"},
   "stadium":   {"state": "absent", "reason": "page_has_no_block"},
   "coach_home":{"state": "absent", "reason": "not_published_yet", "retry_hint": "next_cycle"},
   "coach_away":{"state": "absent", "reason": "not_published_yet", "retry_hint": "next_cycle"},
   "round":     {"state": "absent", "reason": "page_has_no_block"}
 }}
```

The rules that make it checkable:

* **B1.** A value in `fields` is either a `{state: "present", value: …}` record or one of the six absences. An
  empty field with no record beside it is impossible by construction, because the field itself is the record.
* **B2.** One `reads` entry per read, keyed by what the read produced (`score`, `referee`, `stats`). A value in
  `fields` that came from a read names it: `{"state": "present", "value": "…", "from": "referee"}`.
* **B3.** A read that produced nothing is still a read: it is in `reads` with its url and time, and the absence
  beside it names the same key. That is what separates `absent` (read, nothing there) from `not_probed` (no entry
  in `reads` at all).
* **B4.** `carried_from` names the file and the cycle. A carried row has no `reads` of its own for the fields it
  carried, and the guard can prove it: a carried row whose `reads` claims this cycle is the `live-lane/365scores`
  defect (29 rows today).
* **B5.** The row keeps `match_key` and the fields the app prints at the top level. Only the *provenance of
  absence* moves into `fields`; nothing a screen reads moves.

**B6. The app's contract is (field, value), not a list of field names.** Measured 2026-12-11 on Real-TV
`build-240`: `LiveMatch.kt:232` decides `scoreUnconfirmed` from `feedState == "appended_by_mirror"`. Renaming that
state to `carried` would have flipped 31 centre rows and 42 live rows from "unconfirmed" to "confirmed" with every
field still present, so a test that counts fields passes and the screen lies. Two consequences:

* `state` **stays** with its old value in the file, and `provenance_state` is added beside it. `state` leaves only
  in the release whose app reads the new field.
* The same measurement found `score_is_current` absent on all 806 rows, so the second branch of that getter is
  dead: the app reads a field the file does not publish. The reshape may not invent it. A value that was not there
  stays not there until a lane fills it on purpose.

This is the shape S3 writes for `match_center.json` and `match_live.json`. It is also why S3 is the first stage
that touches served data and the first stage whose guard runs with `--enforce`: the shape either holds on every
row or the file does not publish.
