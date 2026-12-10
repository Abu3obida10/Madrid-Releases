# Key space: an id is not an identity until its space is checked

Written 2026-12-07, after four separate incidents in one build where a difference in
representation was read as missing or wrong data. Every number below is measured from this repo,
not remembered.

## The rule

Before comparing an id from one source with an id from another, establish which space each one
lives in. Never assume two sources share a numbering because the numbers look alike. A mismatch
in key space looks exactly like missing data, and the wrong conclusion is always the expensive
one: a fixture that "has no lineup", a match that "never started", a player who "lost his stats".

## Measured: ys and FotMob team ids are the same numbering, with one exception

`scripts/build_team_crosswalk.py` reads every `match_center.json` row that carries both a ys team
id and a FotMob team id for the same side - 371 pairs, no name matching involved.

* 370 of the 371 pairs are the identical number.
* 1 pair is a real move: `ys:150412` -> `fm:101916` (Al Shabab).

So the identity is the rule and the exception is what needs explaining. A crosswalk is still
built and carried, because "almost always the same" is not a reason to skip the check - it is the
reason the check is cheap.

## The four incidents this rule comes from

1. **Cairo wall clock against a Z.** Kickoff times written as local wall clock were compared with
   UTC timestamps and read as a 2-hour mismatch.
2. **A slug against a platform id.** A lineup file's own `match_key` is a slug
   (`2026-12-01|10:00|kashiwa-reysol|...`); the index keys the same fixture as
   `ys:8699|ys:614354`. Counting by key reported 232 lineups as unserved; counting by file
   reported 0.
3. **A key space against a file name.** The same fixture has at least three identities in this
   build (ys, FotMob, canon), and nothing reconciles them automatically.
4. **365 athlete ids against FotMob player ids.** A 365sourced lineup sheet carries 365 ids; the
   player page this repo reads is keyed by FotMob id. `scripts/player_crosswalk.py` refuses to
   guess and joins only on an exact, unique name inside one club's `team_block`.

## How to check

* Team ids: `scripts/build_team_crosswalk.py` -> `player_stats/team_crosswalk.json`, every pair
  carrying `source` and `evidence` (file and key), conflicts recorded as `conflicting_pair` and
  never resolved by taking the first.
* Player ids: `scripts/player_crosswalk.py`; a duplicate name in a squad is
  `duplicate_name_in_squad`, never "the first one".

## The shapes a `match_key` takes

Three shapes, documented here so a reader recognises one instead of guessing at it. The normal key and the
postponed key both end in the same two identity fields; the postponed key drops the date and time entirely.

* **The normal key: `date|HH:MM|ys:HOME|ys:AWAY`.** The kickoff and both ys team ids, e.g.
  `2026-12-06|15:15|ys:8315|ys:8633`. This is the string the app computes itself in `StatsBook.key` and compares
  to `matches[].match_key` with exact string equality, so a row is reachable in `match_stats.json` only under it.
* **The postponed key: `postponed|ys:HOME|ys:AWAY`.** Three fields, not four: a postponed fixture has no
  announced kickoff, so there is no date and time to name and both fields are dropped. The word sits first,
  e.g. `postponed|ys:7866|ys:207873`. It invents no
  date, and the two ids are the same identities the normal key uses. It is a documented shape, not a fallback: the
  fallback wrote `2026-12-08|NA|had607ef5|h7070a0d7`, and `NA` in the time field is what the app cannot read.
  `scripts/match_identity.py: postponed_key()` is the one place that formats it.

  **Only a postponed fixture with no time at all takes this shape. One with a real date keeps its dated key.**
  Owner decision 2026-12-07: nine of the ten postponed fixtures already carried dated keys, and `match_stats`,
  `match_events`, `match_h2h` and `match_details` all join on the dated shape, so re-shaping them to repair one
  row would break nine joins. This is settled - do not reopen it.

  "A real date" means a kickoff the row can name: a date **and** a time. A fixture whose date is known but whose
  time is not keeps a **dated** key in the shape `date|NA|ys:HOME|ys:AWAY`, and keeps its `date` field, which is
  what the day is read from (`scripts/build_lineups_day.py` places a row by its own date, not by the first ten
  characters of its key).

  **Correction, 2026-12-09. The paragraph above was wrong, and this file said the opposite of what the served
  files do.** It used to read that such a row "has no dated key to keep" and takes `postponed|ys:HOME|ys:AWAY`,
  because "`NA` in the time field is what the app cannot read". Both claims are false: `match_center.json` and
  `match_channels.json` each serve 14 rows keyed `date|NA|...` (status `not_started`, `kickoff_time_unknown`
  true, `kickoff_state` `not_announced`), the gate accepts that shape under exactly those three fields, and
  `forward_walk.py` now writes it instead of declining the fixture. The `postponed|` shape is for a fixture whose
  **status** is postponed, not for one whose time nobody has announced.

  An `date|NA|...` row is honest on three fields: `kickoff_time_unknown: true`, `kickoff_state: "not_announced"`,
  and a `kickoff_reason_ar` that is filled only where the row records a decision. `not_announced` here means there
  is no time to publish - neither here nor at
  the source.

  **Correction, 2026-12-10. This paragraph used to require `kickoff_reason_ar` to be written on these rows.** The
  field is a display field and nothing displays it: measured on the app at `trial-1882`, 147 Kotlin files across
  `data/`, `ui/sections`, `ui/screens`, `ui/components` and `feature/{lineups,tables,player,news}`, and the app's
  own `docs/match-detail-blocks.md` lists all sixteen blocks of the match screen with the JSON field behind each
  and has no kickoff block at all. A sentence on a row that knows nothing is text nobody reads and nobody can act
  on. The field is filled when the row records a decision - a policy kind, a corrected agreement, a slot the table
  did not decide - and it is empty otherwise, and that empty string is the answer "nothing to say", not a write
  that went missing. It is not "we did not read one", and it is not a claim that the app should draw the fixture as
  postponed: that label belongs to `status`, which stays `not_started` for these rows.

  **One formula, one owner.** `scripts/match_identity.py: postponed_key()` decides this shape; `match_center.json`
  is the file that applies it, and every other served file adopts the centre's key rather than minting its own
  (`scripts/channels_side_order.py` re-keys a channels row to the centre's key when the two id fields agree and
  keeps the key it replaced in `legacy_keys`). Owner 2026-12-07: the centre had moved one postponed fixture to
  this shape while `match_channels.json` still served `2026-12-08|NA|had607ef5|h7070a0d7` for the same canon, so
  the files shared 492 ys keys instead of 493 and a key join lost the row.
* **No ys key at all.** A row missing a team id cannot be keyed on the ys space and the app can form no stats key
  for it. It stays in `matches[]` so the card shows it by name, it carries `key_state: "no_team_id"`, and it is
  listed in `match_center.json` under `no_team_id` with the side that has no id, e.g.
  `2026-11-30|15:30|h3aa82c0e|h94b11d17` with `missing: ["home"]`. A match that quietly has no key is the silent
  empty row; one that says which side has no id is a gap somebody can close.

## The h2h rekey, 2026-12-08: 212 fixtures became 171 and nothing was lost

`match_h2h.json` used to key each fixture by whatever string its builder happened to hold: the
centre's `date|HH:MM|ys:..|ys:..` for fixtures the centre already carried, and a slug
`date|HH:MM|home-slug|away-slug` for fixtures it did not. Both shapes sat in one file, so a reader
joining on the centre's key silently lost every slug-keyed row - the same defect as incident 2 above,
in a file nobody had counted.

Measured against `match_center.json` (495 rows, served 05:09:20Z) and `match_h2h.json` (served
23:24:20Z, 212 fixtures / 1,546 rows):

| | before | after |
|---|---|---|
| fixtures in the file | 212 | **171** |
| rows | 1,546 | 1,230 |
| distinct meetings (identity set) | **1,221** | **1,221** |
| fixtures the centre key cannot reach | 43 | **11** |
| fixtures stored twice | 41 | **0** |

**The file got smaller and the number of fixtures with h2h got bigger.** 41 fixtures were stored
twice - once under each shape - which is 325 rows describing a meeting that already had a row. The
identity set did not move: 1,221 meetings before and after. Nothing was dropped; something was
counted twice.

How each key was resolved, counted in the build:

```
by_ys_match_id 108   by_fotmob_id 20   by_team_pair 30   kept_canonical 43   merged 41   unmapped 11
```

The id in the row is tried first (`ys_match_id`, then the FotMob id), and a name is only used to
match a team pair within one kickoff - never as an identity. A key that no rule can name stays on
its own name key, keeps its rows, and is counted in `unmapped`; it is never nulled and never dropped.

**What a reader should do.** `match_h2h.json` carries `key_map`: 158 entries, old key -> centre key,
for anything that cached a key before this change. A key that is not in `key_map` is still a real key
in this file - look it up directly instead of assuming it was lost.

**The 11 that stay name-keyed.** Eight are CAF/CAF-adjacent fixtures with no recorded meeting at all
(Al Hilal Sudan v Al Diriyah, Durban City v Azam, Red Arrows v AS Maniema, Club Africain v Young
Africans, Al Ahli Libya v AS FAR, MAS Fes v Al Hilal, Black Bulls v USM Alger, ASKO Kara v Al Ahly).
Three are Real Madrid fixtures in January 2027 that the centre does not carry yet; each has 10
meetings and joins the centre key on its own once the centre reaches that date. None of the 11 lost
data.

**226 finished fixtures have no h2h row, and that is the ceiling, not a gap.** Of 364 finished
fixtures, 138 have at least one recorded meeting (37 before this change). h2h is built from played
meetings; two clubs that have never met have nothing to build from. Write it as "no recorded
meeting", never "missing".

## The same defect, counted across the tree (2026-12-08)

Name keys and id keys coexist in far more files than h2h. The useful measure is not how many name
keys a file has, but whether a name-keyed row already carries the id that would key it:

| file | name-keyed rows | of those, carrying their own id |
|---|---|---|
| `match_events.json` | 191 | 191 (`fg_match_id` / `ys_match_id`) |
| `match_scorers.json` | 261 | 203 (`filgoal_id` / `ys_match_id`) |
| `ys_lineups.json` | 67 | 67 (`game_365_id`) |
| `expected_lineups.json` | 30 | 25 (`game_365_id`) |
| `match_satellite.json` | 128 | **0** |
| `team_stats.json` | 98 | **0** |

**Four of those files were rekeyed the same day**, by the same rule as h2h - ids only, never names:
`scripts/centre_legacy_map.py` resolves a row through the centre's own `legacy_keys` record first
and the row's own id second. Measured on the committed files against a 495-row centre carrying 570
recorded legacy keys:

| file | rows in | rows out | rekeyed | merged as duplicates | left on a name key |
|---|---|---|---|---|---|
| `match_events.json` | 235 | 235 | 190 | 0 | 1 |
| `match_scorers.json` | 623 | 394 | 258 | 229 | 3 |
| `ys_lineups.json` | 136 | 77 | 127 | 59 | 0 (9 rows carry no key and no id that resolves) |
| `expected_lineups.json` | 102 | 98 | 25 | 4 | 0 |

**A merge must not lose a payload, and in `match_scorers` it would have.** The canonical row was the
*emptier* one: seeded from the centre with `scorers: []` / `scorers_state: not_parsed`, while the old
row carried the parsed list. "The canonical row wins" dropped 725 scorer entries. The rule now:

* a payload group moves whole from the old row when the canonical row has none of it - a list and the
  state that describes it never come from two different generations;
* when both carry a non-empty list and they disagree, the canonical one is published and the old one
  is kept on the row as `scorers_previous`, the shape `build_match_events.py` already uses for
  `events_previous`;
* everything else is canonical, and every field taken from the old row is named in `merged_fields`.

Measured after the change: 1,531 scorer entries before, 806 published + 721 kept as `scorers_previous`
= 1,527. The four that remain are not lost - they are the same four goals (minutes 15, 32, 46, 84 of
الأهلي v بريميرو دي أغوستو) that both rows carried, so they were counted twice before the merge. Of the
224 fixtures whose two lists differ, 22 have a longer list on the old row (34 entries); those 34 are on
the row as `scorers_previous` and not published, which is a data question for a person, not a rule.

**The 69 keyless rows in `ys_lineups.json` were not unreachable.** They carry no `match_key`, but their
`id` is a FotMob match id and all 69 are in `data/fotmob_match_ids.json`. Adding that id as a
resolution field keys 60 of them, and 59 of those 60 are the same fixture already in the file under
its name key - duplicates, merged. Nine rows are left with no key and no id that resolves: counted in
`rows_without_key`, kept where they are.

Every row is in exactly one bucket and the module asserts it: `already_canonical + duplicate_canonical
+ rekeyed_by_legacy + rekeyed_by_id + unkeyed_name_key + rows_without_key == rows_in`, and
`rows_out + merged == rows_in`. A row with no key at all is kept where it is and counted, never
dropped - 69 such rows in `ys_lineups.json` are the reason that rule exists.

**`match_satellite.json` and `team_stats.json` are not in an end state, and this is the correction.**
They carry no id in the row, but the centre records the key of 119 of the satellite's 128 rows and
97 of `team_stats`' 98, so those rows are joinable today through the centre's record; only 9 and 1
have nothing that maps them. They are counted, not rekeyed: `scripts/audit_unkeyed.py`, and
`build_match_satellite.py` publishes the same counter as `unkeyed` on its own file.
