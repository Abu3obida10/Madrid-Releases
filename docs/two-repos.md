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

## The stats read window, and the budget that loses rows

`scripts/build_match_stats.py`:

- `WINDOW_PAST_DAYS = 12` (was 3) - a finished match older than this is never read, and stays a gap on
  screen. The centre keeps twelve days of finished matches, so the window spans it.
- `FINISHED_BACKLOG_PER_RUN = 60` - the number of finished matches one run will read. **This is what loses
  rows**: a match that falls behind the backlog and then leaves the window is never read at all. Five
  2026-12-07 matches were lost that way before the window was widened.
- `scripts/match_stats_gap.py` with `--baseline 0` is the guard. It counts finished matches in the centre
  with no stats row, so a row that slips is named rather than inferred from a count. Widening the window
  does not make the gap impossible; it makes it visible.

Measure the gap from `main`, not from a raw URL: raw.githubusercontent served a cached copy for minutes
after the commit landed. `git show origin/main:match_stats.json` is the file that is actually on main.
