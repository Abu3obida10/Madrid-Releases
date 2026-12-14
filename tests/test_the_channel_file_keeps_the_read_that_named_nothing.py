"""A fixture we read and found no channel on is not a fixture nobody read.

Pipeline parent 2026-12-11: 33 followed fixtures were read on 2026-12-09 and their pages named no channel. The
reads sat in pipeline/channel_early_reads.json with their times, the centre carried the verdict and the read time,
and match_channels published all 33 as `not_yet`. `not_yet` is the one state a reader takes as "no read behind
this", so a read that named nothing has to leave its own mark, and a row that carries a channel cannot go on
saying none was announced.

The state is decided at the row (a channel wins, then a read that named none, then never read), never inherited
from the file the row was seeded with, and never over a state somebody else wrote.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as C  # noqa: E402

KEY = '2026-12-12|12:30|ys:10172|ys:9817'
READ_AT = '2026-12-09T22:14:08Z'


def row(**kw):
    r = {'match_key': KEY, 'kickoff_utc': '2026-12-12T12:30:00Z', 'broadcasts': [], 'channel_state': 'not_yet'}
    r.update(kw)
    return r


class TheStateFollowsTheRead(unittest.TestCase):
    def test_a_read_that_named_nothing_keeps_its_verdict_and_its_time(self):
        r = row()
        wrote = C.apply_read_state(r, {'read_at_utc': READ_AT, 'source_url': 'https://example.invalid/m/1'})
        self.assertEqual(wrote, C.NOT_LISTED)
        self.assertEqual(r['channel_state'], C.NOT_LISTED)
        self.assertEqual(r['read_at_utc'], READ_AT)
        self.assertIn(READ_AT, r['channel_state_note_ar'])
        self.assertEqual(r['broadcasts'], [], 'a verdict names no channel and must write none')

    def test_a_row_nobody_read_stays_not_yet(self):
        r = row()
        wrote = C.apply_read_state(r, None)
        self.assertEqual(wrote, '')
        self.assertEqual(r['channel_state'], 'not_yet')
        self.assertNotIn('read_at_utc', r)
        self.assertNotIn('channel_state_note_ar', r)

    def test_a_row_that_carries_a_channel_cannot_say_none_was_announced(self):
        r = row(broadcasts=[{'channel': 'بي إن سبورت 1', 'platform': None, 'commentator': None}])
        wrote = C.apply_read_state(r, {'read_at_utc': READ_AT})
        self.assertEqual(wrote, 'announced')
        self.assertEqual(r['channel_state'], 'announced')
        self.assertNotIn('read_at_utc', r, 'the read time belongs to a row the read filled, not to this one')

    def test_a_state_somebody_else_wrote_is_never_overwritten(self):
        for state in ('carried_forward', 'family_only', 'named_not_in_registry', 'not_checked'):
            with self.subTest(state=state):
                r = row(channel_state=state)
                self.assertEqual(C.apply_read_state(r, {'read_at_utc': READ_AT}), '')
                self.assertEqual(r['channel_state'], state)
                self.assertNotIn('read_at_utc', r)
                with_channel = row(channel_state=state,
                                   broadcasts=[{'channel': 'بي إن سبورت 1', 'platform': None, 'commentator': None}])
                self.assertEqual(C.apply_read_state(with_channel, None), '')
                self.assertEqual(with_channel['channel_state'], state)


class TheVerdictsAreReadFromTheFile(unittest.TestCase):
    def read(self, rows):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = os.path.join(tmp, 'channel_early_reads.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'schema': 1, 'rows': rows}, f, ensure_ascii=False)
        old = C.EARLY_READS
        C.EARLY_READS = path
        try:
            return C.read_early_page_verdicts()
        finally:
            C.EARLY_READS = old

    def test_only_a_read_that_named_nothing_is_a_verdict(self):
        verdicts, health = self.read([
            {'match_key': KEY, 'channel_state': 'not_listed', 'read_at_utc': READ_AT},
            {'match_key': '2026-12-12|15:00|ys:1|ys:2', 'channel_state': 'named', 'channel_ar': 'بي إن سبورت 1',
             'read_at_utc': READ_AT},
            {'match_key': '2026-12-12|16:00|ys:3|ys:4', 'channel_state': 'read_failed'},
        ])
        self.assertEqual(list(verdicts), [KEY])
        self.assertEqual(verdicts[KEY]['read_at_utc'], READ_AT)
        self.assertEqual(health['named_no_channel'], len(verdicts))
        self.assertEqual(health['verdict_with_no_time'], 0)

    def test_a_verdict_with_no_read_time_is_counted_and_not_written(self):
        verdicts, health = self.read([{'match_key': KEY, 'channel_state': 'not_listed'}])
        self.assertEqual(verdicts, {}, 'a verdict with no time is not a read this row can prove')
        self.assertEqual(health['verdict_with_no_time'], 1)


if __name__ == '__main__':
    unittest.main()
