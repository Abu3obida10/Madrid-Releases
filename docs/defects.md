# Open defects, recorded so they are not lost

Owner 2026-12-09 (parent 12:59): five regressions appeared between `c55667b` (centre `ok: true`) and `552b08a`
(`ok: false`) while the shape of `match_center.json` did not change (1064 rows, 400 finished). Recorded here as the
review lane reported them; not yet verified in this repo, and nothing here is fixed.

| # | file | what changed | first row named |
|---|------|--------------|-----------------|
| 1 | `competition_standings.json` | four competitions lost their table: Turkish Super Lig, Moroccan Botola, Algerian Ligue 1, Championship. `competition_without_table` 1.2% -> 5.0% | - |
| 2 | `competition_standings.json` | the competition labelled "مباراة ودية" (friendly) went from having content to empty | - |
| 3 | `match_scorers.json` | 12 rows lost the scorer's name (`scorer_name_unknown` and `scorer_name_ar_missing` 0% -> 2.4%) | `2026-12-02\|19:00\|ys:4032\|ys:7854` |
| 4 | `match_stats.json` | `empty_stats_section` 18.6% -> 25.3% while records went 381 -> 443 | `2027-01-07\|20:00\|ys:10260\|ys:10261` |

Priority is 1 before the others: four competitions printing "no table" on the screen is worse than twelve missing
scorer names. The four competitions are all non-English, so the first suspect is the name matching, not the source.

## A gate that reads a content stamp as if it were a refresh time

`scripts/feed_gate/validate_feeds.py` gives `match_stats.json` `max_age_min: 240`, and the age it measures comes from
the file's own marker. `updated_at` on that file is a content stamp (measured 2026-12-09: the same body written again
keeps it), so a lane that runs every 30 minutes and finds nothing new looks four hours and older to the gate. The file
now carries `last_read_at` (2026-12-09), which is the field that answers the gate's question; the gate does not read it
yet.

## An unregistered root file that nobody owns

`manifest.json` sits at the repository root and is in no table `make_state.py` knows, so every run prints
`WARNING unregistered root file manifest.json ... LANDED IN THE FALLBACK GROUP`. It is a warning, not a failure, and
the lane it is attributed to is whichever commit last touched a root file. Recorded, not fixed.
