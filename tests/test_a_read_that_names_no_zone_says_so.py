"""The channels file can admit a read that names no zone, in its own words.

Pipeline parent 2026-12-11: `check_row_provenance.py` reads both published files, and the centre could say
"the listing names no zone" while the channels file had no way to say anything. So one fixture passed in one file
and failed in the other. A file that cannot express an admission will always fail a guard that accepts one, and the
guard must not be widened to excuse a file that says nothing - so the field is written where the row is built.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import channel_merge as M  # noqa: E402
import check_row_provenance as G  # noqa: E402

CHANNELS = os.path.join(HERE, 'match_channels.json')
# the served shape: a listing read that states an instant and names no zone
NO_ZONE = {'kind': 'listing_read', 'feed': 'ys_day', 'url': 'https://example.test/day',
           'read_at_utc': '2026-12-08T12:32:25Z', 'value_utc': '2026-12-16T20:00:00Z', 'raw_clock': '12:00 م'}
ZONED = dict(NO_ZONE, source_display_zone='America/Los_Angeles', raw_clock='09:45 م')


class AReadWithNoZoneSaysSo(unittest.TestCase):

    def test_a_read_that_names_no_zone_takes_a_reason(self):
        rows = [{'match_key': 'k', 'kickoff_sources': [dict(NO_ZONE)]}]
        self.assertEqual(M.mark_reads_with_no_zone(rows), 1)
        self.assertTrue(str(rows[0]['kickoff_sources'][0].get('zone_absent_reason') or '').strip())
        # and the guard stops naming the row it used to name
        self.assertIsNone(G.read_names_its_zone(rows[0]))

    def test_a_read_that_names_its_zone_takes_nothing(self):
        rows = [{'match_key': 'k', 'kickoff_sources': [dict(ZONED)]}]
        self.assertEqual(M.mark_reads_with_no_zone(rows), 0)
        self.assertNotIn('zone_absent_reason', rows[0]['kickoff_sources'][0])

    def test_a_reason_already_written_is_never_overwritten(self):
        read = dict(NO_ZONE, zone_absent_reason='the page prints no zone, recorded by hand')
        rows = [{'match_key': 'k', 'kickoff_sources': [read]}]
        self.assertEqual(M.mark_reads_with_no_zone(rows), 0)
        self.assertEqual(rows[0]['kickoff_sources'][0]['zone_absent_reason'],
                         'the page prints no zone, recorded by hand')

    def test_the_served_row_the_guard_named_is_the_one_that_takes_it(self):
        """Not a fixture: whatever the published channels file carries today, measured and printed.

        2026-12-18 (parent 08:54 Cairo): this used to require that the file still carried the row it was written
        against (`2026-12-17|18:00|ys:494050|ys:9867`) and went red when the data moved on - a test that fails because
        the world changed says nothing about the marker. It now measures the file it is given: how many rows it
        holds, how many reads name no zone, and that after marking, the guard names none. If the file carries no
        zone-less read this run, that number is printed - the three fixture tests above are what exercise the marker.
        """
        doc = json.load(open(CHANNELS, encoding='utf-8'))
        rows = doc['matches']
        self.assertGreater(len(rows), 100, 'the published channels file was not read')
        named = [r for r in rows if G.read_names_its_zone(r)]
        marked = M.mark_reads_with_no_zone(rows)
        after = [r['match_key'] for r in rows if G.read_names_its_zone(r)]
        print('channels file: %d row(s), %d read(s) named no zone, %d marked with a reason, %d still named'
              % (len(rows), len(named), marked, len(after)))
        self.assertEqual(after, [], 'a zone-less read the marker did not reach')


if __name__ == '__main__':
    unittest.main()
