# The lineups lane driver

These five files are the lane's engine, not the repo's published feed. They are here because until 2026-12-09 they
lived only in `/tmp`, and the sandbox restarted under them twice in one morning. The rules they apply are the
published ones: the matcher is `scripts/build_expected_lineups.py::resolve`, the merge is
`scripts/merge_lineups_export.py`, the export is `scripts/export_lineups.py`. Nothing here decides identity.

| file | what it does |
| --- | --- |
| `run_cycle.py` | the cycle itself: runs each step on its own, records `ok` / `failed` / `blocked_by` per step, and prints `failed: [...]`. Never a `&&` chain |
| `build_dataset.py` | one cycle: reads the centre, the 365 day listings and the game pages, applies the SofaScore overlay payload, resolves every fixture through the published matcher, writes `expected_lineups.json` |
| `diffrun.py` | compares this cycle's dataset with the previous one: gained, lost, flipped, dropped-with-an-XI, reordered |
| `source_first_seen.py` | the arrival ledger: when each source first published a sheet for each fixture, so the lead time is a measured number |
| `ss_overlay.py` | the SofaScore side: the browser pass payload, the retirement ledger, `ss:` namespaced ids |
| `seen_ledger.py` | the oldest sighting of a side's sheet, kept beside the current one: `first_seen_ever_utc` never resets |
| `read_stamp.py` | what one page read leaves on a row: a read time or nothing, and an `attempted_at` for a failed read |

## The one thing that is not in the repo yet

Every one of them names its working files by an absolute `/tmp` path (`/tmp/expected_lineups.json`,
`/tmp/cache365`, `/tmp/lineups_seen.json`, ...). That is the sandbox work directory, and it is where the lane has
always written. Moving the code here stops the code being lost; it does not stop the *state* being lost, and the
state is what a restart actually takes. Parameterising the work root is the next patch, not this one, because
rewriting 61 KB of path literals in the same patch that first commits the files would put a real behaviour change
behind a move that is supposed to have none.

Run it as:

    LINEUPS_REPO=/tmp/repo python3 scripts/lineups_lane/run_cycle.py

`run_cycle.py` runs each step on its own and prints `failed: [...]`. Every step names a file in this directory (or
`scripts/export_lineups.py`), and the cycle runs from here, so the copy that executes is the copy that ships.

`build_shards.py` is gone (2026-12-09, owner). It was already out of the cycle - its output was reset every cycle and
never published - but it was the one file in this directory that would write `lineups_index.json` and `lineups/` if
someone pointed `LINEUPS_REPO` at a real checkout. Dead code that cannot write to a published file is dead code; dead
code that can is a live risk with nothing behind it. `tests/test_lineups_lane_writes_nothing_published.py` now holds
the rule with no exceptions: no lane script writes a published file, and the only writer of the export handoff is
`scripts/export_lineups.py`.

On 2026-12-09 the publisher deleted `scripts/build_lineups_day.py` (`b84e2a382`) and fixed this file in the repo. The
lane kept running its older `/tmp` copy, which still called the deleted builder. The step died, the `&&` chain
swallowed `diffrun` and `source_first_seen` with it, and the cycle read as quiet.
