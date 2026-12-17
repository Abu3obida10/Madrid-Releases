#!/usr/bin/env python3
"""Fail when a served file has readers in the pipeline and no writer that runs on a schedule.

Why this exists (2026-12-10): favorites_fixtures.json had a builder, a served copy and three lanes reading it, and
the only workflow that called the builder was refresh-channels.yml, which has had no schedule since 2026-12-06. The
file froze at 2026-12-07T23:42:59Z and stayed that way for 63.5 h with nobody told. Every guard in the tree passed
it: publish_integrity.py parses it and its row count held, file_manifest_guard.py only asks whether the worker
serves what the repo carries, and the stall check prints STALLED without failing. The missing fact was not the
bytes, it was the relationship: something reads this, and nothing runs to write it.

That relationship cannot be derived. Whether a workflow has a schedule can be read from the workflow, and whether a
file's bytes moved can be read from the worker, but who reads a file only exists in the code. So it is written down
once, by a person, in scripts/served_readers_evidence.json, the same way scripts/lineup_alias_evidence.json records
the pairs a listing proved. This script reads that table and derives the rest.

Verdicts:
  READ-BUT-UNSCHEDULED  the file has readers and no writer whose workflow has a schedule. Fails the run.
  STALE-EVIDENCE        the table names a file the worker does not serve. Fails the run: the table has rotted.
  NO READER             nothing reads it and nothing scheduled writes it. Reported only. Removing a served file is
                        a decision with its own evidence, not a guard's.
  DECIDED               the same shape, with the decision recorded in the table's `decision` field. Reported, not
                        failed: a guard that cannot be passed by deciding is a guard that gets deleted instead.

usage: served_readers_guard.py [--repo-dir DIR] [--evidence PATH] [--manifest PATH]
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import json
import os
import re
import sys

SCHEDULE = re.compile(r'^\s{0,2}schedule:', re.M)


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def workflow_text(repo_dir, rel):
    path = os.path.join(repo_dir, rel)
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        if path not in _WARNED_MISSING_INPUT:
            _WARNED_MISSING_INPUT.add(path)
            print("WARN served_readers_guard: an input could not be read; nothing measured here, and the run continues")
        return None


def writer_schedule(repo_dir, writers):
    """(scheduled, [(workflow, 'schedule'|'no schedule'|'missing file')]) over a file's writers.

    A writer with no workflow at all is a manual script and is not scheduled. That is the state this guard exists
    to name, not an error in the table.
    """
    seen, scheduled = [], False
    for w in writers or ():
        rel = w.get('workflow')
        if not rel:
            seen.append(('no workflow: %s' % (w.get('script') or 'unknown'), 'no schedule'))
            continue
        text = workflow_text(repo_dir, rel)
        if text is None:
            seen.append((rel, 'missing file'))
            continue
        ok = bool(SCHEDULE.search(text))
        scheduled = scheduled or ok
        seen.append((rel, 'schedule' if ok else 'no schedule'))
    return scheduled, seen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo-dir', default='.')
    ap.add_argument('--evidence', default=os.path.join('scripts', 'served_readers_evidence.json'))
    ap.add_argument('--manifest', default='manifest.json')
    a = ap.parse_args()

    ev_path = a.evidence if os.path.isabs(a.evidence) else os.path.join(a.repo_dir, a.evidence)
    try:
        evidence = load_json(ev_path)
    except (OSError, ValueError) as e:
        print('served_readers_guard: cannot read the evidence table %s: %s' % (a.evidence, e))
        return 1
    try:
        served = set(load_json(os.path.join(a.repo_dir, a.manifest)))
    except (OSError, ValueError) as e:
        # No manifest is not "no files": it is no list to compare against, and a guard that answers "fine" to a
        # question it could not ask is the shape this repository has been bitten by before.
        print('served_readers_guard: cannot read %s: %s - nothing compared' % (a.manifest, e))
        return 1

    files = evidence.get('files') or {}
    unscheduled, no_reader, rotted, decided, removed = [], [], [], [], []
    for name in sorted(files):
        rec = files[name] or {}
        if name not in served:
            if rec.get('decision'):
                removed.append((name, rec['decision']))
            else:
                rotted.append(name)
            continue
        readers = rec.get('readers') or []
        scheduled, writers = writer_schedule(a.repo_dir, rec.get('writers'))
        if readers and not scheduled and rec.get('decision'):
            decided.append((name, rec['decision']))
        elif readers and not scheduled:
            unscheduled.append((name, readers, writers))
        elif not readers and not scheduled:
            no_reader.append((name, writers))

    print('served_readers_guard: %d served file(s), %d with a reader record, %d read with no scheduled writer, '
          '%d with no reader at all, %d decided, %d removed by decision, %d recorded but not served'
          % (len(served), len(files), len(unscheduled), len(no_reader), len(decided), len(removed), len(rotted)))
    for name, readers, writers in unscheduled:
        print('  READ-BUT-UNSCHEDULED %s' % name)
        for r in readers:
            print('      read by  %-42s %s' % (r.get('path'), r.get('uses') or ''))
        for wf, verdict in writers:
            print('      written  %-42s %s' % (wf, verdict))
    for name, writers in no_reader:
        print('  NO READER  %-40s nothing reads it; %s' % (name, ', '.join('%s (%s)' % w for w in writers) or 'no writer'))
    for name, why in decided:
        print('  DECIDED    %-40s %s' % (name, why))
    for name, why in removed:
        print('  DECIDED-REMOVED %-35s no longer served, kept in the tree: %s' % (name, why))
    for name in rotted:
        print('  STALE-EVIDENCE %-37s the table names it, the worker does not serve it' % name)
    missing = served - set(files)
    if missing:
        print('  UNRECORDED %d served file(s) have no reader record yet; the table grows as each is read'
              % len(missing))
    return 1 if (unscheduled or rotted) else 0


if __name__ == '__main__':
    sys.exit(main())
