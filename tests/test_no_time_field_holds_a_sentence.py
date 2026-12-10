#!/usr/bin/env python3
"""A field named for a moment holds a moment, and the list of the ones that do not is a list of names.

2026-12-10: two rows carried a sentence in `read_at_utc` («منصتان على نفس الماتش بنفس المعلق؛ لا قناة أرضية
معلنة»), and the condition above them read it as the time the page was read, because a non-empty string is
truthy. A sweep of every `*_at`/`*_utc` value in the card's input files found 258: 247 English sentences in
`match_details` (`value_changed_at` and the fields beside it), 6 read times written `2026-12-05 10:30 Cairo`, 4
Arabic sentences, 1 `unknown`.

The ratchet is a list of names, not a number. A number can stay the same while one value is fixed and another
walks in; the file, the field and the row cannot. A value that is not on the list fails this test and is named.
A name on the list that no longer holds a bad value fails too, so the patch that fixes a row has to take it off
the list - the list only ever gets shorter by the patch that made it shorter.

What is out of scope, and why:
  * `match_center.json` and `data/scope_dropped.json` are build outputs: the lane rewrites them every cycle from
    sources that are not in this repo, so a scan over them cannot be a ratchet - the rows move under it. Their
    writer is held by tests/test_a_read_time_is_a_time.py instead.
  * `health/` is the lane's own bookkeeping, and its `updated_at` stamps carry the sha of the file they describe
    after the moment by design (`2026-12-10T01:10:14Z#3d3800e9`) - a stamp, not a read time.
  * an empty string is not scanned. A field that holds nothing cannot be mistaken for a moment; it is a milder
    defect and it is not this ratchet's class.
  * a time written `+0200` is a time. ISO 8601 accepts it, and Python 3.10's `fromisoformat` does not - a check
    that refused it would have reported 27 good values as defects.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from placeholder_values import is_a_time  # noqa: E402

BASELINE = os.path.join(HERE, 'data', 'time_field_baseline.json')
SCAN = ('data', 'pipeline', 'match_details', 'match_channels.json', 'match_satellite.json')
BUILD_OUTPUTS = {'match_center.json', 'data/scope_dropped.json'}


def files(root=ROOT):
    out = []
    for rel in SCAN:
        p = os.path.join(root, rel)
        if os.path.isfile(p):
            out.append(rel)
            continue
        for dp, _dns, fns in os.walk(p):
            for fn in sorted(fns):
                if not fn.endswith('.json'):
                    continue
                r = os.path.relpath(os.path.join(dp, fn), root).replace(os.sep, '/')
                if r not in BUILD_OUTPUTS:
                    out.append(r)
    return sorted(out)


def scan(root=ROOT):
    """[(file, field, row, value)] for every non-empty string in a `*_at`/`*_utc` field that is not a time.

    `row` is the match key of the nearest dict that carries one, so a row that moves inside its file keeps its
    name; only a value with no key above it falls back to its path, and that path never carries a list index.
    """
    bad = []
    for rel in files(root):
        try:
            with open(os.path.join(root, rel), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        stack = [([], doc, '')]
        while stack:
            path, node, row = stack.pop()
            if isinstance(node, dict):
                row = str(node.get('match_key') or node.get('key') or row)
                for k, v in node.items():
                    if isinstance(v, str) and (k.endswith('_at') or k.endswith('_utc')):
                        if v.strip() and not is_a_time(v):
                            bad.append((rel, k, row or '.'.join(path), v))
                    elif isinstance(v, (dict, list)):
                        stack.append((path + [k], v, row))
            elif isinstance(node, list):
                for v in node:
                    if isinstance(v, (dict, list)):
                        stack.append((path + ['[*]'], v, row))
    return sorted(bad)


def write_baseline():
    rows = [{'file': f, 'field': k, 'row': r, 'value': v} for f, k, r, v in scan()]
    with open(BASELINE, 'w', encoding='utf-8') as fh:
        json.dump({'count': len(rows), 'rows': rows}, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    return rows


def report(listed, found):
    """What to say about the list and the files: the new defects by name, and the names that became clean.

    The second half matters as much as the first. A ratchet that only says "failed" when a value it listed is
    fixed teaches the next person to raise the number instead of taking the name off, and a list that grows by
    accident stops being a record of what is left.
    """
    new = sorted(found - listed)
    stale = sorted(listed - found)
    msg = []
    if new:
        msg.append('%d value(s) that are not a time and are not on the list (file :: field :: row):\n%s'
                   % (len(new), '\n'.join('  %s :: %s :: %s' % n for n in new[:40])))
    if stale:
        msg.append('%d name(s) on the list are clean now - take each one off tests/data/time_field_baseline.json '
                   'in the patch that fixed it (file :: field :: row):\n%s'
                   % (len(stale), '\n'.join('  %s :: %s :: %s  <- clean now' % s for s in stale[:40])))
    return '\n'.join(msg)


class TheRatchet(unittest.TestCase):
    def test_every_value_that_is_not_a_time_is_on_the_list_by_name(self):
        with open(BASELINE, encoding='utf-8') as fh:
            listed = {(e['file'], e['field'], e['row']) for e in json.load(fh)['rows']}
        found = {(f, k, r) for f, k, r, _v in scan()}
        self.assertFalse(report(listed, found), report(listed, found))

    def test_the_message_names_a_value_that_became_clean_instead_of_only_failing(self):
        name = ('match_details/2026_12_04_13_00_ys_685307_ys_482939.json', 'value_changed_at',
                '2026-12-04|13:00|ys:685307|ys:482939')
        msg = report({name}, set())
        self.assertIn('clean now', msg)
        self.assertIn(' :: '.join(name), msg)

    def test_the_message_names_a_new_value_that_is_not_a_time(self):
        name = ('data/channel_fill.json', 'checked_at', '2026-12-07|17:30|ys:7881|ys:7943')
        msg = report(set(), {name})
        self.assertIn('not on the list', msg)
        self.assertIn(' :: '.join(name), msg)

    def test_the_list_names_a_file_a_field_and_a_row(self):
        with open(BASELINE, encoding='utf-8') as fh:
            rows = json.load(fh)['rows']
        for e in rows:
            self.assertTrue(e['file'] and e['field'] and e['row'], e)
            self.assertNotIn('[', e['row'], e)

    def test_a_time_written_without_a_colon_in_its_offset_is_a_time(self):
        for v in ('2026-12-07T10:43:34+0200', '2026-12-07T10:43:34+02:00', '2026-12-07T08:43:34Z',
                  '2026-12-07T08:43:34.120Z'):
            self.assertTrue(is_a_time(v), v)
        for v in ('منصتان على نفس الماتش بنفس المعلق؛ لا قناة أرضية معلنة', 'unknown', '',
                  '2026-12-05 10:30 Cairo', 'the sources read this cycle do not state a lineup'):
            self.assertFalse(is_a_time(v), v)


if __name__ == '__main__':
    if '--write-baseline' in sys.argv:
        rows = write_baseline()
        print('wrote %d names to %s' % (len(rows), BASELINE))
    else:
        unittest.main()
