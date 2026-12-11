# Guards that stopped something

One line per guard that refused a build it should not have refused, or reported a number it was not measuring.
A guard that stops a healthy build is not a cautious guard: it is an outage with a reason attached, and the reason
is only useful if it is written down.

## 2026-12-11

| guard | when | what it stopped | why | fix |
| --- | --- | --- | --- | --- |
| `check_match_satellite.py` | 13:47–14:14Z | every lane that runs `make_state.py`: `live-lane-mirror` (#1940 and earlier, `match_live.json` frozen at 13:35:54Z for 41 minutes), `refresh-live-news` (#1, ticker frozen at 09:16:59Z for 6 hours) | the guard wrote `data/satellite_coverage.json` on every run; no lane stages that file, so `push.sh` refused with `uncommitted: data/satellite_coverage.json` | `b57867be` — the guard reads the baseline and never writes it |
| `check_match_satellite.py` | 13:04Z | the news build (`refresh-live-news` #1) | the pre-`78e10cf5a` version refused on 151 rows with no `system`, which are coverage gaps and not corruption | `78e10cf5a`, `95185b0a` — rows publish with their counts; the gate is on the direction |
| `check_match_satellite.py` (coverage counter) | from `53cbac0f` | nothing — it reported `rows_without_system: 0` over a file carrying 151 | the count ran after the witness branch, which `continue`s past it | `95185b0a` — counting happens before that branch |
| `refresh-competition-tables.yml` step `State, check, commit, push` | every run until 16:24Z | the tables publish, whenever `league_scorers.json` was absent | `league_scorers.json` was the one member of `BUILT` with no `if [ -f ]` guard, so `cp` returned 1 and the publish step failed | `0993d026` — guarded like its siblings |
| `tests/test_competition_tables_push_loop.py` | until 16:24Z | the whole suite (two red tests) | the fixture tree carried stubs for `make_state`, `push_verify` and `push.sh` but not `scripts/run_tests.py`, so the step died on a missing file rather than on the missing optional file it tests | `0993d026` — the fixture carries the suite it runs |

## Standing rules that came out of these

- §11 A guard prints `judged / accepted / refused` every run. A guard that does not print them is not a guard.
- §12 No `--enforce` on a guard that has not been measured against a real published file for at least one clean cycle.
- A check that writes a file its caller did not ask for stops the caller from publishing.
