"""A file says when it was last read, and that is not the same fact as when its content last changed.

Owner 2026-12-09 (parent 12:52): three files today (`team_blocks`, `lineups_index.json`, `match_stats.json`) read as
dead to anyone looking at them, because a reader that finds nothing new and a reader that is not running publish the
same bytes. `last_read_at` moves every run; `updated_at` keeps meaning "the content changed".
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import feed_stamp  # noqa: E402


def narrow(d):
    return {k: v for k, v in d.items() if k != 'last_read_at'}


class LastReadAt(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'feed.json')

    def test_a_new_read_time_does_not_move_the_content_stamp(self):
        doc = {'schema': 'x/1', 'matches': [{'a': 1}]}
        doc['last_read_at'] = '2026-12-09T10:00:00Z'
        changed, marker = feed_stamp.save_feed(self.path, doc, content=narrow)
        self.assertTrue(changed)
        first = json.load(open(self.path))
        self.assertEqual(first['updated_at'], marker)

        doc2 = {'schema': 'x/1', 'matches': [{'a': 1}]}
        doc2['last_read_at'] = '2026-12-09T10:30:00Z'
        changed2, marker2 = feed_stamp.save_feed(self.path, doc2, content=narrow)
        self.assertFalse(changed2, 'the rows did not change, so the content stamp must not move')
        second = json.load(open(self.path))
        self.assertEqual(second['updated_at'], first['updated_at'])
        self.assertEqual(second['last_read_at'], '2026-12-09T10:30:00Z')

    def test_the_read_time_is_still_a_reason_to_commit_the_file(self):
        doc = {'schema': 'x/1', 'matches': [{'a': 1}], 'last_read_at': '2026-12-09T10:00:00Z'}
        doc2 = {'schema': 'x/1', 'matches': [{'a': 1}], 'last_read_at': '2026-12-09T10:30:00Z'}
        # stamp_only_files compares feed_stamp.body(): a file whose only change is the read time is NOT stamp-only,
        # so it is committed and the published file can show that the lane is running.
        self.assertNotEqual(feed_stamp.body(doc), feed_stamp.body(doc2))

    def test_a_content_change_still_moves_the_stamp(self):
        doc = {'schema': 'x/1', 'matches': [{'a': 1}], 'last_read_at': '2026-12-09T10:00:00Z'}
        feed_stamp.save_feed(self.path, doc, content=narrow)
        doc2 = {'schema': 'x/1', 'matches': [{'a': 2}], 'last_read_at': '2026-12-09T10:30:00Z'}
        changed, _ = feed_stamp.save_feed(self.path, doc2, content=narrow)
        self.assertTrue(changed)


if __name__ == '__main__':
    unittest.main()
