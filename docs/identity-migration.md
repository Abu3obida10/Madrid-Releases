# One fixture identity: where it has landed, and what is left

Owner 2026-12-07. The centre, its projection, the centre guard and match_stats each decided what "the same fixture"
means, and two of them decided it differently. `scripts/match_identity.py` is now the one function. This note exists so
the next session does not rediscover the list.

**Which key does the app actually use?** Neither file's key field. In 0.1.24 `StatsBook.key(MatchInfo)` builds the
key itself and `StatsBook.parse` compares it to `matches[].match_key` in `match_stats.json` with exact string equality -
a linear scan, `areEqual`, no map, no fallback, no normalisation. The sequence is: pattern `yyyy-MM-dd|HH:mm`, zone UTC,
format the kickoff, append `|ys:` plus the home ysId, then `|ys:` plus the away ysId. `MatchJson` supplies those ids
from `match_center`'s `home_team_id`/`away_team_id` and the kickoff from its `kickoff_utc`. Across all 149 decompiled
files there is not one reference to `key_map` or `rekeyed_from`, and the app never reads `match_channels.json` at all -
its URL list is match_center, match_stats, team_crests, live_ticks, news, player_names_ar and channels_frequencies.

Read off the 0.1.24 bytecode by the verifier, 2026-12-07 03:50. `StatsBook` is effectively identical in 0.1.22 and
0.1.23, so this is not a 0.1.24 regression. It settles the question this note used to leave open: the app does not ask
a file what a fixture is called, it computes the name itself and looks for that string, so the only thing that matters
about a stats row's key is whether it is that exact string. Two consequences: a fixture whose match_center row carries
no team id cannot be keyed at all, and match_channels' key scheme cannot break the app - it is a question for our own
tooling only.

## Landed

| consumer | commit | how it was checked |
| --- | --- | --- |
| build_match_center | 10548cd | match_center.json rebuilds identical apart from a live score timestamp |
| project_center_from_channels | 10548cd | same run, centre 414 -> 414 rows, added 10 |
| centre_guard | 10548cd | same six centre-only rows before and after |
| build_canon (name folding) | this commit | every Arabic name in the canon and channel tables folds identically under the old local norm and the shared one (316 tests) |
| match_stats | reverted, see below | it moved a row off the centre key, so it is not landed |

## Reverted, with the reason

Switching build_match_stats to the shared key moved the Boca Juniors v Platense row from
`2026-12-02|23:00|ca-boca-juniors|club-atlético-platense` to `2026-12-03|23:00|ys:10077|ys:10089`, and no centre row
carries that second key. Row count stayed at 366 and REKEY_CENTRE went 320 -> 319, so the change looked harmless in
the numbers and was not harmless in the file: a stats row keyed to a key the centre does not have is a row a client
joining on the centre key cannot find. It is reverted until the two rows that normalise to the same key are identified.

## The lesson that reshapes the rest

`fixture_key` is a name-only fallback, not a fixture identity. The strongest lane in the build, `fill_channels_from_centre`,
decides a fixture by team id first, falls back to a name only when there is no id, refuses names the canon marks
ambiguous, and skips a centre row whose `date` field disagrees with its kickoff. `match_identity.fixture_key` knows
nothing about ids, so switching that lane to it would be a downgrade.

The right shape, and the next session's first job: lift `fill_channels_from_centre`'s id-first-then-name decision into
`match_identity` as the one function, and let the centre, its projection and the guard call that, with `fixture_key` as
its name-only fallback. Bigger than a switch, and not a change to start at the end of a night.

Check the premise before every switch. A list that shrinks because an item was wrong is worth more than a list that
empties because commits were made.

## The seven lanes, classified

| lane | what it actually decides | verdict |
| --- | --- | --- |
| build_canon `canon_of` | team cids by alias/slug/fotmob, then a kickoff string | name folding switched (3219fb7); the kickoff string is a separate change |
| channel_merge | channel and platform labels, never a fixture | off the list: a category error to switch |
| fill_channels_from_centre | id first, name second, ambiguity refused | off the list as a consumer: it is the model the shared function should adopt |
| merge_same_identity | canon cid pair + day | off the list: already id-based |
| merge_postponed_duplicates | raw whitespace-collapsed name pair, no folding | real candidate, and it merges rows, so it needs its own before and after |
| ys_channel_layer | (kickoff_utc, folded names) tier key | real candidate, name-only tier of a lane that also matches by similarity |
| live_job | match_key and ys_match_id | off the list: no name identity to switch |

## Still open

1. `match_stats` - the Boca Juniors v Platense row moved onto `2026-12-03|23:00|ys:10077|ys:10089`, a key no centre row
   carries, and it is reverted until both rows are in hand. Rows stayed 366 and REKEY_CENTRE only moved by one, so the
   numbers said harmless while a row had left the join.
2. The centre guard's 10 missing and 8 centre-only rows against its docstring's "zero every cycle": either the shared
   function explains them and the docstring becomes true, or the docstring is wrong and should say so.
3. The feed gate's sportId assertion, so a table from another sport cannot pass every schema check under a football name.
4. `match_scorers.json`: 19 goals with no name (17 live_ticks_365, 1 official_confirmed, 1 audit_disputed_name) and 5
   with no type, all official_confirmed. The gate's rule is in place (null name allowed and counted, empty refused, an
   empty scorers list on a scored match refused), so those 19 will land as null rather than as a lie.
5. The channel gap, measured properly: 406 fixtures, 133 with no channel, 117 not_yet. By date, past 343 with 83
   missing, today 10 with none missing, future 53 with 50 missing. The "203" we had been quoting was the row count of
   match_satellite_verified.json, not a channel count. The 83 past ones are a backfill: `.github/workflows/
   backfill-channel-layer.yml` runs `ys_channel_layer.py --backfill` manually (one GET per page, 62 s apart, about 86
   minutes for 83 pages) and writes channel_ys_layer.json only; the next channels refresh applies it.
6. `channel_not_in_frequency_file` on match_center (1 row), the same class as the satellite layer's 30.
7. Four fixtures now carry scorer rows under x-id keys because no row existed to attach them to:
   `2026-12-06|20:00|x6fad8f|x4dfaae`, `2026-12-06|20:30|x9d3fc2|x0b0149`, `2026-12-06|13:00|xe2c2d6|x9a4fd0`,
   `2026-12-06|18:00|x74dea5|xb61d53`. That is the identity problem landing in a second file: the goals are sourced and
   correct, but the key they hang on is an opaque pair no other lane can join by name.

## The stats join: measured, fixed, and what is left

Measured on main `f84803e` before the fix:

* 366 rows in `match_stats.json`, and all 366 resolve to a `match_center` row;
* the app's computed key found **46** of them, so **320 rows could never be joined**, and each of those fixtures showed
  «لا توجد أرقام لهذه المباراة بعد» and «لا توجد مواجهات سابقة في التغذية» - a message saying the data is missing, not
  a dash a reader would take as a design choice;
* the failing 320 were 30 `h<hex>|h<hex>` keys, 279 plain team-name or `n:<arabic>` or raw-number keys, 8 `ys:|ys` keys
  with no matching fixture, and 3 mixed (the verifier's corrected breakdown; an earlier pass said 309 hex rows and 313
  misses, both wrong).

Fixed here by deriving the app's key for every row from the `match_center` row it already resolves to, instead of
translating one key shape into another:

* `match_identity.app_stats_key(centre_row)` is that key, written from the bytecode sequence;
* `build_match_stats.py` keys each row to it, replacing the block that copied the centre's own key;
* `scripts/rekey_match_stats.py --write` applied it to the published rows, keeping the old key in `rekeyed_from` and
  repointing `key_map` so anything that follows the map still lands on the row;
* `tests/test_stats_join_key.py` writes the format out again from the bytecode, independently of the helper, and runs it
  over the published files. It failed on 276 rows before the change and passes after;
* `stats_guard.py` now fails a run when a row the centre can key carries any other string, instead of comparing keys to
  another file. The old check compared against `match_channels`, where 320 of 366 rows sat outside and every one of
  them was reachable: it could only get quieter, which is not a guard.

Result: **322 of 366 rows carry the key the app computes**, verified by running the app's own format over the file.
The remaining 44 are not a stats defect - see the next section.

## The 46 match_center rows with no team id

44 of the 366 stats rows belong to a `match_center` row with no `home_team_id` and/or no `away_team_id`. The app
cannot form the key for those fixtures either, so no stats key can reach them: 14 rows miss an away id, 8 a home id,
22 both. 46 centre rows are affected; two of them carry no stats row.

The cause is not one thing, and "the two disagree, so the id was withheld" is true for seven of them and misleading
for the rest. Classified by the shape of the row's `canon` (which is `<kickoff>` plus two sides, each either
`ys:<id>` or `n:<name>`):

| canon shape | rows | what is actually missing |
| --- | --- | --- |
| `n:name` + `n:name` | 22 | no identity at all: neither side was ever given an id. Nothing to resolve, the ids have to be sourced. |
| `ys:id` + `n:name` | 12 | one side has an id, the other is a name only. Absent, not withheld. |
| `n:name` + `ys:id` | 3 | the same, reversed. |
| `ys:id` + `ys:id` | 7 | the only real conflicts: both sides carry an id and at least one differs from the id the stats row's key names. |

So 37 of the 44 need an id sourced and 7 are disagreements. For those seven, filling the centre's ids from the canon
does not by itself fix the join: the app would then compute a key from the canon's ids, and that still would not
equal the key the stats row carries. They need either the stats row regenerated on the canon's ids or the canon
corrected - a decision about which id set is the fixture's identity, not a fill. `build_match_center.py`'s refusal
path exists for exactly this case, and one of the seven is the CAF fixture its own comment describes: `ys:2529`, the
Saudi Al Hilal, named against `ys:102769`, Al Hilal Omdurman.

Reaching 366 of 366 therefore means sourcing 37 ids and settling 7 identities. Nothing here invents an id to make the
count go up.
