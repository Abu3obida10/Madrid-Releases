"""The channel layer is measured on the newest page read it holds, not on its content stamp.

`channel_ys_layer.json` carries two clocks: `updated`, which moves whenever the file is rewritten, and one
`fetched_at` per match page. On 2026-12-14 the file said 22:54Z while the newest page behind it had been read at
08:03Z, so a guard that reads the content stamp calls a 27-hour-old layer fresh. These cases pin the guard to the
read, and to the newest one.
"""

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import assert_content_age as guard  # noqa: E402
import feed_stamp  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 12, 0, 0, tzinfo=dt.timezone.utc)


def stamp(hours_ago):
    return (NOW - dt.timedelta(hours=hours_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')


class ContentAgeReadsTheNewestRead(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def layer(self, updated_hours_ago, fetched_hours_ago):
        # Owner 2026-12-16 (parent): the read clock lives in the file now, and the writer that puts it there is
        # `feed_stamp.stamp_from_rows` - so the file this guard reads is built by the code that builds it in
        # production, not by a hand-written stamp the guard could agree with and the lane never produce.
        path = os.path.join(self.tmp, 'channel_ys_layer.json')
        doc = {'schema': 1,
               'matches': [{'match_key': 'k%d' % i, 'fetched_at': None if h is None else stamp(h)}
                           for i, h in enumerate(fetched_hours_ago)]}
        feed_stamp.stamp_from_rows(doc, at=stamp(updated_hours_ago))
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f)
        return path

    def entry(self, path):
        return {'file': path, 'key': 'last_read_at', 'max_age_h': 6, 'schema': None}

    def test_a_moved_content_stamp_does_not_make_the_layer_fresh(self):
        ok, line, _record = guard.check(self.entry(self.layer(1, [27.7, 30.0])), NOW)
        self.assertFalse(ok, line)
        self.assertIn('STALE', line)
        self.assertIn('27.7 h old', line)
        self.assertIn('measured on last_read_at', line)

    def test_the_newest_read_is_the_one_measured(self):
        ok, line, _record = guard.check(self.entry(self.layer(1, [30.0, 1.5, 9.0])), NOW)
        self.assertTrue(ok, line)
        self.assertIn('1.5 h old', line)
        self.assertIn('1.5 h old', line,
                      'the guard measured something other than the newest of the three reads it holds')

    def test_rows_that_hold_no_read_cannot_prove_freshness(self):
        ok, line, _record = guard.check(self.entry(self.layer(1, [None, None])), NOW)
        self.assertFalse(ok, line)
        self.assertIn('NO STAMP', line)

    def test_the_layer_is_guarded_and_carries_a_limit(self):
        found = [e for e in guard.DEFAULT_MANIFEST if e['file'] == 'channel_ys_layer.json']
        self.assertEqual(1, len(found), 'the layer every channel is read from must be in the manifest')
        self.assertEqual('last_read_at', found[0]['key'],
                         'the guard must read the read clock, not the write stamp')
        self.assertNotIn('max_of', found[0],
                         'the newest read is written into the file by its writer, so the guard no longer derives it')
        self.assertEqual(6, found[0]['max_age_h'])


class TheSatelliteFileMeasuresTheStampItCarries(unittest.TestCase):
    """`match_satellite_verified.json` is measured on `generated_at` until its writer writes the read clock.

    Owner 2026-12-16 (parent 02:40 Cairo): the read-clock rename pointed this entry at `last_read_at`, and the file's
    only writer (`derive_match_satellite.py`) does not write that key - `build_match_sat_verified.py` refuses to write
    the file at all. So the gate refused every run with `NO STAMP`, step 9 never pushed, and the file could never
    gain the key. Measured on run 49681124324 at 00:38:54Z. The exception is temporary and named in the manifest.

    A file with NEITHER stamp still refuses: the exception moves which key is read, not whether a stamp is required.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def entry(self):
        found = [e for e in guard.DEFAULT_MANIFEST if e['file'] == 'match_satellite_verified.json']
        self.assertEqual(1, len(found), 'the file must stay in the manifest')
        return dict(found[0], file=os.path.join(self.tmp, 'match_satellite_verified.json'))

    def write(self, doc):
        path = self.entry()['file']
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f)
        return path

    def test_the_stamp_the_file_carries_is_the_one_measured(self):
        self.assertEqual('generated_at', self.entry()['key'],
                         'the temporary exception moved without a reason')
        self.write({'generated_at': stamp(1.5)})
        ok, line, record = guard.check(self.entry(), NOW)
        self.assertTrue(ok, line)
        self.assertIn('1.5 h old', line)
        self.assertIn('generated_at', line)
        self.write({'generated_at': stamp(9.0)})
        ok, line, _ = guard.check(self.entry(), NOW)
        self.assertFalse(ok, line)
        self.assertIn('STALE', line)

    def test_a_file_with_no_stamp_at_all_still_refuses(self):
        self.write({'schema': 1, 'counts': {}})
        ok, line, record = guard.check(self.entry(), NOW)
        self.assertFalse(ok, line)
        self.assertIn('NO STAMP', line)


if __name__ == '__main__':
    unittest.main()


class NewsIsMeasuredToo(unittest.TestCase):
    """2026-12-18 (parent 02:11 EET): `news.json` was in no manifest, and the strip the app draws (NewsRepository.kt:36)
    showed a 60 hour old item while the lane reported success every 15 minutes. A file the app reads has to be in the
    manifest, or the one question worth asking about it has no asker.
    """

    def test_news_json_is_in_the_manifest_with_an_hour(self):
        entry = [e for e in guard.DEFAULT_MANIFEST if e['file'] == 'news.json']
        self.assertEqual(len(entry), 1, 'news.json is measured')
        self.assertEqual(entry[0]['key'], 'generated_utc', 'the stamp the app measures its age by')
        self.assertEqual(entry[0]['max_age_h'], 1, 'the ticker runs every 15 minutes; an hour is four missed cycles')
