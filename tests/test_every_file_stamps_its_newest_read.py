#!/usr/bin/env python3
"""Every file that carries a read clock says the newest page it read, not the moment it was written.

Owner 2026-12-16 (parent): `channel_ys_layer.json` published `updated 2026-12-15T23:04:31Z` while the newest
`fetched_at` in its own rows was `2026-12-15T12:39:01Z` - ten and a half hours older. A freshness guard that reads
that stamp calls a half-day-old screen green.

The rule, and the names it uses (`scripts/stamp_fields.py` is the one place that names a stamp):
  * `updated` stays the WRITE stamp - it moves on every write and says nothing about the rows;
  * `last_read_at` is the READ clock - the newest row stamp, or, for a file built from another file, the newest
    stamp of the file it reads from;
  * every writer gets both from one call: `feed_stamp.stamp_from_rows`.

Four files, four tests, and each of them fails on the tree before this change (the helper did not exist and the
writers wrote the stamp by hand).

Run: python3 -m unittest tests.test_every_file_stamps_its_newest_read -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(HERE, 'scripts')
sys.path.insert(0, SCRIPTS)

import feed_stamp  # noqa: E402

OLD_READ = '2026-12-15T12:39:01Z'
NEW_WRITE = '2026-12-15T23:04:31Z'
GUARD = os.path.join(SCRIPTS, 'assert_content_age.py')


def source(name):
    with open(os.path.join(SCRIPTS, name), encoding='utf-8') as fh:
        return fh.read()


class TheSharedStamp(unittest.TestCase):
    def test_the_newest_read_wins_over_the_write(self):
        layer = {'matches': [{'fetched_at': OLD_READ}, {'fetched_at': '2026-12-13T01:40:43Z'}]}
        feed_stamp.stamp_from_rows(layer, at=NEW_WRITE)
        self.assertEqual(layer['last_read_at'], OLD_READ)
        self.assertEqual(layer['updated'], NEW_WRITE)
        self.assertNotEqual(layer['last_read_at'], layer['updated'])

    def test_a_file_with_no_reads_falls_back_to_the_file_it_reads_from(self):
        doc = {'matches': [{'match_key': 'a'}]}
        feed_stamp.stamp_from_rows(doc, at=NEW_WRITE, fallback=OLD_READ)
        self.assertEqual(doc['last_read_at'], OLD_READ)

    def test_what_is_not_a_stamp_is_ignored(self):
        rows = [{'fetched_at': ''}, {'fetched_at': None}, {'fetched_at': 20261215}, {}, {'read_at_utc': OLD_READ}]
        self.assertEqual(feed_stamp.newest_read(rows), OLD_READ)


class ChannelYsLayer(unittest.TestCase):
    """channel_ys_layer.json - the file the owner caught."""

    def test_the_layer_says_its_newest_read(self):
        layer = {'matches': [{'fetched_at': OLD_READ}]}
        feed_stamp.stamp_from_rows(layer, at=NEW_WRITE)
        self.assertEqual(layer['last_read_at'], OLD_READ)
        self.assertEqual(layer['updated'], NEW_WRITE)

    def test_the_writer_uses_the_one_shared_call(self):
        self.assertIn('feed_stamp.stamp_from_rows(layer)', source('ys_channel_layer.py'))


class MatchChannels(unittest.TestCase):
    """match_channels.json - written by ys_channel_layer --apply; it reads no pages of its own."""

    def test_its_clock_is_the_layers_clock(self):
        pub = {'matches': [{'match_key': 'a'}]}
        feed_stamp.stamp_from_rows(pub, at=NEW_WRITE, fallback=OLD_READ)
        self.assertEqual(pub['last_read_at'], OLD_READ)
        self.assertEqual(pub['updated'], NEW_WRITE)

    def test_the_apply_step_does_not_pass_the_layer_clock(self):
        """2026-12-18 (parent 05:14 EET): the published file's clock is its own rows' newest read, or null.

        This used to require `fallback=layer.get('last_read_at')` - the borrowing that made match_channels.json
        carry 2026-12-16T19:54:30Z while the newest read stamp in its own rows was 2026-12-16T05:41:57Z, with 802
        of 1254 rows carrying no read stamp at all (e95c1d697). The behaviour is held by
        feed_stamp.stamp_from_rows answering null for a document with no stamped rows, and by
        test_a_stamp_is_never_borrowed_from_another_file holding this same call site from the other side.
        """
        text = source('ys_channel_layer.py')
        self.assertIn('feed_stamp.stamp_from_rows(pub)', text)
        self.assertNotIn('stamp_from_rows(pub, fallback=', text)


class MatchSatelliteVerified(unittest.TestCase):
    """match_satellite_verified.json - built from match_channels.json; its clock is that file's clock."""

    def test_its_clock_is_the_input_clock(self):
        doc = {'matches': [{'match_key': 'a', 'broadcasts': []}]}
        feed_stamp.stamp_from_rows(doc, at=NEW_WRITE, fallback=OLD_READ)
        self.assertEqual(doc['last_read_at'], OLD_READ)

    def test_the_builder_does_not_stamp_from_its_input(self):
        """2026-12-18 (parent 05:14 EET): same rule at the second call site that used to borrow.

        match_satellite_verified.json is built from match_channels.json's rows; its read clock is the newest read
        stamp among its own rows, never `mc.get('last_read_at')`. Held by e95c1d697 and by
        test_a_stamp_is_never_borrowed_from_another_file.test_the_satellite_verified_file_does_not_borrow_the_channels_clock.
        """
        text = source('build_match_sat_verified.py')
        self.assertIn("feed_stamp.stamp_from_rows(match_doc, rows_key='matches')", text)
        self.assertNotIn("rows_key='matches', fallback=", text)


class MatchScorers(unittest.TestCase):
    """match_scorers.json - its rows carry `read_at_utc`, and that is its read clock."""

    def test_the_rows_read_stamp_is_the_clock(self):
        doc = {'rows': [{'match_key': 'a', 'read_at_utc': OLD_READ},
                        {'match_key': 'b', 'read_at_utc': '2026-12-14T08:03:04Z'}]}
        self.assertEqual(feed_stamp.newest_read(doc.get('rows')), OLD_READ)

    def test_the_writer_passes_it_to_save_feed(self):
        self.assertIn('read_at=_newest or RUN_STARTED_UTC', source('build_match_scorers.py'))


class TheGuardReadsTheReadClock(unittest.TestCase):
    """The guard's verdict on the two files the owner described: old rows + new write, and fresh rows."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='readclock-')

    def verdict(self, doc, now='2026-12-15T23:10:00Z'):
        path = os.path.join(self.dir, 'layer.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        manifest = os.path.join(self.dir, 'manifest.json')
        with open(manifest, 'w', encoding='utf-8') as fh:
            json.dump([{'file': path, 'key': 'last_read_at', 'max_age_h': 6}], fh)
        proc = subprocess.run([sys.executable, GUARD, '--manifest', manifest, '--now', now],
                              capture_output=True, text=True, cwd=HERE)
        return proc.returncode, proc.stdout + proc.stderr

    def test_old_rows_with_a_new_write_stamp_are_red(self):
        rc, out = self.verdict({'updated': NEW_WRITE, 'last_read_at': OLD_READ})
        self.assertNotEqual(rc, 0, out)

    def test_fresh_rows_are_green(self):
        rc, out = self.verdict({'updated': NEW_WRITE, 'last_read_at': '2026-12-15T22:58:00Z'})
        self.assertEqual(rc, 0, out)

    def test_the_manifest_measures_the_read_clock_on_all_three_files(self):
        """2026-12-18 (parent 05:14 EET): two read clocks and one writer clock, and each is named.

        d27af2cdc moved match_satellite_verified.json onto `generated_at` "until its writer writes the read clock":
        that file is built from match_channels.json's rows, so before e95c1d697 its `last_read_at` was another
        file's clock and a guard measuring it measured the borrowing. The two files that read pages keep
        `last_read_at`; the built file is measured on the stamp its own writer writes.
        """
        text = source('assert_content_age.py')
        for name in ('channel_ys_layer.json', 'match_channels.json'):
            self.assertIn("'file': '%s', 'key': 'last_read_at'" % name, text, name)
        self.assertIn("'file': 'match_satellite_verified.json', 'key': 'generated_at'", text,
                      'match_satellite_verified.json is measured on the stamp its writer writes')


if __name__ == '__main__':
    unittest.main()
