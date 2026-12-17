#!/usr/bin/env python3
"""One fixture, two documents: keep every field, then keep one document.

Owner 2026-12-13 (parent, in his words): "حقل موجود في المخدوم = متلمسهوش... حقل فاضي في المخدوم وموجود في
الأورفان = املا من الأورفان... حقل فاضي في الاتنين = يفضل فاضي ومتخترعش. وبعد الملي، امسح الأورفان."

The state this resolves: a detail file stays behind on the old kickoff key when the centre corrects the time, and
the build writes the fixture's document under the new key. Both exist. The served document is the newer read and
the orphan is the older one, so the served value always wins - but the orphan can hold a field the newer build
never read, and deleting the file without looking is how that read disappears.

The rule, applied to every leaf of both documents:

  * served has a value  -> it stays, whatever the orphan says;
  * served is empty and the orphan has a value -> the orphan's value is written and named in `from_orphan` with
    the file and the time that file was written;
  * empty in both -> it stays empty. Nothing is invented to fill a gap.

An `absent` entry that says a block is missing is dropped when that block now carries a value: a document that
publishes a venue and says it has none is a contradiction, and the block's own fields say why each value is there.

Then the orphan is deleted, so one fixture is one document again.

Usage: resolve_duplicate_details.py [--root DIR] [--write] [--limit N]
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import match_identity as M  # noqa: E402
from build_match_details_feed import slug  # noqa: E402  the one naming rule for this directory

DETAILS = 'match_details'
# Where a resolved duplicate goes. Not deleted: the served document keeps the fields this file carried, but a
# deletion is the one thing no later cycle can undo, and the repo already quarantines lineup orphans the same way
# (scripts/quarantine_orphan_lineups.py -> lineups_orphan/). Nothing reads this directory and nothing counts it as
# an orphan; match_details_orphan/README.md carries the way back.
# 2026-12-15 (parent 20:01 Cairo): the quarantine lives OUTSIDE the tracked tree. Measured on runs n566 and n567:
# the archive was written into `match_details_orphan/` and the lane's own guard refused the push -
# "match_details_orphan/2027_01_08_17_00_ys_102049_ys_101745.20261215T015636Z.json was written by this run and is not
# in the commit (untracked)" - so the index stood still for seven hours. An orphan is REJECTED data: it is not a
# product, and committing it puts rejected data in the repository for ever. The guard is right; the writer was wrong.
# The path is gitignored, and every file that goes in is printed with its reason, so the record is the log line.
ARCHIVE = os.path.join('pipeline', 'orphan_details')
# Owner 2026-12-17 (parent): the archive is inside a gitignored directory, so after the cycle the only durable
# trace of a resolved duplicate was a served document that quietly gained three fields. "What was removed today?"
# had no answer an hour later. This log is the answer: one line per archived file, committed with the cycle.
LOG = os.path.join('data', 'resolved_duplicates.log')

# What a document is, and when it was read: owned by the centre and by the build that wrote the served file, never by
# the older document beside it. The kickoff is the one that matters - the centre withdrew it on purpose (a La Liga
# fixture whose time no organiser has announced is keyed `date|NA|...`), and carrying the old 14:00 back into that
# document would publish a time the centre has just refused, under a key that says there is none. Measured on the
# first run of this rule: 62 documents would have taken `kickoff_utc` and `data_as_of` from a file the centre had
# already moved away from.
IDENTITY = frozenset(('schema', 'match_key', 'canon', 'date', 'kickoff_utc', 'kickoff_gmt', 'kickoff_utc_was',
                      'kickoff_utc_kept', 'kickoff_source_time', 'kickoff_state', 'kickoff_policy', 'status',
                      'competition_ar', 'competition_full_ar', 'home_ar', 'away_ar', 'written_at',
                      'value_changed_at', 'data_as_of', 'data_as_of_absent', 'score_at_validation',
                      'from_orphan', 'rekeyed_from', 'rekey_rule'))


def empty(value):
    """A value that says nothing: absent, null, an empty string, an empty list or an empty object."""
    return value is None or value == '' or value == [] or value == {}


def leaves(node, prefix=''):
    """Every leaf path in a document, with its value. Lists of scalars stay one leaf; lists of objects walk in."""
    out = {}
    if isinstance(node, dict):
        for k, v in node.items():
            out.update(leaves(v, prefix + '.' + str(k) if prefix else str(k)))
    elif isinstance(node, list) and node and all(isinstance(x, (dict, list)) for x in node):
        for i, v in enumerate(node):
            out.update(leaves(v, '%s[%d]' % (prefix, i)))
    else:
        out[prefix] = node
    return out


def carry(served, orphan):
    """(path, value) for every field the served document is missing and the orphan states. Never a served value.

    A field that names the document or stamps it (`IDENTITY`) is not carried: the key and the kickoff belong to the
    centre, and the read time belongs to the file that was written, not to the file that was found beside it.
    """
    have, want = leaves(served), leaves(orphan)
    return [(p, v) for p, v in sorted(want.items())
            if not empty(v) and p.split('.', 1)[0].split('[', 1)[0] not in IDENTITY
            and (p not in have or empty(have[p]))]


def _set(doc, path, value):
    """Write one leaf path back into a document, following the dicts and lists the path names."""
    import re
    parts = re.findall(r'[^.\[\]]+|\[\d+\]', path)
    node = doc
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        if part.startswith('['):
            idx = int(part[1:-1])
            if not isinstance(node, list) or idx >= len(node):
                return False
            if last:
                node[idx] = value
                return True
            node = node[idx]
        else:
            if not isinstance(node, dict):
                return False
            if last:
                node[part] = value
                return True
            if part not in node or node[part] is None:
                node[part] = {}
            node = node[part]
    return False


def _same(path_a, path_b):
    """Whether two files hold the same bytes. A re-run that archives the same file twice must not grow the tree."""
    try:
        with open(path_a, 'rb') as fa, open(path_b, 'rb') as fb:
            return fa.read() == fb.read()
    except OSError:
        return False


def archive(root, name, doc):
    """Move one orphan into match_details_orphan/, never overwriting what is already there.

    The same file archived twice (two lane runs over the same tree) is one file: identical bytes leave the copy that
    is already archived and drop the source. Different bytes under a name that is taken are kept side by side under
    the time the incoming file was written, so a newer document never replaces an older record.
    """
    src = os.path.join(root, DETAILS, name)
    dest_dir = os.path.join(root, ARCHIVE)
    os.makedirs(dest_dir, exist_ok=True)
    target = os.path.join(dest_dir, name)
    if os.path.exists(target):
        if _same(src, target):
            os.remove(src)
            return os.path.join(ARCHIVE, name), 'already'
        stamp = str(doc.get('written_at') or 'unknown').replace(':', '').replace('-', '')
        base = '%s.%s' % (name[:-5], stamp)
        target = os.path.join(dest_dir, base + '.json')
        n = 2
        while os.path.exists(target) and not _same(src, target):
            target = os.path.join(dest_dir, '%s.%d.json' % (base, n))
            n += 1
        if os.path.exists(target):
            os.remove(src)
            return os.path.relpath(target, root), 'already'
    os.replace(src, target)
    return os.path.relpath(target, root), 'archived'


def merge(served, orphan, orphan_name):
    """The served document with the orphan's missing fields filled, each one named where it came from."""
    doc = json.loads(json.dumps(served))
    pairs = carry(doc, orphan)
    records = []
    blocks = set()
    for path, value in pairs:
        if _set(doc, path, value):
            records.append({'field': path, 'file': orphan_name, 'written_at': orphan.get('written_at')})
            blocks.add(path.split('.', 1)[0].split('[', 1)[0])
    absent = doc.get('absent')
    dropped = []
    if isinstance(absent, dict):
        for block in sorted(blocks):
            if block in absent:
                dropped.append(block)
                absent.pop(block)
        if not absent:
            doc.pop('absent', None)
    if records:
        was = doc.get('from_orphan')
        doc['from_orphan'] = (list(was) if isinstance(was, list) else []) + records
    return doc, records, dropped


def pairs(root):
    """Every orphan file whose fixture the centre serves under another key, with what it can carry."""
    with open(os.path.join(root, 'match_center.json'), encoding='utf-8') as fh:
        rows = json.load(fh).get('matches') or []
    centre_keys = {r.get('match_key') for r in rows if r.get('match_key')}
    by_key = {}
    for r in rows:
        k = M.fixture_key_no_time_of(r)
        if k:
            by_key.setdefault(k, []).append(r)
    details = os.path.join(root, DETAILS)
    out = []
    for name in sorted(os.listdir(details)):
        if not name.endswith('.json') or name == 'index.json':
            continue
        with open(os.path.join(details, name), encoding='utf-8') as fh:
            orphan = json.load(fh)
        if str(orphan.get('match_key') or '') in centre_keys:
            continue
        cands = by_key.get(M.fixture_key_no_time_of(orphan)) or []
        if len(cands) != 1:
            continue
        served_name = slug(cands[0]['match_key']) + '.json'
        served_path = os.path.join(details, served_name)
        if not os.path.exists(served_path):
            continue
        with open(served_path, encoding='utf-8') as fh:
            served = json.load(fh)
        lo, ls = leaves(orphan), leaves(served)
        out.append({'file': name, 'served': served_name, 'key': orphan.get('match_key'),
                    'to': cands[0].get('match_key'),
                    'carry': [(x, v) for x, v in sorted(lo.items())
                              if not empty(v) and (x not in ls or empty(ls[x]))],
                    'differs': [x for x, v in lo.items()
                                if not empty(v) and x in ls and not empty(ls[x]) and ls[x] != v]})
    return out


def record(root, p, records):
    """One committed line per archived file: key | resolved_from | fields_moved | ts.

    Appended, never rewritten: the file is the record of every duplicate this step resolved, in order, and a cycle
    that resolves nothing writes nothing.
    """
    path = os.path.join(root, LOG)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fields = ', '.join(r['field'] for r in records) or 'none'
    # `to` is the key the served document carries: the fixture that survives. The archived file's own old key is
    # in its name, which is what resolved_from holds, so a reader gets both keys without a second field.
    line = '%s | resolved_from=%s | fields_moved=%d: %s | ts=%s\n' % (
        p['to'], p['file'], len(records), fields, datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    with open(path, 'a', encoding='utf-8') as fh:
        fh.write(line)
    return line


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.environ.get('MR_ROOT') or os.path.dirname(HERE))
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args(argv)
    found = pairs(a.root)
    details = os.path.join(a.root, DETAILS)
    carried = left_empty = 0
    for p in found:
        with open(os.path.join(details, p['file']), encoding='utf-8') as fh:
            orphan = json.load(fh)
        with open(os.path.join(details, p['served']), encoding='utf-8') as fh:
            served = json.load(fh)
        doc, records, dropped = merge(served, orphan, p['file'])
        p['records'], p['dropped'] = records, dropped
        carried += len(records)
        lo, ls = leaves(orphan), leaves(served)
        left_empty += len([x for x, v in lo.items() if empty(v) and (x not in ls or empty(ls[x]))])
    print('resolve_duplicate_details: %d fixture(s) filed twice | %d field(s) the served document is missing | '
          '%d field(s) empty in both, left empty' % (len(found), carried, left_empty))
    for p in found[:a.limit or None]:
        print('  %s -> %s: %d field(s) carried, %d served value(s) kept as they are%s'
              % (p['file'], p['served'], len(p['records']), len(p['differs']),
                 (', absent dropped for %s' % ', '.join(p['dropped'])) if p['dropped'] else ''))
    if not a.write:
        print('  dry run: nothing written or deleted (pass --write)')
        return 0
    archived = {}
    for p in found[:a.limit or None]:
        with open(os.path.join(details, p['file']), encoding='utf-8') as fh:
            orphan = json.load(fh)
        with open(os.path.join(details, p['served']), encoding='utf-8') as fh:
            served = json.load(fh)
        doc, _records, _dropped = merge(served, orphan, p['file'])
        with open(os.path.join(details, p['served']), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
        where, how = archive(a.root, p['file'], orphan)
        archived[how] = archived.get(how, 0) + 1
        print('  archived %s -> %s' % (p['file'], where))
        if how == 'archived':
            print('  recorded %s' % record(a.root, p, _records).strip())
    print('  wrote %d served document(s); archived %d orphan(s) into %s/ (%d new, %d already there)'
          % (len(found), len(found), ARCHIVE, archived.get('archived', 0), archived.get('already', 0)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
