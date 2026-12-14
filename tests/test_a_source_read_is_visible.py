#!/usr/bin/env python3
"""A file that is rebuilt from a source read says when it was last read.

`updated_at` answers "did the rows move". It cannot answer "did the lane run", and for a file that is rebuilt every
cycle from a source the two questions are different: a cycle that reads and finds nothing new and a lane that was
cancelled before it pushed publish the same bytes. `match_channels.json` stood still for three hours on 2026-12-09
and nobody could tell which of the two it was.

`last_read_at` is that second instant. `feed_stamp.save_feed(..., read_at=...)` writes it, and it is not part of
the body, so it moves on every cycle while the marker still moves only when the rows do.

This test guards the artifact, not the caller: every published file in this repo that a lane rebuilds from a source
read has to carry a read clock, whatever script wrote it last. Four names carry the fact today; all four are
accepted while the files that use them are migrated, and `last_read_at` is the one every writer moves to. A file
that carries none of them has to be in the baseline below, and the baseline only shrinks.
"""
import json
import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASELINE = os.path.join(ROOT, 'scripts', 'source_read_baseline.json')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import stamp_fields  # noqa: E402

# The published files a lane rebuilds from a source read, and that the app or a guard reads.
SOURCE_READ_FILES = (
    'match_center.json',
    'match_channels.json',
    'match_stats.json',
    'match_live.json',
    'live_ticks.json',
    'channels_frequencies.json',
    'expected_lineups.json',
)


def read_clock(doc):
    """The read clock a document carries, or None. All four names are the same fact."""
    if not isinstance(doc, dict):
        return None
    for name in stamp_fields.READ_CLOCK_FIELDS:
        value = doc.get(name)
        if isinstance(value, str) and value:
            return value
    return None


BASELINE_SIZE = 5  # 2026-12-10: match_center, match_channels, live_ticks, channels_frequencies, expected_lineups


class AReadIsVisible(unittest.TestCase):
    def setUp(self):
        with open(BASELINE, encoding='utf-8') as fh:
            self.baseline = json.load(fh)

    def _doc(self, name):
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            return None
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)

    def test_every_source_read_file_carries_a_read_clock(self):
        silent = []
        for name in SOURCE_READ_FILES:
            doc = self._doc(name)
            if doc is None:
                continue
            if read_clock(doc) is None and name not in self.baseline:
                silent.append(name)
        self.assertEqual(silent, [], 'a file rebuilt from a source read does not say when it was read, and a cycle '
                         'that found nothing new looks exactly like a lane that died: %s' % ', '.join(silent))

    def test_the_baseline_does_not_grow(self):
        # a file that is silent today can only leave this list, never join it: the point of the guard is that the
        # number of files that cannot say when they were read goes down
        self.assertLessEqual(len(self.baseline), BASELINE_SIZE,
                             'the baseline grew: a file was excused instead of given a read clock')

    def test_the_baseline_only_holds_files_that_are_still_silent(self):
        still = [name for name in self.baseline if read_clock(self._doc(name)) is None]
        self.assertEqual(sorted(still), sorted(self.baseline),
                         'these files carry a read clock now; take them out of the baseline: %s'
                         % ', '.join(sorted(set(self.baseline) - set(still))))

    def test_the_four_names_are_one_definition(self):
        for name in ('last_read_at', 'last_read_utc', 'read_at', 'read_at_utc'):
            self.assertIn(name, stamp_fields.READ_CLOCK_FIELDS)
        self.assertEqual(stamp_fields.READ_CLOCK_FIELDS[0], stamp_fields.READ_CLOCK_FIELD,
                         'the name every writer moves to is not the first one a reader looks for')
        # the names this change introduces stay out of the strip list, so a commit that moves only the clock is
        # still a commit. `last_read_utc` is the exception and stays where the live lane already puts it: it rides
        # the served header, and moving it out of that list is a change to the live lane, not to this one.
        for name in ('last_read_at', 'read_at', 'read_at_utc'):
            self.assertNotIn(name, stamp_fields.BODY_IGNORED_FIELDS,
                             '%s is a read clock and must not be dropped as a write stamp: a commit that moves only '
                             'the clock is the commit that says the lane is alive' % name)

    def test_the_clock_is_read_under_every_name(self):
        for name in stamp_fields.READ_CLOCK_FIELDS:
            self.assertEqual(read_clock({name: '2026-12-10T00:00:00Z'}), '2026-12-10T00:00:00Z', name)
        self.assertIsNone(read_clock({'updated_at': '2026-12-10T00:00:00Z'}))


class SaveFeedWritesTheReadClock(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, 'a_feed.json')

    def _save(self, when, read_at, body=None):
        import datetime as dt
        import feed_stamp
        doc = dict(body or {'rows': [{'id': 'a'}]})
        feed_stamp.save_feed(self.path, doc, now=dt.datetime.strptime(when, '%Y-%m-%dT%H:%M:%SZ'), read_at=read_at)
        with open(self.path, encoding='utf-8') as fh:
            return json.load(fh)

    def test_a_read_is_written_and_the_marker_moves_with_it(self):
        written = self._save('2026-12-10T01:00:00Z', '2026-12-10T01:00:00Z')
        self.assertEqual(written['last_read_at'], '2026-12-10T01:00:00Z')
        self.assertEqual(written['updated_at'], '2026-12-10T01:00:00Z')

    def test_a_second_read_of_the_same_rows_moves_the_clock_and_not_the_marker(self):
        first = self._save('2026-12-10T01:00:00Z', '2026-12-10T01:00:00Z')
        second = self._save('2026-12-10T02:00:00Z', '2026-12-10T02:00:00Z', body=dict(first))
        self.assertEqual(second['last_read_at'], '2026-12-10T02:00:00Z', 'the read clock did not move')
        self.assertEqual(second['updated_at'], first['updated_at'], 'a read moved the content marker')

    def test_a_different_body_still_reads_as_changed(self):
        first = self._save('2026-12-10T01:00:00Z', '2026-12-10T01:00:00Z')
        second = self._save('2026-12-10T02:00:00Z', '2026-12-10T02:00:00Z',
                            body={'rows': [{'id': 'a'}, {'id': 'b'}]})
        self.assertNotEqual(second['updated_at'], first['updated_at'],
                            'a real change did not move the marker: the read clock took a content field with it')

    def test_a_writer_that_reads_nothing_writes_no_clock(self):
        import datetime as dt
        import feed_stamp
        doc = {'rows': [{'id': 'a'}]}
        feed_stamp.save_feed(self.path, doc, now=dt.datetime(2026, 12, 10, 1, 0, 0))
        with open(self.path, encoding='utf-8') as fh:
            written = json.load(fh)
        self.assertNotIn('last_read_at', written, 'a clock was written by a caller that never claimed to read')


if __name__ == '__main__':
    unittest.main()


class AMomentStateExpires(unittest.TestCase):
    """Parent 2026-12-10: not_announced_yet says a sentence about the future, and after kickoff there is no future.

    Seven rows on matches played on 5, 6 and 7 December still carried it. The fix is in the shape: a moment state
    carries the kickoff it is valid until and the time it was derived, and once kickoff passes it is derived again
    from what the row knows - a read clock means somebody looked and found no name, no read clock means nobody
    looked. Not the same value kept forever.
    """

    def _build(self):
        import importlib
        return importlib.import_module('build_match_center')

    def test_a_state_past_its_kickoff_is_derived_again(self):
        B = self._build()
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'not_announced_yet',
               'kickoff_utc': '2026-12-05T15:00:00Z', 'read_at_utc': '2026-12-09T22:58:31Z'}
        B.settle_commentator_page_state(rec)
        self.assertNotIn('commentator_state', rec, 'the sentence about the future is gone once the future has passed')
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')
        self.assertEqual(rec['state_valid_until'], '2026-12-05T15:00:00Z')
        self.assertEqual(rec['state_expired'], 'not_announced_yet')

    def test_no_read_clock_after_kickoff_means_nobody_looked(self):
        B = self._build()
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'not_listed',
               'kickoff_utc': '2026-12-09T19:00:00Z'}
        B.settle_commentator_page_state(rec)
        self.assertEqual(rec['commentator_page_state'], 'never_attempted')
        self.assertNotIn('commentator_state', rec)

    def test_a_state_before_its_kickoff_stays_and_says_how_long_it_holds(self):
        B = self._build()
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'not_announced_yet',
               'kickoff_utc': '2099-01-01T00:00:00Z'}
        B.settle_commentator_page_state(rec)
        self.assertEqual(rec['commentator_state'], 'not_announced_yet', 'still true, so still written')
        self.assertEqual(rec['state_valid_until'], '2099-01-01T00:00:00Z')
        self.assertNotIn('state_expired', rec)
