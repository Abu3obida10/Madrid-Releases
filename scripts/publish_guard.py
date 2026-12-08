"""A published file is never written back older than the copy already on disk.

Owner 2026-12-09 (parent): commit a0eeae4f5 ("live: commentator_ar refresh", 22:22:37Z) wrote
match_center.json with `updated_at 2026-12-08T21:40:15Z`, older than the 22:19:12Z already published. The
commentator job loads both files at the top of its run, spends up to an hour reading pages, and dumps the
whole document at the end - so every centre build that landed during the run was thrown away. Twelve
fixtures went back from finished to live on the wire and their goals_state went to None: the screen showed
played matches as still running.

Two rules, both here:
  * `assert_not_stale` refuses a document whose `updated_at` is older than the file's own, so a lane can
    never publish a snapshot it took before someone else's newer build;
  * `merge_rows` re-reads the file at write time and writes ONLY the fields the lane owns, keyed by
    match_key, keeping everything else - including `updated_at` - exactly as the fresh copy has it.

The second rule is the real fix: a lane that owns one field has no business republishing the other fields.
"""
import json
import os


class StaleWrite(RuntimeError):
    """The document about to be written is older than the one already published."""


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _updated_at(doc):
    return (doc or {}).get('updated_at')


def assert_not_stale(path, new_doc):
    """Refuse to write `new_doc` when the file on disk already carries a newer `updated_at`.

    A missing file, a missing `updated_at` on either side, or an equal stamp is not stale: the guard only
    stops a visible step backwards, because that is the case that silently reverts other lanes' work.
    """
    if not os.path.exists(path):
        return
    try:
        old = read_json(path)
    except (OSError, ValueError):
        return
    old_at, new_at = _updated_at(old), _updated_at(new_doc)
    if old_at and new_at and str(new_at) < str(old_at):
        raise StaleWrite('%s: refusing to write updated_at %s over %s' % (path, new_at, old_at))


def write_json(path, doc):
    assert_not_stale(path, doc)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def merge_rows(path, rows, fields, key='match_key', top=None, list_key=None):
    """Write only `fields` from `rows` onto the file as it is on disk right now.

    `rows` is the caller's snapshot; the file may be newer. Rows the file does not have are dropped (this
    lane adds no fixtures), fields the caller left None are not written, and every other field - including
    `updated_at` - is whatever the fresh file carries. Returns how many rows changed.
    """
    if not os.path.exists(path):
        return 0
    fresh = read_json(path)
    if list_key is None:
        list_key = 'matches' if 'matches' in fresh else 'rows'
    index = {r.get(key): r for r in (fresh.get(list_key) or []) if r.get(key)}
    changed = 0
    for src in rows or []:
        dst = index.get(src.get(key))
        if dst is None:
            continue
        touched = False
        for f in fields:
            if f in src and src[f] is not None and dst.get(f) != src[f]:
                dst[f] = src[f]
                touched = True
        changed += 1 if touched else 0
    for k, v in (top or {}).items():
        fresh[k] = v
    write_json(path, fresh)
    return changed


def main():
    """Run the guard on itself: the guards lane calls this file with no arguments.

    A guard that is never executed is the defect `guard_callers` exists for, so this one proves its own two
    rules in a temporary directory: an older document is refused, and a field-merge keeps the newer file's
    other fields. It touches nothing in the repo.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_center.json')
        write_json(path, {'updated_at': '2026-12-08T22:19:12Z',
                          'matches': [{'match_key': 'K', 'state': 'finished', 'commentator_ar': None}]})
        try:
            write_json(path, {'updated_at': '2026-12-08T21:40:15Z', 'matches': []})
            print('FAIL publish_guard: an older updated_at was written')
            return 1
        except StaleWrite:
            pass
        merge_rows(path, [{'match_key': 'K', 'state': 'live', 'commentator_ar': 'x'}],
                   ('commentator_ar',), top={'commentators_checked_at': '2026-12-08T22:22:37Z'})
        doc = read_json(path)
        row = doc['matches'][0]
        if row['commentator_ar'] != 'x' or row['state'] != 'finished' or doc['updated_at'] != '2026-12-08T22:19:12Z':
            print('FAIL publish_guard: the merge did not keep the newer file own fields: %r' % (row,))
            return 1
    print('publish_guard: stale writes refused, field merges keep the newer file')
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main())
