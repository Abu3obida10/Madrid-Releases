# The feed gate

`scripts/feed_gate/validate_feeds.py` checks the JSON files the launcher reads, every push, and
writes `health/health.json`. It is standard library only and runs in about a second.

    python3 scripts/feed_gate/validate_feeds.py --dir . \
        --health health/health.json --baseline health/baseline.json

Exit 0 = ok, 1 = a check failed, 2 = coverage regressed against the baseline.

## What it blocks and what it only reports

| severity | meaning | examples |
| --- | --- | --- |
| **error** (fails the run) | something wrong reaches a screen | a file whose content changed since the last run while its stamp stayed identical, a stamp later than the commit that carries the content, em/en dash where a value belongs, `غير معروف` or `unknown` or `-` or `N/A`, empty string instead of null, duplicate match key, timestamp that does not parse or falls outside the window, score/minute/shirt that is not an integer in range (a `-1` goal), a stat that is a number in one row and `"59%"` in the next, a crest or photo that is not an http(s) URL, a crest URL that does not answer with an image, a broadcast frequency that is not in `channels_frequencies.json` for that channel, a channel name that does not resolve, a builder template leaked into a line (`• [ ]`) |
| **metric** (fails only when it gets worse than the baseline) | a backlog, not a bad refresh | past matches with no score, empty `stats[]` sections, team ids with no crest, headlines cut with an ellipsis, stale statuses |
| **warning** | freshness and prose | a stamp older than the file's allowance, a dash used as punctuation inside a note or a headline, a file that is announced but not published, a legacy key that shares the kickoff date but not the time |
| **report** (printed with `~`, never fails) | a share that fell only because the file grew, a team that is new to the file and has no crest yet, a field that left a row for a reason the row records | `field_coverage_diluted`, `crest_inventory_grew`, `metric_diluted`, `field_dropped_explained` |

Two calls worth knowing:

* A dash in **prose** (a `note`, a `rule`, a news headline) is punctuation and only warns. A dash in
  a **rendered field** (channel, team, competition, score, name) is a missing value and fails.
* `null` is how this pipeline says "not announced". A placeholder string, an empty string, or a `-1`
  is not `null` and fails.

## Files checked

`match_center.json`, `match_stats.json`, `match_satellite_verified.json`, `team_crests.json`,
`crests_by_id.json`, `live_ticks.json`, `news.json`, `player_names_ar.json`,
`channels_frequencies.json`, `expected_lineups.json`, `match_details/index.json`,
`competition_standings.json`, `competition_scorers.json`, `satellites.json`, `match_scorers.json`.

`competition_assists.json` is not a file: assists live inside `competition_scorers.json` as
`competitions[].assists`, and that list is checked with the scorers.

`match_satellite_verified.json` is in the list because it is the only served file that carries a
per-match frequency; the frequency rule cannot be checked without it. `crests_by_id.json` is in the
list because it is the file the app reads for crests. `expected_lineups.json` is announced but not
published yet: absent is reported, not fatal, until the file lands (then delete `required_present`
from its entry in the registry).

## The frequency rule, and why it is split

A served frequency can be wrong in three different ways, and they are not the same size of problem:

| check | severity | meaning |
| --- | --- | --- |
| `frequency_not_in_file` | error | no channel in `channels_frequencies.json` carries that transponder at all |
| `frequency_on_other_channel` | warning | the transponder is in the file, under another channel: an attribution difference between two of the owner's files, not an invented number |
| `satellite_position_drift` | warning | same satellite, same frequency, different position string (Eutelsat 7 West A served at 7.0W where the file records 7.3W) |
| `transponder_unsourced` | error | a transponder in the frequency file with an empty `sources` list: published with no provenance |
| `frequency_missing` | error | the frequency file does give that channel a publishable transponder, the served row carries no frequency, and the row claims a satellite line (`access: satellite`): the number was knowable and is absent. A line the file has demoted (`contradicted_by_listing`, `unconfirmed_alt_candidate`) is not publishable, and a row that says `unknown` with no frequency is the honest state - neither is failed here, both are warned about below |
| `channel_no_sourced_transponder` | warning | the frequency file lists no transponder with provenance for that channel (MBC, «بي إن سبورت» unnumbered), so no number may be published there and the gap is in that file |
| `frequency_withheld_on_publishable_channel` | warning | the row carries no frequency and does not claim a satellite line, while the frequency file can publish one for that channel: one of the two is wrong, and the row is not failed for it |
| `frequency_precision_drift` | warning | the served number is the file's own transponder written to another precision (12131.2 served where the file reads 12130), so the carrier matches and only the rounding differs |
| `channel_id_drift` | warning | the broadcast resolves by name but its `channel_id` is not the one the file uses (`thmanyah` against `thmanyahapp`) |

Satellite names are normalised before the comparison (`Arabsat Badr 8` = `Badr 8`, `Es'hail 2` =
`Es'hail-2`, vendor prefix dropped), because comparing the raw strings shows one spacecraft as two.

A broadcast resolves to its channel by `channel_id` first, then by name through `channel_ar`,
`aliases_ar` and `ledger_name`, so a row that prints `ON Sport` where the file prints `أون سبورت`
is the same channel. An app or terrestrial platform carries no transponder by rule (`kind` in the
frequency file), so a missing frequency there is skipped rather than failed. A line with an empty
`sources` list is not publishable, so its absence on a served row is not a defect either: only a
sourced line makes a number knowable. Two numbers on the same satellite within 1.5 MHz are treated
as one carrier, because transponders sit 5 MHz or more apart and only the written precision differs.

## A stamp that does not move

A file can change without saying so. On 2026-12-07 the served `match_channels.json` changed its
content while `updated_at` stayed at exactly `2026-12-07T00:14:06Z`, `announced` went from 273 to
279 under an unchanged marker, and every consumer caching on that marker was silently wrong. A
freshness check that trusts the stamp inherits the stamp's lie, so the gate checks the stamp against
the bytes instead.

Each run records, in `health/history.json`, every file's `sha256`, a canonical digest and its stamp
value. The next run compares. A change in the canonical digest under an unchanged stamp fails
`stamp_frozen` (an error, not a warning), because the one thing the file is telling the reader about
itself is untrue. If the digest moved and the stamp moved with them, there is nothing to say.

The canonical digest is sha256 over the parsed document with sorted keys and no whitespace, so it
follows the data and not the bytes. That distinction earned itself on 2026-12-07: the 10:37
match_stats cycle rewrote `match_stats.json` and added a single trailing newline, 40eec6b34e to
6882989b85, one byte, identical parsed, stamp honestly left at `2026-12-07T10:25:37Z`. A byte
comparison calls that a frozen stamp and is wrong. A byte comparison also hides the opposite: a real
change can ride along with a cosmetic re-serialisation in the same commit and the two cancel out. The
raw `sha256` stays in the history beside the digest, so the byte difference is still on the record
for anyone auditing it.

One case has no answer and says so. When the previous run's entry carries no canonical digest, the
comparison cannot tell a newline from a real change, so the file gets a `stamp_no_digest` warning
naming the limit: byte comparison only for this run, a frozen stamp would not be caught until the
next. That is the first run after this landed, and a warning that names its own blind spot is worth
more than a silent pass that looks like a clean one.

A history file is only a witness for the tree it was written on. Running the gate locally against a
`--history` left behind by a test copy of the feeds reports `stamp_frozen` on files that are fine: on
2026-12-07 a local history holding a hand-edited `competition_scorers.json` made the gate call the
served file frozen twice over, while the served file had not changed at all. Point `--history` at a
copy of the repo's own `health/history.json`, never at whatever file an earlier run left in `/tmp`.

A file that does not parse never reaches this comparison: it fails `parse` on its own, which is the
loudest thing the gate can say about a file the app will choke on.

The opposite lie is checked too, and it is the one nobody looks for: a stamp later than the content
it describes. In a git checkout the gate reads the commit that last changed each file and fails
`stamp_ahead` when the stamp sits more than ten minutes after it, because a file cannot have been
written after the commit that carries it. Files with uncommitted changes are skipped, since a stamp
ahead of the last commit is normal while a file is still being written, and a directory that is not
a checkout skips the check entirely.

Two limits worth knowing. A file with no stamp at all cannot be checked this way (`crests_by_id.json`
carries none), and the first run after a fresh history has nothing to compare against, so the check
starts on the second run. Re-fetching is still the only honest answer to a file you do not trust:
this catches a frozen stamp after the fact, it does not prevent one.

## The lineup shards

`lineups_YYYYMMDD.json` is checked as one group, `lineups_shards`, for the seven days from today (Africa/Cairo). It fails
on `shard_window_missing` (a day in the window has no file), `shard_behind_index` (the shard's `index_updated_at` is older
than `lineups_index.json`'s `updated_at`, so it was built from a stale index), `shard_state` (a `standard` match with no
lineup, or any other state carrying one), `shard_counts` (the counts do not equal the matches by state) and `shard_date`
(the date inside the file is not the one in its name), `shard_dead_key` (a match whose key `match_center.json` no longer carries). `shard_state` also fails a `predicted` match whose `predicted` block carries no XI, and any other state carrying one. Past days are not checked. The check lives in
`check_lineup_shards` and is covered by `tests/test_lineup_shards.py`.

## Legacy keys

A row keeps the keys it was served under before the centre lane re-canonicalised it, in
`legacy_keys`, so a join written against an old key still lands. That only holds while the key
describes the same fixture, so every legacy key is checked against its own row's `match_key`:

| check | severity | when |
| --- | --- | --- |
| `legacy_key_crosslink` | error | the legacy key is another row's current `match_key`, so a join on it lands on the wrong match |
| `legacy_key_other_date` | error | the legacy key is dated a different day from its row's kickoff, so it cannot be the same fixture |
| `legacy_key_time_differs` | warning | same date, different time: a corrected kickoff looks like this, and so does a same-day swap |

Both key shapes the pipeline has written are read: `2026-12-07|18:15|ys:1|ys:2` and the ISO form
`2026-12-07T18:15:00Z|ys:1|ys:2`. Reading the ISO form as a bare date reported a correct key as dated
on another day, which is the kind of invented error this gate is supposed to prevent.

On 2026-12-07 one row carried another fixture's key, which handed that match the wrong live page and
lost its referee. At the time 921 legacy keys were served: 39 dated on another day, 6 of those
another row's current key, 10 differing only in the time. The publisher moved 47 of them into
`rejected_legacy_keys` in 0514b54, leaving 874 keys, and at 7d46b2234d this check finds none of the
three.

## The fail lines, and where they come from

Every number in `limits.json` was measured against the last six commits of each file
(2026-12-06 19:21Z to 2026-12-07 00:30Z), by running this same script over those versions.

| what | measured spread | fail line |
| --- | --- | --- |
| records | live_ticks 154..160 (4%), match_center 405..406, match_stats 367, team_crests 742, news 40 | 15% plus a 25-row floor |
| complete ratio | flat: match_center 0.941, match_stats 0.997, live_ticks 1.0 | 0.02 |
| empty stats sections | match_stats 0.183..0.194 (0.011) | 0.03 |
| past matches without a score | match_center 0.292..0.294 (0.002) | 0.03 |
| truncated headlines | news 0.200..0.325 (0.125: one headline is 2.5% of the file) | 0.15 |

## A count, not a ratio

Every field is measured twice: how many records carry it, and what share of the file that is. The
count is what the gate compares against the baseline. The share is reported.

The reason is the night of 2026-12-07. `match_center.json` gained 47 fixtures for the next three
days, none of them played, so none of them carried a score. `score_home` still had 340 records with
a score, exactly as before, and its share fell from 83.5% to 74.9%. Three ratio-based checks read
that as damage and would have failed a normal nightly add.

So `field_lost_records` fails when the count falls, whatever the record count did. A fall in the
share with the count unchanged prints a `~` line and lands in `health.json` under `reports`, never
as a regression. The share stays in the output, because a dilution today is a real fall tomorrow if
the file stops growing.

## The record, not only the count

A metric is a defect count, so a fall is good and a rise is bad. The share alone cannot tell a
record that lost something from a record that never had it: on 2026-12-07
`match_details/index.json` lost one record's `stats`, the share moved 0.3 points, under a 3-point
allowance, and the gate stayed green while a record lost its data.

Every check now writes the keys of the records it counted into the baseline, beside the record
universe it measured. A record that was present and fine and is defective now fails by name, with no
allowance at all:

    ! match_details/index.json: REGRESSION metric_worse - stats_missing 30.6% -> 30.8% with records
      432 -> 432: 1 record(s) that were present and fine are defective now: 2026-12-01|10:00|...

A record that is new to the file and arrives already defective is not a loss, and is reported as
`metric_diluted`. A baseline written before the keys is measured on the count of records without the
defect (the "fine count") until a green run writes a baseline that carries them.

## A field nobody counts

A field the gate does not count can go missing in front of it and leave the run green. On 2026-12-07
four matches that the live lane had just marked `Delayed` lost their `status` in `match_center.json`
and in `match_details/index.json` (null instead of `not_started`), and three `match_stats.json` rows
written in the live window lost `read_at_utc` and `sources_read`, the record of which sources were
read and when. Every counter in the baseline was satisfied through both.

`status_null` counts the rows carrying no status in the centre and in the details index, and names
them; `read_at_utc` and `sources_read` are counted fields in `match_stats.json`. A row that carried
the value and carries none now is a loss like any other, measured on the count.

A counter the baseline does not yet carry is reported as `field_no_baseline` or `metric_no_baseline`
rather than skipped: reported, not compared, until a green run writes it into the baseline. Skipping
it would have made this change look like a clean run on the day it was added.

`field_lost_one` is the same idea inside a check that passes: a field can lose one row and stay inside
the one-row slack that keeps a single rebuild from failing the run. The run is green and the line is
the record that the slack was spent, so a field bleeding one row per run cannot do it quietly.

## A field that leaves a row

The details rows carry their own account of what they could not rebuild: `dropped` names the fields
that left the row and `absent` says why. `field_dropped` reads it.

A drop fails when nothing explains it, or when the reason says the value could exist and the build
did not get it (`probed_empty`, `not_probed`, `no_source`). A drop is reported and never fails when
the row records a reason that means the field cannot exist there, such as `not_played` on a match
that was not played. That is a correction, and a gate that stays red on corrections teaches people to
skip it. The reason list is `DROPPED_EXPLAINED` in the validator; adding to it is a decision, not a
convenience.

When the same record is also why a metric moved, the metric is reported as the same defect once,
`metric_dropped_field` when it fails and `metric_dropped_explained` when it is a correction, so one
lost value is never counted as two problems.

Crest coverage is decided by the team ids rather than the count. `crest_lost` fails when a team that
carried a crest in the baseline carries none now. A team that is new to the file with no crest yet
is reported.

## The details index, row by row

Every other check in this file counts. A count is enough to know a number moved, and not enough to
know what moved: on 2026-12-07 the details index lost one record's `stats` and the report said one
more than the baseline, which is equally true of a fixture kicking off in two hours and of one that
finished last week. Those are not the same problem.

`match_details/index.json` is compared against the last known good snapshot, row by row:
`data/match_details_baseline_<YYYY-MM-DD>.json`, schema `match_details_baseline/3`, the newest file
by the date in its name and not by mtime. The schema and the first baseline belong to the
match-details lane; the gate only reads them, and a file carrying a schema it does not know is
skipped and says so, never guessed at.

For every row the baseline carries, the gate compares:

| what | a drop is | why it matters |
| --- | --- | --- |
| `has.<field>` | true in the baseline, not true now | the screen lost a block it used to draw |
| a path in `stopped.fields` | not stopped in the baseline, stopped now | the row can no longer restate that field |
| `file` | a path in the baseline, none now | the row cannot name its own page |
| `probed` | true in the baseline, false now | nothing was read for that fixture, so every field on the row is unproven |
| `key_mismatch` | a list where the baseline had `[]`, or a longer list than the baseline's | a value on this row came from another fixture's page |
| the entry itself | a key the baseline has and the index does not | a rebuild dropped a match |

An entry the index gains, a field that comes back, and a `probed: false` that becomes true are all
UP: reported, never a failure.

`key_mismatch` has three states and the gate keeps them apart. `null` means the build that published the
row never recorded the field, so it is unknown: a list arriving against a `null` baseline is reported
once as "now recorded" and is not a drop, and a `null` is never read as "no foreign keys". `[]` means
checked and clean. A list names the keys whose pages supplied values, and a longer list than the
baseline's is a drop, which fails on a live fixture and warns elsewhere. The builder writes the field
from now on, so the `null` state drains within a cycle.

`stopped` is the index's own object, copied into the baseline verbatim and read through `.fields`: the
row-level `reason` and the per-field `reasons` are kept as they are, never flattened. `reasons[field] =
null` means no reason was recorded, and the line says "no reason recorded" rather than letting a missing
explanation read as a correction. A value that changes and stays present (`venue.capacity` 1000 -> 1500)
is not a drop and is not reported here. `conflicts` is reported as its own line with the fixture and
the before/after counts and never fails: two sources disagreeing is a different fact from a field
going missing.

The window decides what a finding is worth, measured from the fixture's kickoff against the run:

* `live` - kickoff between six hours ago and thirty-six hours ahead. A drop here is a screen tonight
  and fails the run.
* `upcoming` - later than that. `finished` - earlier than six hours ago. A drop in either warns,
  names the fixture, and leaves the exit code alone.
* `unknown` - an entry that vanished. The index that lost it cannot say when it kicked off, so it is
  reported by key alone.

The line names the fixture rather than the count:

    match_details baseline: 2 drop(s) - 1 live, 0 upcoming, 1 finished, 0 unknown; 0 new entr(ies); result fail
    match_details baseline: ضمك x الجيل lost probed (kickoff 2026-11-29T14:30, window finished)
    match_details baseline: طلائع الجيش x وادي دجلة lost venue.capacity (kickoff 2026-12-08T17:00, window live, no reason recorded)
    match_details baseline: الأهلي x الزمالك carries values from another fixture's page 2026-12-02|20:15|ys:10261|ys:10260 (kickoff 2026-12-08T20:00, window live)
    match_details baseline: 1 entr(ies) vanished from the index - 2027-01-27|20:00|ys:9728|ys:8633

The baseline is written by a run in which every check passed, and by nothing else. A run that fails,
a run with a live drop, and a run that reports a vanished entry all write nothing: a baseline taken
over a lost entry makes that loss the reference, and the gate is then green about it for ever. The
file is written from the bytes that just passed, `index_sha256` computed from them, one file per UTC
day with a later passing run replacing the earlier one, and files older than fourteen days are
deleted in the same commit while the newest is always kept.

A baseline that already carries the served `index_sha256` is not rewritten. The file answers one
question, whether the served content got worse than the last content that was accepted, and when the
bytes are identical the question is already answered; a rewrite would change nothing but
`taken_at_utc` and would put a commit in the history saying something happened when nothing did.
`taken_at_utc` is when the snapshot was taken, not when it was last verified - last-verified is
`health.json`'s job, and that is written every run. The run prints
`match_details baseline: unchanged, not rewritten - <file> already carries index sha <sha>` so a
skipped write is visible rather than inferred from an absent commit. A baseline with no readable
`index_sha256` is written, never assumed to match.

The first baseline is committed by the match-details lane. Until it exists the gate prints
`match_details baseline: none found, comparison skipped` and does not invent one.

The whole comparison travels in `health.json` under `match_details_baseline`: the baseline path and
sha, the served sha and stamp, every drop and return with its fixture, kickoff and window, the
vanished entries, the new ones, `not_probed` with its keys, `conflicts_up`, and `counts_delta` as a
convenience line beside the names.

## Accepting a baseline or a backlog

* Re-baseline only on a green run. A baseline taken from a run that is red makes that state the
  reference, and every later run is then measured against a defect. The tool enforces it:
  `--update-baseline` refuses to write when the run is not green, says so, and leaves the previous
  baseline byte for byte untouched. The escape hatch is `--force-baseline`, for a defect that has
  been accepted on purpose, and the baseline's own note records that it was used, so a forced
  baseline can never be read as a clean one.
* Re-baseline after a deliberate change: run the workflow by hand with `rebaseline: true`, which
  passes `--update-baseline`. The written file records when it was accepted, against which commit,
  and the counts of the run that was accepted (files, errors, warnings, regressions), so a jump in
  coverage can be read back to the run that caused it without asking anyone.
* The match-details reference (`data/match_details_baseline_<date>.json`) is **pinned**. A run reads
  the committed file and never writes it. A baseline the measured thing can rewrite is not a baseline:
  while the gate wrote one on its way to green, every green run quietly ratified whatever state it
  found and the trend reset each time. Moving it is a deliberate act -
  `validate_feeds.py --pin-baseline --pin-reason "..."` - and it refuses without a reason. The
  command prints which fixtures and fields the move covers, records the reason inside the file, and
  lands as its own commit. A run that finds the pinned file modified in the working tree says so
  (`baseline_not_committed`), and a pinned file with no written reason says so too
  (`baseline_without_reason`). The trend lives in the sequence of `health.json` commits, which is why
  the commit message carries `blocking=`, `reasons=` and the first reason as `file|check|count`.
* `health/history.json` keeps the last 50 runs (commit, verdict, per-file records, complete ratio and
  metric ratios). It is appended on every run and committed with `health/health.json`, so a slow
  drift is visible without reading git history.
* The baseline records each field's present count and each metric's count beside its share, the
  team ids `match_center.json` points at, every record key of every file, and the keys behind every
  metric. The sets are what let the crest rule tell a lost crest from a new team, and what let a
  metric name the record that lost a value instead of only how many. They are most of the file's
  size (about 240 KB against 16 KB without them), and that size is the price of naming a record.
  `health.json` is not affected: it carries counts and shares only.
  A baseline written before 2026-12-07 has only shares: the counts are reconstructed from them, and
  the crest rule stays in report mode until a green run writes a baseline that carries the sets.
* Acknowledge a backlog you have decided to live with, without turning the check off:
  `limits.json` → `allow` → `{"file.json": {"check_name": <count>}}`. The check passes while the
  count stays at or under the allowance and fails as soon as it grows. The health file records the
  allowance next to the count so it stays visible.

## Where `limits.json` is read from

The file is resolved as `limits.json` beside the script itself, not beside the feeds. A copy of the
validator run from anywhere else therefore reads nothing and falls back to the built-in limits, whose
`allow` list is empty. That made a correct tree fail once: same commit, same bytes, one run green and
one red, because only one of them could see the allowances.

Two things now prevent it. A run with no `limits.json` beside the script prints one line to stderr
naming the script, saying the built-in limits are in use and that the allow list is empty. And
`--limits PATH` names the file explicitly; a path that does not exist stops the run with exit 3
instead of quietly using the built-ins. `health.json` records `limits.limits_file` and
`limits.allow_files`, so two runs can be compared on the configuration they actually read.

When you compare two runs, compare the commit and the limits path as well as the verdict. Two
instruments agreeing only counts if they are reading the same configuration.

## Making it block the publish

The gate cannot stop a file from landing: `pub_api.py` pushes with a credential the workflow does
not have, and the workflow runs after the push. To block, run the same check in the publish step,
before `pub_api.py` pushes:

    python3 scripts/feed_gate/validate_feeds.py --dir . --no-http \
        --health health/health.json --baseline health/baseline.json || exit 1

`--no-http` keeps the publish path off the network; the URL sampling still runs in CI, where a
minute does not matter.

## Why `health/` and not the repo root

`scripts/make_state.py` counts every root `*.json` and reports an unregistered one as a fallback
warning; `scripts/file_manifest_guard.py` fails on a root data file the worker does not serve. A
`health/` subdirectory touches neither. `health/health.json` is committed by the gate itself, under
a `feed-gate:` commit message the workflow skips so it cannot start itself.

## This lane's token cannot dispatch workflows

The credential this lane pushes with can push and read the Actions API, but it has no
`actions:write`. `POST /repos/{owner}/{repo}/actions/workflows/<file>/dispatches` returns
`HTTP 403 Resource not accessible by personal access token` and no run is created. Measured twice on
2026-12-07, on two different workflows (`refresh-centre` and `feed-gate`), so treat it as a standing
limit of the credential rather than a transient failure. Do not go looking for another token: that
was the instruction both times.

Two things need a dispatch and therefore cannot be started from this lane: a `rebaseline` run of this
gate, and any manual trigger of a lane whose cron is not enough. The route that does hold is to
produce the same artifact with the same command the workflow runs, commit it, and prove it by running
the gate against the committed file. `health/baseline.json` was landed that way on 2026-12-07; its
commit message carries the provenance, and the only thing a dispatched run would have added is the
line saying a workflow wrote it.
