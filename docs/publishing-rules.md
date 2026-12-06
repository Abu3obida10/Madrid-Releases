# Publishing rules for data files

These are the rules this repo's publishers learned the hard way. They apply to every lane that
writes a root data file, not only to the ones that were written first.

## Never use `--allow-shrink` to get past `skipped_regression`

`pub_api.py` refuses a push when the local copy carries fewer non-null values than the live one. That
refusal is not an obstacle: it is the guard telling you the builder dropped a field.

Worked example (2026-12-06, `team_stats.json`): a new builder rebuilt each match entry from the
league table, and the push was refused three times, dropping 1,238, then 235, then 229 values. The
missing values turned out to be `head_to_head` - a block the builder never produced because it
constructed the entry from scratch. The fix was to start from the previous entry and update it, not
to open the door with `--allow-shrink`. After the fix the difference was zero and the push went
through with the guard still armed.

Rules that follow from it:

* Start a rebuilt entry from the previous entry (`rec = dict(old)`), then overwrite the fields the
  new source actually provides. Anything a colleague adds later then survives the rebuild.
* A `None` from a source must never overwrite a value an earlier read proved. Filter the update, not
  the whole entry.
* Carry forward what the new source cannot give (squad, form, top scorers, possession) keyed by the
  team id, so a different team never inherits another team's numbers.
* If the guard refuses a push, diff the two files before touching anything: flatten both to
  `path -> value` for non-null leaves and look at the lost paths. That is how `head_to_head` was
  found in one step.

## A new root data file must be registered in the same commit

`scripts/make_state.py` exits when a root data file has no `MAIN` entry, which fails the cycle-stamp
Action for the whole team. Add the entry (`"<file>": "<collection key>"`) in the commit that first
publishes the file. There is no fallback by design: a guessed collection key would hide the next
unregistered file.

## Never run `build_channels.py`

It reads five curation files that were lost with the sandbox. The published `match_channels.json` is
more correct than anything the builder can produce without them.

## A field the app renders must be in the file

`team_crests.json` had 695 crests and the app still showed empty squares, because no app-facing file
carried a crest field. If the app needs a value to render something, that value belongs in the data
file, with `null` (never a placeholder string) when it is unknown.
