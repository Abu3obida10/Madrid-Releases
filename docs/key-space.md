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
