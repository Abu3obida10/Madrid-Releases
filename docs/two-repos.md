# Two repos, two jobs

Written 2026-12-12 after the same wrong assumption twice in one night: that `Real-TV` held the data and
the builders. It does not.

## `Abu3obida10/Real-TV` - the app

The Android launcher: `launcher/` (Kotlin, `src/main` and `src/test`), `build.gradle`, `design/`, `docs/`,
`verification/`, `tools/`. No `data/`, no `scripts/build_match_center.py`, no `match_details/`.

A patch that changes a builder, a published JSON file, or a `data/` table does **not** belong here. Check
before applying: `git ls-tree -r <sha> --name-only | grep <path>`. A patch whose base sha is a
Madrid-Releases commit is a Madrid-Releases patch.

## `Abu3obida10/Madrid-Releases` - the data and the builders

`data/` (tables the builders read), `scripts/` (the builders and the guards), the published JSON files at
the root (`match_center.json`, `match_stats.json`, `match_channels.json`, `expected_lineups.json`, ...),
`match_details/`, `lineups/`, `pipeline/`, `worker/` (the deployed worker payload), `.github/workflows/`
(the lanes), and the `apk` branch the update links point at.

Every number reported to the user comes from a file **served from this repo on main**, not from a
checkout: fetch it with a cache-bust and read the stamp inside it.
