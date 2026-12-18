#!/usr/bin/env python3
"""A consumed commentator fill is marked in place, not moved - a move dirties the tree the centre pushes.

Owner 2026-12-18 (parent 18:28 EET). `merge_incoming_commentator_fills.py` moved each consumed fill into
`pipeline/commentator_fills/merged/`. In git that is a deletion plus an untracked addition, so the centre lane's tree
was dirty at push time and push.sh refused every attempt:

    refusing to push: the working tree has uncommitted changes, so no sha describes what would be pushed
    refusing to push: uncommitted: pipeline/commentator_fills/cmt-fill-1-20261218T0912Z-ff666d40.json ...

Four attempts, the lane ran out of its 25 minutes, and the centre stayed at 15:54:33Z while five fixtures were in
play. The fill is now marked `consumed_at` + `merged_into` in the same file, and the lane stages the inbox.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import merge_incoming_commentator_fills as M  # noqa: E402

FILL = {'schema': 'commentator-fill/1', 'generated_at': '2026-12-18T09:12:00Z',
        'rows': [{'match_key': '2026-12-18|17:30|ys:1|ys:2', 'commentator_ar': 'أحمد',
                  'read_at': '2026-12-18T09:12:00Z'}]}


class AConsumedFillIsMarkedNotMoved(unittest.TestCase):
    def _run(self, inbox, into, argv=()):
        with open(os.path.join(inbox, 'cmt-fill-1-a.json'), 'w', encoding='utf-8') as fh:
            json.dump(FILL, fh, ensure_ascii=False)
        return M.main(['--inbox', inbox, '--into', into] + list(argv))

    def test_the_fill_stays_in_the_inbox_and_carries_the_mark(self):
        tmp = tempfile.mkdtemp()
        inbox = os.path.join(tmp, 'fills')
        os.makedirs(inbox)
        into = os.path.join(tmp, 'commentator_fill.json')
        self.assertEqual(self._run(inbox, into), 0)
        path = os.path.join(inbox, 'cmt-fill-1-a.json')
        self.assertTrue(os.path.exists(path), 'the fill left the inbox - that is a deletion in git')
        self.assertFalse(os.path.exists(os.path.join(inbox, 'merged')), 'a merged/ directory appeared again')
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        self.assertTrue(doc.get('consumed_at'))
        self.assertEqual(doc.get('merged_into'), into)
        self.assertEqual(doc['rows'][0]['commentator_ar'], 'أحمد', 'the fill content was lost')

    def test_a_consumed_fill_is_not_merged_twice(self):
        tmp = tempfile.mkdtemp()
        inbox = os.path.join(tmp, 'fills')
        os.makedirs(inbox)
        into = os.path.join(tmp, 'commentator_fill.json')
        self._run(inbox, into)
        before = open(into, encoding='utf-8').read()
        M.main(['--inbox', inbox, '--into', into])
        self.assertEqual(open(into, encoding='utf-8').read(), before)


if __name__ == '__main__':
    unittest.main()
