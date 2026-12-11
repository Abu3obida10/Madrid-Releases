# One rule for every published file

Owner 2026-12-12 (parent): fifteen published files stood still at once, and three different causes turned up in one day:

1. a guard failing on a file nobody had decided to publish (`ys_cards.json`) - fixed by recording the decision `hidden`;
2. a guard failing on a file with no writer at all (`match_satellite.json`) - archived;
3. a step that wrote a file and never `git add`ed it (`channel_early_reads.json`) - the assert refused and the commit never landed.

Those are not three bugs. They are one question asked three ways: **who writes the file, who reads it, and what happens when one of them is missing.**

## The rule

Every published file carries three things, and they are recorded, never inferred at the moment somebody needs them:

| | |
|---|---|
| **writer** | the script or workflow that produces it, named |
| **reader** | the launcher code that reads it, or the scripts that read it, named |
| **state** | one of the five below, written in `data/published_file_states.json` |

A file missing a writer or a reader does **not** stall a guard. It gets a state, and the state decides what happens to it.

## The five states

| state | meaning | what happens |
|---|---|---|
| `live` | writer and reader both named, written recently | nothing; the ledger reports it |
| `internal` | no launcher code reads it; only scripts do | served, but it is a working file - a reader added later is a decision, not a discovery |
| `external` | the launcher reads it and nothing in this repo writes it | published, produced elsewhere; the writer belongs in the record even when it is not in this repo |
| `unresolved` | the served list requires it and the scan cannot see its writer | stays published and counted. **A writer the scan cannot see is not the same as no writer**, and archiving a served file on that reading removes a file the app asks for |
| `archived` | no writer, no reader, not required by the served list | removed from the served list; the state stays recorded so the file is not "discovered" again next month |

Archiving is a **state**, not a deletion. The file keeps its row in the ledger and its reason in the states file. Deleting the file or the row is how a gap becomes invisible.

## The second half: written is not committed

A workflow that runs a script which writes a file must stage that file in the same job. `published_file_ledger.py --audit-add` answers it: for every workflow, the files the AST scan sees a writer for, the writers the workflow actually runs, and whether any `git add` line stages the result. It exits non-zero on a miss.

Two shapes count as staged: an explicit name, and `git add -A` - except for a file the same line excludes by name, which is a write committed by no run and is reported as its own finding.

## Why the numbers are printed

Every count in this repo's guards has been wrong at least once by not saying what it looked at. The ledger prints `files N · live N · internal N · external N · unresolved N · archived N`, so a zero means the files were read, not that the check was quiet.

## Usage

```
python3 scripts/published_file_ledger.py            # the table and the counts
python3 scripts/published_file_ledger.py --json     # the same, for a gate
python3 scripts/published_file_ledger.py --audit-add  # writes that are never staged; exits 1 on a miss
```
