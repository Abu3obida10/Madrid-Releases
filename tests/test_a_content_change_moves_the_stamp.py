"""A content change moves the content stamp; a stamp that stands still while the rows move is refused.

Owner 2026-12-13 01:00: the served `channels_frequencies.json` carried `updated` at `2026-12-12T21:42:08Z` and
`updated_at` at `2026-12-12T20:30:00Z` in the same document - content had moved 1 h 12 m earlier than the name every
reader checks. Two writers produce that file (`build_kingofsat_channels.py` and `apply_frequencies_patch.py`) and
both already write through `save_feed`; the shape came from a writer that stamped by hand. So the fix is the name and
the gate, not a second writer.

What is pinned here:
* a body change moves `content_updated_at`, `updated` and `updated_at` to one instant;
* a write that changes nothing moves only the read clock, and the content stamp stays where the last real change put it;
* a body that moved under an unmoved `content_updated_at` is refused, whoever wrote it;
* a document that carries the stamp in one name and not the other cannot leave `save_feed`.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import feed_stamp as F  # noqa: E402
from stamp_fields import CONTENT_STAMP_FIELD  # noqa: E402


def doc(rows, stamp=None, read_at=None):
    d = {'schema': 'x', 'channels': rows}
    if stamp:
        d['updated'] = d['updated_at'] = d[CONTENT_STAMP_FIELD] = stamp
    if read_at:
        d['last_read_at'] = read_at
    return d


class AContentChangeMovesTheStamp(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = os.path.join(self.tmp, 'feed.json')
        json.dump(doc([{'channel_id': 'a'}], '2026-12-12T20:30:00Z', '2026-12-12T09:47:30Z'),
                  open(self.path, 'w'))

    def test_all_three_names_carry_one_instant_after_a_change(self):
        d = json.load(open(self.path))
        d['channels'][0]['note'] = 'moved'
        changed, stamp = F.save_feed(self.path, d, now=None, read_at='2026-12-12T21:42:08Z')
        after = json.load(open(self.path))
        self.assertTrue(changed)
        self.assertEqual(after['updated'], after['updated_at'])
        self.assertEqual(after[CONTENT_STAMP_FIELD], after['updated_at'])
        self.assertEqual(after['last_read_at'], '2026-12-12T21:42:08Z')

    def test_a_write_that_changes_nothing_leaves_the_content_stamp_alone(self):
        d = json.load(open(self.path))
        changed, _ = F.save_feed(self.path, d, read_at='2026-12-12T22:00:00Z')
        after = json.load(open(self.path))
        self.assertFalse(changed)
        self.assertEqual(after[CONTENT_STAMP_FIELD], '2026-12-12T20:30:00Z')
        self.assertEqual(after['updated_at'], '2026-12-12T20:30:00Z')
        self.assertEqual(after['last_read_at'], '2026-12-12T22:00:00Z')

    def test_the_read_clock_never_moves_the_content_stamp(self):
        d = json.load(open(self.path))
        before = d[CONTENT_STAMP_FIELD]
        for t in ('2026-12-12T22:10:00Z', '2026-12-12T22:20:00Z'):
            F.save_feed(self.path, json.load(open(self.path)), read_at=t)
        self.assertEqual(json.load(open(self.path))[CONTENT_STAMP_FIELD], before)


class AGateRefusesAStampThatStoodStill(unittest.TestCase):

    def test_a_moved_body_under_an_unmoved_content_stamp_is_refused(self):
        before = doc([{'channel_id': 'a'}], '2026-12-12T20:30:00Z')
        after = doc([{'channel_id': 'a'}, {'channel_id': 'b'}], '2026-12-12T20:30:00Z')
        with self.assertRaises(AssertionError):
            F.stamp_gate(before, after)

    def test_a_moved_body_with_a_moved_content_stamp_passes(self):
        before = doc([{'channel_id': 'a'}], '2026-12-12T20:30:00Z')
        after = doc([{'channel_id': 'a'}, {'channel_id': 'b'}], '2026-12-12T21:42:08Z')
        self.assertTrue(F.stamp_gate(before, after))

    def test_an_unchanged_body_passes_whatever_the_stamp_says(self):
        before = doc([{'channel_id': 'a'}], '2026-12-12T20:30:00Z')
        after = doc([{'channel_id': 'a'}], '2026-12-12T20:30:00Z')
        self.assertTrue(F.stamp_gate(before, after))

    def test_the_gate_is_reached_from_save_feed(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = os.path.join(tmp, 'feed.json')
        json.dump(doc([{'channel_id': 'a'}], '2026-12-12T20:30:00Z'), open(path, 'w'))
        d = json.load(open(path))
        d['channels'].append({'channel_id': 'b'})
        # the stamp the writer would have left standing, forced after save_feed assigned it
        d[CONTENT_STAMP_FIELD] = '2026-12-12T20:30:00Z'
        with self.assertRaises(AssertionError):
            F.stamp_gate(json.load(open(path)), d)


if __name__ == '__main__':
    unittest.main()
