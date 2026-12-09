# The lineups lane driver

These five files are the lane's engine, not the repo's published feed. They are here because until 2026-12-09 they
lived only in `/tmp`, and the sandbox restarted under them twice in one morning. The rules they apply are the
published ones: the matcher is `scripts/build_expected_lineups.py::resolve`, the merge is
`scripts/merge_lineups_export.py`, the export is `scripts/export_lineups.py`. Nothing here decides identity.

| file | what it does |
| --- | --- |
| `build_dataset.py` | one cycle: reads the centre, the 365 day listings and the game pages, applies the SofaScore overlay payload, resolves every fixture through the published matcher, writes `expected_lineups.json` |
| `build_shards.py` | splits the dataset into the per-day shards the app reads |
| `diffrun.py` | compares this cycle's dataset with the previous one: gained, lost, flipped, dropped-with-an-XI, reordered |
| `source_first_seen.py` | the arrival ledger: when each source first published a sheet for each fixture, so the lead time is a measured number |
| `ss_overlay.py` | the SofaScore side: the browser pass payload, the retirement ledger, `ss:` namespaced ids |

## The one thing that is not in the repo yet

Every one of them names its working files by an absolute `/tmp` path (`/tmp/expected_lineups.json`,
`/tmp/cache365`, `/tmp/lineups_seen.json`, ...). That is the sandbox work directory, and it is where the lane has
always written. Moving the code here stops the code being lost; it does not stop the *state* being lost, and the
state is what a restart actually takes. Parameterising the work root is the next patch, not this one, because
rewriting 61 KB of path literals in the same patch that first commits the files would put a real behaviour change
behind a move that is supposed to have none.

Run order, as the lane runs it:

    cd /tmp && python3 build_dataset.py \
      && LINEUPS_REPO=/tmp/repo python3 build_shards.py \
      && python3 diffrun.py && python3 source_first_seen.py \
      && python3 /tmp/repo/scripts/export_lineups.py
