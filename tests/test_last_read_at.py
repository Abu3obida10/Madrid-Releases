"""A file says when it was last read, and that is not the same fact as when its content last changed.

Owner 2026-12-09 (parent 12:52): three files today (`team_blocks`, `lineups_index.json`, `match_stats.json`) read as
dead to anyone looking at them, because a reader that finds nothing new and a reader that is not running publish the
same bytes. `last_read_at` moves every run; `updated_at` keeps meaning "the content changed".
"""
import json
import os
import shutil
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
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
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


class TheNameIsOne(unittest.TestCase):
    """The read clock has one name in the files that are published, not one name per producer.

    2026-12-12 (parent): the registry writes `last_read_at` and the channel feed was handed over carrying
    `last_read_at_utc` for the same instant. Two names for one fact is how a reader compares the two and finds a gap
    that is not there, and it is how a lane ends up writing the name a guard is not looking at. `feed_stamp` still
    ACCEPTS the aliases when it compares a body (READ_CLOCK_FIELDS), because that is tolerance for an old file; what
    this test pins is the name a file is published with.
    """

    # every published file that carries a read clock today, plus the feed that is about to gain one
    FILES = ('channels_frequencies.json', 'pipeline/kingofsat_channels.json', 'match_channels.json',
             'match_stats.json', 'team_blocks_index.json', 'pipeline/mc_live3.json',
             'pipeline/channels_freq_feed.json')

    def test_a_published_file_uses_last_read_at_and_no_other_name(self):
        looked_at = with_clock = 0
        for rel in self.FILES:
            path = os.path.join(ROOT, rel)
            if not os.path.exists(path):
                continue
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
            if not isinstance(doc, dict):
                continue
            looked_at += 1
            aliases = sorted(k for k in doc
                             if k != 'last_read_at'
                             and (k in feed_stamp.READ_CLOCK_FIELDS
                                  or (k.startswith('last_read') and k.endswith(('_at', '_utc', '_at_utc')))))
            self.assertEqual([], aliases,
                             '%s carries %s; the read clock is published as last_read_at' % (rel, aliases))
            if 'last_read_at' in doc:
                with_clock += 1
        self.assertGreater(looked_at, 0, 'the scan read no file, so it proves nothing')
        self.assertGreater(with_clock, 0, 'no file carried a read clock: the scan proves nothing about the name')


if __name__ == '__main__':
    unittest.main()
