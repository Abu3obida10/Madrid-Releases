# match_details_orphan/

Detail documents for a fixture the centre serves under another key. Each one was resolved by
`scripts/resolve_duplicate_details.py`: the fields the served document was missing were carried into it and named in
its `from_orphan`, and then the file was moved here instead of being deleted.

Nothing reads this directory. It is not served, and `scripts/orphan_details_guard.py` counts it separately
(`archived`) so it is never confused with a detail file the app can open.

## How a file comes back

Automatically, on the next details cycle. `scripts/rekey_orphan_match_details.py --from-archive` runs in
`refresh-match-details.yml`; it reads this directory, places each file by its fixture (date, both sides, competition,
no kickoff time) and, when the centre now carries that fixture under a key with **no** document, copies the file to
`match_details/<the centre's key>.json` and records `rekeyed_from`. That is the case the centre creates when it
re-announces a kickoff for a fixture it had published as `date|NA|...`: the document the app asks for is rebuilt from
the archived read instead of waiting for the sources to be read again.

The archived file stays after a restore. This directory is an append-only record, not a working directory: a second
restore of the same fixture finds the copy in `match_details/` and does nothing.

## Why not delete

Measured on 2026-12-13: 62 files, 734,415 bytes, 1,109 values that disagree with the served document and 2,711
fields that sit inside list rows the served document does not have. Deleting them would have left those only in git
history, which is a record only while someone remembers to look.
