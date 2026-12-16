#!/usr/bin/env python3
"""Every fixture the app serves for today, tomorrow and the day after gets a lineups_index.json entry.

Owner 2026-12-07: the day shards were honest and useless at the same time. 47 of the 68 matches in the next
three days were absent from lineups_index.json, so every one of them read not_indexed: a screen that says "not
indexed" for two thirds of today's matches is the same as no lineup screen at all.

The index is built from the fixture list the app serves (match_center.json), not from whatever was indexed
historically. A fixture with no published XI is indexed with the state that says so, so the three sentences the
app has to draw stay three different sentences:

  not_covered   no source here carries an XI for this fixture (the honest default for a fixture with no read and
                no prediction). Owner 2026-12-09 (parent): this state was called `unavailable`, which reads as "a
                read failed" and was reported as five broken reads on 2026-12-08 when those five fixtures had no
                source game at all. A name that says the wrong thing costs real time.
  no_starters   the source said announced but carried no starters (published but empty)
  predicted     a predicted XI exists and rides in the shard's own `predicted` object, never in `lineup`

An entry is filled when the index has nothing for the fixture, and it says which state it filled it with. It is
updated only when the tree carries a better sheet than the row does: a row that says `predicted` while an
announced XI sits in lineups/ is the same defect as a row that says nothing at all.

Owner 2026-12-08 (parent): two entries can name one fixture after the centre moves a key, and the merge between them
is by what each knows, never by which key it sits under - `standard` with a file beats `predicted`, `predicted`
beats a placeholder, and a row that points at a file is never traded for a row that only describes one. The run
prints `index rows | upgraded | downgraded | dropped`, so a row that goes down a rank or loses a file is a number
on the line instead of a silence.

Usage: index_lineups_window.py [--window 3] [--full] [--write] [--today YYYY-MM-DD]

--full walks every day from today to the last day the centre carries, instead of the window. A scheduled fire
rebuilds today and tomorrow only, so a row whose slot moved further out was never revisited (owner 2026-12-09).

The index only moves up. Owner 2026-12-09 13:57 Cairo (parent): no run downgrades a row - a `standard` row whose sheet
is withdrawn keeps its state and its file until a read replaces it, and a `predicted` row whose prediction stops being
published stays `predicted`. That is a decision, not an oversight: this file is rebuilt every fifteen minutes from a
tree that can be missing a file for one run, and a run that downgrades on absence turns a transient into a verdict on
the screen. Every move this run makes is a number on the printed line, so a row that changes state is never a silence.
Whoever reads this later and finds the missing downgrade: it is deliberate, and this is where it is written down.
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:                                        # the shared rule for "which code wrote this file"
    from feed_stamp import code_sha
except Exception:                           # noqa: BLE001 - a tree without it writes the index without the field
    def code_sha(directory=None):
        return None


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTER = os.path.join(ROOT, 'match_center.json')
INDEX = os.path.join(ROOT, 'lineups_index.json')
PREDICTED = os.path.join(ROOT, 'expected_lineups.json')


def comparable(index):
    """The index without the field that names the writer.

    Owner 2026-12-09 (parent): built_from_sha describes the write, not the rows, so it is kept out of the comparison
    that decides whether anything changed - a code-only change must not move updated_at on a file whose rows are the
    same. The field is set at write time, after the comparison has been made.
    """
    return {k: v for k, v in index.items() if k != 'built_from_sha'}


def cairo_today():
    return (dt.datetime.utcnow() + dt.timedelta(hours=2)).date()


def has_prediction(row):
    for side in ('home', 'away'):
        if ((row or {}).get(side) or {}).get('starters'):
            return True
    return False


# Owner 2026-12-08 (parent): an entry's rank is how much it knows about this fixture's XI. The ranks exist so a
# merge can never trade knowledge for a placeholder - a published sheet is worth more than a prediction, and a
# prediction is worth more than a row that says nothing was published.
def rank(entry):
    e = entry or {}
    lt = (e.get('lineup_type') or '')
    if lt == 'standard':
        return 3 if e.get('file') else 2   # announced with starters, then announced and empty (it says so)
    if e.get('file'):
        return 2                            # a file under any other state is still a real sheet on disk
    if lt in ('predicted', 'lastStarting11'):
        return 2
    return 1                                # not_covered / unavailable / none / a placeholder that knows nothing


def from_published(row):
    """The index row the published expected_lineups.json implies for this fixture, or None.

    Owner 2026-12-09 13:56 Cairo (parent): the index upgrades a row from a file under lineups/ and never from the
    document the app is actually served. Measured on the file published at 2026-12-09T11:38Z: 26 rows said
    `unavailable` or `none` while expected_lineups.json carried eleven players for that fixture, and today's rows for
    the two Egyptian fixtures had been frozen at a 2026-12-07 verdict since the day they were created. A row that
    knows nothing while the published document knows eleven is the same defect as a row that says `predicted` while an
    announced XI sits in lineups/ - the source of the knowledge differs, the lie does not.

    `lineup_type` is `predicted` because that is where a sheet with no file under lineups/ rides, and the sides keep
    their own status in `status_by_side`, so an announced sheet is never dressed as a prediction or the reverse.
    """
    if not has_prediction(row):
        return None
    sides = {s: (row.get(s) or {}) for s in ('home', 'away')}
    sources = sorted({v.get('source') for v in sides.values() if v.get('source')})
    statuses = {s: v.get('status') for s, v in sides.items()}
    return {'file': None,
            'lineup_type': 'predicted',
            'source': sources[0] if len(sources) == 1 else ('mixed' if sources else None),
            'checked_at': row.get('checked_at'),
            'bytes': None,
            'error': None,
            'status_by_side': statuses}


def apply_published(entry, published_row):
    """(entry, upgraded, refreshed) for one index row against the published expected_lineups.json row.

    Owner 2026-12-09 13:56 Cairo (parent): a row inside the window is re-verified against the document the app is
    served. It takes the published XI when it knew less, and the published read time when that is newer - a row
    frozen at a verdict from another day is the defect, whether the verdict was `none` or a `predicted` nobody
    re-read. A row that points at a file under lineups/ keeps its own record: that file is the announced sheet, and
    the published document is not a better record of it.
    """
    implied = from_published(published_row)
    e = entry or {}
    if not implied or e.get('file'):
        return entry, False, False
    better = rank(implied) > rank(e)
    newer = str(implied.get('checked_at') or '') > str(e.get('checked_at') or '')
    if not (better or newer):
        return entry, False, False
    merged = dict(e)
    merged.update({k: v for k, v in implied.items() if v is not None})
    merged['note'] = ('the published document carried %s for this fixture at %s; the row took it'
                      % ('an XI' if better else 'a newer read', implied.get('checked_at')))
    return merged, better, True


def merge_kept(target, incoming, old_key):
    """Which of two entries for one fixture the index keeps, and what it carries from the other.

    Owner 2026-12-08 (parent): the old code deleted one of the two. A `standard` row pointing at a real lineup file
    was deleted in favour of a placeholder sitting at the new key, and the run counted that fixture as followed, so
    the index lost a published XI and reported success. Two rules now: a row that points at a file is never traded
    for a row that only describes one, and otherwise the higher rank wins. The row that goes says who covered it,
    and a file that is not carried is named on the surviving row instead of disappearing.

    Returns (kept_entry, upgraded, dropped_file).
    """
    target, incoming = target or {}, incoming or {}
    if incoming.get('file') and not target.get('file'):
        kept, other = incoming, target
    elif rank(incoming) > rank(target):
        kept, other = incoming, target
    else:
        kept, other = target, incoming
    kept = dict(kept)
    upgraded = 1 if rank(kept) > rank(target) else 0
    kept['merged_from'] = {'key': old_key, 'lineup_type': other.get('lineup_type'), 'file': other.get('file')}
    dropped = None
    if other.get('file') and other.get('file') != kept.get('file'):
        dropped = other['file']
        kept['replaced'] = {'key': old_key, 'file': dropped,
                            'why': 'two index entries named one fixture after the centre moved its key; the row keeps '
                                   'the state and file it ranks highest and names the file it replaced here, so the '
                                   'loss is readable on the row instead of counted as a success'}
    return kept, upgraded, dropped


LANE_SOURCES = ('365scores', 'sofascore')  # the same tuple merge_lineups_export.LANE_SOURCES holds; pinned together
                                           # by tests/test_index_lineups_window.py::the_two_writers_count_the_same_rows


def recount(index):
    """The index's own counts, recomputed from the rows in front of it.

    Owner 2026-12-08 (parent): a count that is stored and adjusted has to lie eventually. This run upgraded one row
    and left `lineup_standard: 286` beside 287 rows - the block reported the index it used to be. The rule is
    merge_lineups_export.recount's, kept identical on purpose: a number derived from a structure is computed from
    that structure at the end, never carried forward and edited.

    Rows, not files on disk: a file nothing points at is not coverage, and counting it would be counting the defect.
    `with_fotmob_id` is left as it was: no row carries a fotmob id, so this pass cannot compute it and guessing would
    be worse than carrying it - a named exception, not a rule.

    `indexed_from_center` is removed (owner 2026-12-08, parent). It counted what a run added, not what the file holds:
    it was carried at 5 while 17 rows said they were indexed from the centre, and it cannot be repaired because the
    note it would have to be derived from is itself overwritten. A wrong number with no source is removed, not
    corrected, and "how many rows this run added" belongs in the log line, not in a field that describes the file.
    """
    matches = index.get('matches') or {}
    # 2026-12-16 (parent 14:12 Cairo): this function computed six of the twelve numbers and carried the rest from the
    # block it found, which is the "stored and adjusted" defect its own docstring names. Measured on the served file
    # of 2026-12-16T09:28Z: `standard: 474` beside 486 standard rows, `with_file: 474` beside 486, `without_file: 52`
    # beside 49, `not_covered: 10` beside 5. The rule the parent set - a counter in a published file is generated
    # from the file's content after it is complete, never from the variables that were in memory - is why the whole
    # block is derived from the entries here, by the same rule `prune_lineups_index.counts_of` applies.
    #
    # 2026-12-16 (parent 15:24 Cairo): the first version of this fix imported that function, and it took the lane red:
    # this script is run from a tree that carries it alone (tests/test_index_lineups_window.py and
    # tests/test_lineup_shards.py both build such a tree), so `import prune_lineups_index` raised ModuleNotFoundError
    # and twenty tests failed - five dispatched runs died at the unit-test step while the feed stood still. A lane
    # script stays self-contained; the two computations are held equal by a test instead of by an import.
    by_type = {}
    for _entry in matches.values():
        _type = str((_entry or {}).get('lineup_type') or 'standard')
        by_type[_type] = by_type.get(_type, 0) + 1
    counts = {'matches': len(matches)}
    counts.update(by_type)
    counts['with_fotmob_id'] = sum(1 for e in matches.values() if (e or {}).get('fotmob_match_id'))
    counts['with_file'] = sum(1 for e in matches.values() if str((e or {}).get('file') or '').strip())
    counts['without_file'] = counts['matches'] - counts['with_file']
    counts['errors'] = sum(1 for e in matches.values() if (e or {}).get('error'))
    # a type the file does not carry is 0, stated: the printed line and the consumers read all three
    for _name in ('standard', 'predicted', 'not_covered'):
        counts.setdefault(_name, 0)
    counts['lineup_standard'] = counts.get('standard', 0)
    counts['kept_owned_by_365'] = sum(1 for e in matches.values() if (e or {}).get('source') in LANE_SOURCES)
    counts.pop('indexed_from_center', None)
    index['counts'] = counts
    return counts


def tree_files(root):
    """match_key -> the sheet the tree carries for it, read from lineups/ itself rather than from the index.

    Owner 2026-12-08 (parent): the index is not the record of what is in lineups/. A sheet written after the index
    row was built leaves a file nothing points at, and the shard then shows a prediction for a fixture whose
    announced XI is sitting in the tree. Only a file that carries both sides' starters counts as a sheet.
    """
    out = {}
    d = os.path.join(root, 'lineups')
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.json'):
            continue
        try:
            doc = json.load(open(os.path.join(d, fn), encoding='utf-8'))
        except (OSError, ValueError):
            continue
        key = (doc or {}).get('match_key')
        if not key:
            continue
        # Owner 2026-12-13 (parent 11:10): a shard marked `superseded_by` or `withdrawn` is the record of a
        # replacement, not a sheet to open. It stays on disk - that is the whole point of keeping it - and it is
        # never the file the index names, so it is not a candidate here either.
        if (doc or {}).get('superseded_by') or (doc or {}).get('withdrawn'):
            continue
        h = len(((doc.get('home') or {}).get('starters')) or [])
        a = len(((doc.get('away') or {}).get('starters')) or [])
        if not (h and a):
            continue
        row = {'file': 'lineups/' + fn, 'lineup_type': doc.get('lineup_type') or 'standard',
               'source': doc.get('lineup_source'), 'checked_at': doc.get('read_at_utc'),
               'bytes': os.path.getsize(os.path.join(d, fn))}
        # Owner 2026-12-09 01:02 Cairo (parent): one fixture can have two files on disk under two naming
        # conventions (2026_12_07_1815_ and 2026_12_07_18_15_). Sorted names made the older one win, so the index
        # pointed at the file the lane no longer writes and the current one was a file nothing referenced. The
        # document says when it was read, so the newer read wins and the name order only breaks a tie.
        prev = out.get(key)
        if prev is None or str(row.get('checked_at') or '') > str(prev.get('checked_at') or ''):
            out[key] = row
    return out


def sheet_is_dead(rel_path):
    """Whether the file the index names is the record of a replacement: superseded, or withdrawn.

    A file that is merely ABSENT is not dead here. `prune_lineups_index.py` owns that case and drops those keys
    itself; this rule exists for the row that names a sheet the repo has already replaced, and the two must not both
    decide the same fixture. Measured 2026-12-13 12:16: when this returned True for a missing file, six tests in
    `tests/test_index_lineups_window.py` lost their rows - their fixtures name a `lineups/x.json` that is never
    created, and every one of them was deleted.
    """
    if not rel_path:
        return False
    path = os.path.join(ROOT, rel_path)
    if not os.path.exists(path):
        return False
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return bool((doc or {}).get('superseded_by') or (doc or {}).get('withdrawn'))


def upgrade_from_tree(entries, on_disk, now):
    """Point the index at every file the tree carries, whatever day the match is on.

    Owner 2026-12-09 01:02 Cairo (parent): the per-day upgrade inside main() only looks at the window's days, and
    the window runs forward from today, so a sheet for a match that has since dropped out of it was never pointed
    at: the index said "no file" for a fixture whose lineup is sitting in lineups/. Returns the rows it touched.
    """
    touched = 0
    for key, disk in on_disk.items():
        e = entries.get(key)
        if e is None:
            # A file with no row at all is NOT made into one: an entry for a fixture the centre does not carry is
            # the defect counted as coverage, which is what test_a_file_no_row_points_at_is_not_counted pins.
            continue
        if disk['file'] != e.get('file') and (sheet_is_dead(e.get('file')) or rank(disk) > rank(e)):
            entries[key] = {'file': disk['file'], 'lineup_type': disk['lineup_type'], 'source': disk.get('source'),
                            'checked_at': disk.get('checked_at'), 'bytes': disk.get('bytes'), 'error': None,
                            'note': 'the tree carried a lineup file for this fixture that the index did not point '
                                    'at; the row points at it from %s' % now}
            touched += 1
    return touched


def main(argv):
    write = '--write' in argv
    full = '--full' in argv
    days = 3
    if '--window' in argv:
        days = int(argv[argv.index('--window') + 1])
    today = (dt.date.fromisoformat(argv[argv.index('--today') + 1]) if '--today' in argv else cairo_today())

    feed = json.load(open(CENTER, encoding='utf-8'))
    if full:
        # Owner 2026-12-09 (parent): the scheduled fire rebuilds today and tomorrow, so a row whose slot moved to a
        # date further out was never revisited. Every day from today to the last day the centre carries, and no
        # day behind today: a finished fixture needs no index row and adding one would be coverage it does not have.
        window = sorted({(m.get('match_key') or '')[:10] for m in feed.get('matches') or []
                         if (m.get('match_key') or '')[:10] >= today.isoformat()})
    else:
        window = [(today + dt.timedelta(days=i)).isoformat() for i in range(days)]
    index = json.load(open(INDEX, encoding='utf-8'))
    entries = index['matches']
    orig = json.dumps(comparable(index), sort_keys=True)  # the content as it was read, to tell a real change from a rerun
    try:
        pred = {r['match_key']: r for r in (json.load(open(PREDICTED, encoding='utf-8')).get('fixtures') or [])
                if r.get('match_key')}
    except Exception:                      # noqa: BLE001 - no predicted source is not an error
        pred = {}

    # A fixture whose centre key moved keeps its index entry. The centre keeps the old key in legacy_keys, so the
    # entry follows the row instead of being stranded under a key nothing serves any more: a shard built from the
    # new key would otherwise lose the lineup the old entry already knew about. Measured on the 277-row rekey.
    centre_keys = {m.get('match_key') for m in feed.get('matches') or [] if m.get('match_key')}
    moved_from = {}
    for m in feed.get('matches') or []:
        for old in m.get('legacy_keys') or []:
            if old and old not in centre_keys:
                moved_from[old] = m.get('match_key')
    followed = 0
    upgraded = downgraded = dropped = refreshed = 0
    for old in list(entries):
        if old in centre_keys or old not in moved_from:
            continue
        new = moved_from[old]
        if new in entries:
            # Owner 2026-12-08 (parent): merge, never delete. The entry at the new key and the one that followed
            # the moved key are two rows for one fixture; which one survives is decided by what it knows, not by
            # which key it sits under.
            before = rank(entries[new])
            kept, up, lost = merge_kept(entries[new], entries[old], old)
            entries[new] = kept
            upgraded += up
            if rank(kept) < before:
                downgraded += 1
            if lost:
                dropped += 1
            del entries[old]
        else:
            entries[new] = entries.pop(old)
        followed += 1
    if followed:
        print('index entries followed a moved centre key: %d' % followed)

    # Owner 2026-12-09 (parent): a row whose ids the centre carries under a different slot is the same fixture at a
    # different time, not a stale key. Measured on the file published at 2026-12-09T03:44Z: 17 rows served a lineup
    # under a slot the centre does not have - 12 three hours later, 4 three hours earlier, and one on a date the
    # centre had moved - and the app joins on the key, so those sheets were in the index and never on the screen.
    # The ids are the fixture; the slot is not. Two slots for one pair is ambiguous and is left alone, counted.
    by_ids = {}
    for m in feed.get('matches') or []:
        k = m.get('match_key') or ''
        ids = tuple(p for p in k.split('|') if p.startswith('ys:'))
        if len(ids) == 2:
            by_ids.setdefault(ids, []).append(k)
    rekeyed = ambiguous = 0
    for old in list(entries):
        if old in centre_keys:
            continue
        ids = tuple(p for p in old.split('|') if p.startswith('ys:'))
        if len(ids) != 2:
            continue
        targets = [k for k in by_ids.get(ids, []) if k != old]
        if len(targets) != 1:
            if len(targets) > 1:
                ambiguous += 1
            continue
        new = targets[0]
        if new in entries:
            before = rank(entries[new])
            kept, up, lost = merge_kept(entries[new], entries[old], old)
            entries[new] = kept
            upgraded += up
            if rank(kept) < before:
                downgraded += 1
            if lost:
                dropped += 1
            del entries[old]
        else:
            entries[new] = entries.pop(old)
        rekeyed += 1
    if rekeyed:
        print('index entries followed the centre to the slot it carries: %d' % rekeyed)
    if ambiguous:
        print('index entries left alone, the centre carries those ids on more than one slot: %d' % ambiguous)

    added = {'predicted': 0, 'not_covered': 0}
    on_disk = tree_files(ROOT)
    per_day = {}
    now = dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
    for day in window:
        keys = sorted(m.get('match_key') for m in feed.get('matches') or []
                      if (m.get('match_key') or '')[:10] == day)
        with_lineup = predicted = not_covered = empty = 0
        for key in keys:
            if key not in entries:
                if has_prediction(pred.get(key)):
                    entries[key] = {'file': None, 'lineup_type': 'predicted', 'error': None, 'bytes': None,
                                    'note': 'indexed from match_center on %s: a predicted XI exists, no published XI yet' % now}
                    added['predicted'] += 1
                else:
                    entries[key] = {'file': None, 'lineup_type': 'not_covered', 'error': None, 'bytes': None,
                                    'note': 'indexed from match_center on %s: no XI published yet, nothing read' % now}
                    added['not_covered'] += 1
            e = entries[key]
            # Owner 2026-12-09 13:56 Cairo (parent): a row the published document now knows more about, or read more
            # recently, takes that knowledge (apply_published holds the rule and is tested on its own).
            e, _better, _refreshed = apply_published(e, pred.get(key))
            if _refreshed:
                entries[key] = e
                upgraded += 1 if _better else 0
                refreshed += 1
            disk = on_disk.get(key)
            if disk and disk['file'] != e.get('file') and rank(disk) > rank(e):
                # Owner 2026-12-08 (parent): the tree is not the index. A sheet written after this row was built
                # leaves a file nothing points at, and the shard then serves a prediction for a fixture whose
                # announced XI is on disk. The row is updated to the file the tree carries, and it says so.
                e = entries[key] = {'file': disk['file'], 'lineup_type': disk['lineup_type'],
                                    'source': disk.get('source'), 'checked_at': disk.get('checked_at'),
                                    'bytes': disk.get('bytes'), 'error': None,
                                    'note': 'the tree carried a lineup file for this fixture that the index did '
                                            'not point at; the row points at it from %s' % now}
                upgraded += 1
            lt = (e.get('lineup_type') or '')
            if lt == 'standard' and e.get('file'):
                with_lineup += 1
            elif lt == 'predicted':
                predicted += 1
            elif lt == 'no_starters':
                empty += 1
            else:
                not_covered += 1
        per_day[day] = {'fixtures': len(keys), 'indexed': sum(1 for k in keys if k in entries),
                        'with_lineup': with_lineup, 'predicted': predicted, 'published_empty': empty,
                        'not_covered': not_covered}
        print('%s fixtures %d | indexed %d | with a lineup %d | predicted %d | published but empty %d | not covered %d'
              % (day, len(keys), per_day[day]['indexed'], with_lineup, predicted, empty, not_covered))
    print('added entries: %d predicted, %d not_covered' % (added['predicted'], added['not_covered']))
    # Owner 2026-12-09 01:02 Cairo (parent): a file in the tree is a row in the index, whatever day it is on.
    from_tree = upgrade_from_tree(entries, on_disk, now)
    upgraded += from_tree
    if from_tree:
        print('index rows pointed at a file outside the window: %d' % from_tree)
    # Owner 2026-12-13 (parent 11:10): the index never names a file that may not be the sheet. A row pointing at a
    # superseded or withdrawn file is a row the screen cannot open, and the fixture has no live sheet to point at
    # instead, so the row goes. The superseded file stays on disk: it is the record of a replacement, and this file
    # is not the record. Measured 2026-12-13 11:09: 48 rows named a superseded shard while the live sheet for the
    # same fixture sat in the tree unread, because `standard with a file` does not rank above `standard with a file`
    # and the upgrade above only fires on a higher rank - which is why the check is a dead file, not a rank.
    dead_rows = [k for k, e in entries.items()
                 if k not in on_disk and isinstance(e, dict) and sheet_is_dead(e.get('file'))]
    for k in dead_rows:
        del entries[k]
    dropped += len(dead_rows)
    if dead_rows:
        print('index rows dropped because the file they named is superseded or withdrawn: %d' % len(dead_rows))
    # Owner 2026-12-08 (parent): a counter that counts a loss as a success is the worst kind, because it reports
    # itself as working. This line says what the index knows after the merge, and every row that went down a rank
    # or lost a file to another row is in it.
    print('index rows %d | upgraded %d | downgraded %d | dropped %d | refreshed from the published document %d'
          % (len(entries), upgraded, downgraded, dropped, refreshed))
    counts = index.setdefault('counts', {})
    # computed from the rows after every merge and upgrade this run made, then printed, then written
    counts = recount(index)
    print('counts: rows %d | standard %d | predicted %d | with a file %d'
          % (counts['matches'], counts['lineup_standard'], counts['predicted'],
             sum(1 for e in entries.values() if (e or {}).get('file'))))
    if write:
        # Owner 2026-12-07 (parent): the marker is the content, not the clock. This file carried the build second on
        # every run, and the day shard copies it as index_updated_at - so a lane that rebuilds the shard every 15
        # minutes restamped it every quarter of an hour while nothing in it had changed. Nothing added, nothing
        # written, marker untouched.
        # Owner 2026-12-07 (parent): the aggregate fields are computed here, from the entries themselves, so they
        # exist even when the base this lane builds on does not carry them. They were written only by the publisher's
        # merge, so a rebuild on a base without them dropped them and the served file stopped saying when its lineups
        # were read - which is how 407 entries lost their checked_at story.
        stamps = sorted(e.get('checked_at') for e in entries.values()
                        if isinstance(e, dict) and e.get('checked_at'))
        index['entries_with_checked_at'] = len(stamps)
        index['entries_without_checked_at'] = len(entries) - len(stamps)
        index['oldest_checked_at'] = stamps[0] if stamps else None
        index['newest_checked_at'] = stamps[-1] if stamps else None
        if json.dumps(comparable(index), sort_keys=True) == orig:
            print('nothing added: lineups_index.json is unchanged, marker kept')
            return 0
        sha = code_sha(ROOT)
        if sha:
            index['built_from_sha'] = sha
        else:
            index.pop('built_from_sha', None)
        index['updated_at'] = now
        with open(INDEX, 'w', encoding='utf-8') as fh:
            json.dump(index, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
        print('written %s (%d entries)' % (INDEX, len(entries)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
