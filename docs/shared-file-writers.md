# Writers of a shared file: two shapes, one symptom

Owner 2026-12-07 (parent): "this build has five workflows that each rebuild a shared file from their own checkout and
push it. Every one of them will hit this same race, and each has been fixed separately as it broke. Write a short note
in the repo naming the pattern and pointing at the shape of the fix, so the sixth one does not get discovered the same
way."

The symptom is always the same: a field that was there is not there any more. A stamp that says a file is fresh over
content that is older. An entry that lost its `checked_at`. Nobody changed it deliberately and nothing looks broken.

It has two causes, and they are fixed differently.

## 1. A workflow losing the push race

A job builds a file from the checkout it started with, pushes, is rejected because another lane pushed first, resets to
`FETCH_HEAD`, and then either publishes what it built on the old base or lays a kept copy of the generated file over
the new one.

The shape of the fix, as applied in `.github/workflows/refresh-lineups.yml` and
`.github/workflows/refresh-match-details.yml`:

* `git fetch -q origin main` and `git reset -q --hard FETCH_HEAD` **before** the first build, so attempt one is not
  built on a checkout that can be many minutes old;
* keep only what the run *read* (source pages, per-match files), never a generated index or shard;
* after a rejected push, copy the kept reads back and **re-run the writers** on the new base, so generated files are
  built from the base being pushed onto;
* treat a lost race as a retry, not a failure - but keep `push_verify` a hard failure. It is the check that catches
  publishing bytes the builder did not write, and softening it hides exactly the defect this note is about.

## 2. A script replacing a shared document instead of merging into it

A builder constructs its output as a fresh dict and writes it over a file another lane also writes. Everything it did
not author is destroyed, every run, with no race involved.

The shape of the fix, as applied in `scripts/build_match_details.py` and `scripts/merge_lineups_export.py`:

* read the existing entry and **update it** with the fields this writer owns; never replace it with a dict of only
  those fields;
* keep a whitelist (`INDEX_FIELDS`) in step with what upstream actually produces - a field that exists upstream and is
  dropped by a whitelist is the same loss as a field that stopped being true;
* recompute the document's own aggregates (`entries_with_checked_at`, `oldest_checked_at`, counts) from the entries
  before writing, so a base that lacks them gets them back rather than losing them;
* if the writer cannot run its own guard (a missing constant, a missing input), refuse the write and say which guard
  and which file - never crash the step with a traceback.

## The test for the next one

Before changing a shared file, grep the repo for every writer of that path, and for every reader of each field you
touch. If two lanes write it, the change is not done until both either preserve the field or agree who owns it. The
same rule covers renames: grep the consumers and fix them in the same commit.

## Three shapes of the same symptom

2026-12-07 produced three failures that looked identical from outside - a number that is wrong and looks fine - and
each had a different cause. They are worth reading together, because fixing one does not fix the others.

1. **A writer replacing a document it does not own.** Covered above. `build_match_details.py` wrote a fresh dict over
   the publisher's entries every run. The cure is update-in-place with an owned-field whitelist, never a replacement.

2. **A workflow losing a race.** A job builds on the checkout it was given, the base moves while it builds, the push is
   rejected, and the retry either does not exist or re-runs the expensive build on the new base. The cure, as applied in
   `refresh-match-details.yml` and `refresh-competition-tables.yml`: fetch and reset to origin's head *before* the build,
   keep the built files, put them back on any newer base, and treat a lost race as a retry rather than a failure. A hand
   push on a file the workflow also writes is not a workaround for this: it is what makes the next run lose.

3. **A check that cannot fail.** `data/competition_coverage.json`'s write-if-changed compared a field the document does
   not have, so `None` equalled `None` forever and the file would have been written once and never updated again. The
   coverage page's per-day channel column counted a state value the four-state change had removed, so it read zero on
   every row while the data underneath was right. Both report success while being unable to fail. The test for a check
   is the same test as for a guard: it must have been seen to fail on the old code, and pass on the new.
