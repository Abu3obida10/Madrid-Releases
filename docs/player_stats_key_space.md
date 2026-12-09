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
  time is not has no dated key to keep, because the only dated form would be `date|NA|...` and `NA` in the time
  field is exactly what the paragraph above says the app cannot read. That row takes this shape and keeps its
  `date` field, which is what the day is read from (`scripts/build_lineups_day.py` places a row by its own date,
  not by the first ten characters of its key).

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

## Player statistics are two shapes, and the coverage ceiling is lineups, not statistics

`player_stats/` holds two different jobs, and they are not interchangeable:

* **`player_stats/index.json`** - every fixture in one document (8,351,063 bytes on 2026-12-09). The audit and
  full-refresh path, and what a server wants. It is published, and no screen reads it.
* **`player_stats/<slug>.json`** - one fixture per file, the index row plus its own `match_key`. This is the
  per-match shape a 1 GB / 32-bit MediaTek would need if a screen asked for player numbers: parsing the index into
  objects costs several times its size in heap, and fetching it per match is both a stall and an OOM risk.

**No screen asks for either today, and this section said the opposite until it was measured.** `git grep -in
'player.?stats'` over the app repository returns nothing on any of its 15 branches, and every feed file the
launcher reads is booked by literal name in `FeedUrls.book(...)` - `match_stats.json`, `team_crests.json`,
`match_center.json`, `sources.json`, `expected_lineups.json` - never a per-match path. The sentence that used to
stand here, that `player_stats/<slug>.json` is what the screen reads, was not backed by the app source. The
builder's schedule was stopped on 2026-12-09 for that reason and the published files stay where they are, so a
reader that does want them later will find them at whatever state they were left in.

**The slug is not a second rule.** `scripts/build_player_stats.py` imports `slug` from
`scripts/build_match_details.py`, the function that already names every file under `lineups/`. A second
implementation of the same idea drifts, and a match file whose name the worker's route rejects is a 404 for a file
that is committed and correct: the route is
`/^(match_details|lineups|player_stats)\/[A-Za-z0-9_.-]+\.json$/`, so `2026_12_08_19_45_ys_9841_ys_8451.json` is
served and `2026-12-08|19:45|ys:9841|ys:8451.json` is not. The worker answers the two cases differently -
`not_published` means the path matched and the file is absent, `unknown_file` means the path itself was rejected -
which is how a naming mistake is told from a missing commit without a deploy.

`--shards-only` rebuilds every match file from a pushed index with no network.

**The coverage arithmetic, and the two different reasons a sheet has no file.** Measured 2026-12-08 against a
centre of 495 fixtures and 286 published lineup sheets:

    243 fixtures in the file      both squads complete (11 + bench a side)
     43 sheets have no file       20 on the 365 player-id space, 23 with no field both sides can state
    209 fixtures have no sheet    the ceiling is lineups, not statistics

**The 20 and the 23 are not the same problem.** A sheet whose players are 365 athlete ids is *looking in the wrong
place*: the numbers exist, and a player-id crosswalk between 365 and the stats source is what closes it. A fixture
with no field both sides can state is *the data cannot be stated symmetrically*: there is nothing to show, and no
amount of cleverness makes one. Never merge those two counts into one "missing" number - the first is a join and
the second is an absence.

Fields on 9,947 players: season block 9,230; appearances / minutes / yellow / red 9,230; goals and starts 8,416;
rating 7,775; assists 7,631; keeper fields 712 / 516 / 362 (keepers only). **Zero null values in the file**, so a
key that is present is always populated - a null renders as a dash, and a dash is a value claiming to be a fact.
A player with no page or no main-league row keeps his place and says why in `season_absent`.

Sources: the player page `fotmob.com/players/<id>/player` (page data `mainLeague`, which is the player's own
competition and season, named in his block - never the fixture's competition); the squad and the player ids come
from the published lineup sheet. No paid API, no login, no captcha. Reads are paced: `PLAYER_WORKERS` and
`PLAYER_SPACING` are the two knobs, and a 403/429 stops the run instead of pushing through it.
