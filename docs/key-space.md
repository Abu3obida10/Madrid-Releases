# Key space: one fixture, four ways to name it

Every file below names a fixture with `match_key`, but they do not all use the same string yet.
`match_channels.json` is the list of matches (parent, 2026-12-06 03:31Z), so **the channel key is
canonical**. The other files are mid-migration and say so in their own fields.

## Resolution order a consumer must use

1. **`match_key`** - direct hit.
2. **the row's own `legacy_keys`** - the aliases that row carries.
3. **`match_channels[].legacy_keys`** - the aliases the channel layer knows for that fixture.
4. **`match_stats.key_map`** - `{old -> new}`, top level of `match_stats.json`.

A consumer that stops at step 1 sees zero matches today. A consumer that walks all four never has to
know which file was published first, which is the point: deploy order stops mattering.

## Where each file stands (measured 2026-12-06T01:57Z, live pair)

| file | row key | alias fields on the row | resolves to a channel key |
|---|---|---|---|
| `match_channels.json` | `matches[].match_key` | `legacy_keys` on 386/386 rows | canonical, nothing to resolve |
| `match_center.json` | `matches[].match_key` | `legacy_keys` on 329 rows | 55 direct + 329 own `legacy_keys` + 2 via channel aliases = 386/394; **8 unresolved** |
| `match_live.json` | `rows[].match_key` | none | 0 direct, 264 via channel aliases; **20 unresolved** |
| `match_stats.json` | `matches[].match_key` | `rekeyed_from` per row, `key_map` at top level | 0 direct, 339 via channel aliases; **31 unresolved** |
| `match_scorers.json` | `rows[].match_key` | `match_key_source` records where the key came from | 0 direct, 235 via channel aliases; **20 unresolved** |
| `match_alerts.json` | `alerts[].match_key` | none | 0 direct, 50 via channel aliases |
| `match_table.json` | none | league tables, keyed by `league_id`, rows are teams | not applicable |

## Who reads what

| reader | file | field it joins on |
|---|---|---|
| app details screen, stats (`StatsReader.kt`) | `match_stats.json` | `matches[].match_key` -> `matches[].stats[]` |
| app alerts | `match_alerts.json` | `alerts[].match_key` |
| `scripts/stats_guard.py` | `match_stats.json` + `match_channels.json` | fails when a row's key is outside `match_channels` |
| worker `/debug` `centre_gap` | `match_center.json` + `match_channels.json` | key, `legacy_keys`, and a normalised `date|home|away` identity |
| worker `/debug` `stats_audit` | `match_stats.json` + `match_channels.json` | key, channel aliases, `key_map`; reports unmatched count |
| `scripts/project_center_from_channels.py` | writes `match_center.json` from `match_channels.json` | sets `legacy_keys` on each row it projects |
| `scripts/ys_channel_layer.py` | writes channel aliases | `legacy_keys` |

App-internal lookups for `match_center` / `match_live` / `match_scorers` are not verified here: the app
source is not in this repo. The counts in the table above are what the published files actually contain.

## Two rules that keep this from breaking

* **`key_map` is cumulative.** A key that was ever published as an alias stays in the map after its row
  settles. A map that shrinks re-opens exactly the window it was added to close, because a client that
  cached the old key can appear at any time. `build_match_stats.py` merges the previous file's map and
  follows chains (`old -> mid -> new`) to the final key.
* **Do not re-key `match_stats.json` alone.** `match_center.json` and `match_live.json` still carry the
  old shape, so a stats-only re-key drops the join for every fixture the app resolves through them.
  Re-key stats + center + live in the same window, or ship the consumer that walks all four steps first.

## ys team id -> 365 competitor id (`ys_365_crosswalk.json`)

A match key can carry team ids (`2026-12-06|16:00|ys:10014|ys:10011`) instead of names. Those `ys:` ids are
not 365scores `competitor.id`s - they are different id spaces (`ys:101745` against `365:8200`) - so any code
that compares the two directly never matches. `ys_365_crosswalk.json` is the bridge, built by
`scripts/build_ys_365_crosswalk.py`.

A pair is accepted only when the Arabic name matches exactly one 365 competitor at that kickoff, the kickoff
matches that game within 60 seconds, and neither side of the pair appears in another accepted pair.
Rejected candidates are written to the file with their reason, so a miss stays auditable instead of silent.

Build of 2026-12-06: 298 accepted pairs over 305 ys ids, 9 conflicting pairs dropped, 224 candidates rejected
for no exact name match at the kickoff. The worker reads this file to translate a key's ids before comparing
them with the feed; the raw id stays as the fallback when no pair exists.

## One known duplicate in the channels layer, recorded so it is not re-reported as drift

`match_channels.json` carries 66 rows for 2026-12-06 against the centre's 65. The extra row is not a missing
fixture and not a postponed one: the same match, ويلييتي سبورت v بترو أتلتيكو at 16:00, is in the channels file
twice because the source listed it under two id schemes, `2026-12-06|16:00|fm:1799393|fm:101668` and
`2026-12-06|16:00|ys:1799393|ys:101668`. That is the same shape as الرجاء البيضاوي under `fm:102049` and
`ys:102049`: one club, two id spaces, not two clubs. The centre keeps one row for the fixture, which is why the
counts differ by one on that date and by zero on every other. Any future comparison should match a fixture by
identity or through both id schemes rather than by counting rows per date.
