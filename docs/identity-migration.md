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

## Remaining, in blast-radius order

1. `build_canon.py` `canon_of` - the name folding is switched to the shared one. What is NOT switched is the kickoff
   string `canon_of` builds its key from (kickoff[0:19] plus the two cids): that is the next piece, and it needs the
   builder run against its own /downloads inputs rather than the repo copies, so its output can be compared.
2. `channel_merge.py` and `fill_channels_from_centre.py` - both decide whether a broadcast reaches a card.
3. `merge_same_identity.py` and `merge_postponed_duplicates.py` - a wrong merge here duplicates or loses a fixture.
4. `ys_channel_layer.py` and `live_job.py` - last, both are fed by the others.
5. `match_stats.json` again, once the Boca row is explained.
6. The centre guard's six-to-eight centre-only rows: a row the centre has and nothing else does is the same identity
   question. Either the shared function explains them and the docstring's "zero every cycle" becomes true, or the
   docstring is wrong and should say so.

One lane per commit, each with its own before-and-after, never one sweep: a sweep gives one table and no way to tell
which lane moved which row.
