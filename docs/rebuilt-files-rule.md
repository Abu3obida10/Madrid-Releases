# A file the cycle rebuilds must never be edited by hand

Written 2026-12-06 after the same bug bit us twice in one night.

Several data files are rebuilt from the published copy at the start of every cycle. A hand edit to the working copy
survives until the next build and then disappears, with nothing in the log to say it was lost. That is worse than a
failed edit, because the report says "fixed" and the file says otherwise.

## The files

| file | who rebuilds it | what a hand edit loses |
|---|---|---|
| `team_canon.json` | `build_canon.py` | any name or id added to the working copy |
| `match_channels.json` | `build_canon.py`, `stable_keys.py` | canon sides, keys, channel rows |
| `match_center.json` | `proj_center.py`, `fix_centre_repairs.py` | canon, dates, team ids |
| `favorites_fixtures.json` | `build_favorites.py` | any favourite added by hand |
| `channel_alias_ar.json` | the alias layer | any alias added by hand |

Charlotte and Cincinnati were added to `team_canon.json` at 03:44Z and were gone from the 03:46Z publish, because
`build_canon.py` rebuilt the table from the published copy in between.

## The rule

**Any addition to a rebuilt file is a file plus a step, never an edit.**

1. The addition goes in a small source file under `data/` (for the canon: `data/canon_alias_additions.json`), with
   the id, the value and where it came from.
2. The builder reads that file **after** its own build and after merging the published copy, and **before** the
   document is assembled: `doc['teams']` is a snapshot, and the content stamp is computed from it, so an addition
   applied after that line never reaches the file.
3. The matcher's patch updates the source file, not the published one.
4. Prove it: run the builder twice in a row and confirm the addition is still there the second time.
