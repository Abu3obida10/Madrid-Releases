# One fixture identity: where it has landed, and what is left

Owner 2026-12-07. The centre, its projection, the centre guard and match_stats each decided what "the same fixture"
means, and two of them decided it differently. `scripts/match_identity.py` is now the one function. This note exists so
the next session does not rediscover the list.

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

## The stats file's key space: 320 of 366 rows sit outside match_channels

Measured 2026-12-07 03:42 on main `0a89e5b`, joining `match_stats.json`'s `match_key` against `match_channels.json`:

* 366 stat rows, **320 of them keyed to something match_channels does not carry** (87%);
* 297 of those 320 are the same fixture under a key match_channels keeps in `legacy_keys`;
* 11 more share a `fotmob_match_id` with a match_channels row;
* 12 are explained by neither, all slug-form: `2026-12-05|15:00|manchester-united|coventry-city`,
  `2026-12-06|12:00|al-jeel|al-anwar`, `2026-12-06|12:00|burnley-fc|preston-north-end`,
  `2026-12-06|12:20|al-oruba|al-tai`, `2026-12-06|13:00|beşiktaş-jk|samsunspor`.

Among the 320, the key shapes are 278 slug-form (`date|time|home-slug|away-slug`), 33 hash (`h........`) and 9 `ys:` ids.
So this is mostly one key-shape difference rather than 320 different fixtures: the stats file was built on slug keys while
the centre moved to id keys, and `legacy_keys` is the bridge that already exists. A normalisation that follows
`legacy_keys` first and falls back to `fotmob_match_id` closes 308 of the 320; the 12 residuals need a look of their own,
because nothing in match_channels claims them.

`stats_guard.py` reports this as a WARN ("identity gap, published anyway"), which is why it stayed invisible: a row keyed
outside the match list can never join to a fixture card, so a match can carry full stats and show none, and neither file
calls it an error. Read this before deciding the stats rekey.
