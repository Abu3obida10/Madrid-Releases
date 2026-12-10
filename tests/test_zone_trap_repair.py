"""The rows a display zone moved, and the gate that has to see the next one.

Pipeline parent 2026-12-10: a session whose settings page said Asia/Riyadh wrote twelve 2026-12-11 fixtures nine
hours early. Two things are tested here and they are the two halves of one rule: the lane puts back the time the row
itself recorded as the one it replaced, and the guard catches the next one by the only thing that can - a second read.
A fake zone that was converted consistently still converts, so conversion alone cannot see it.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'scripts'), os.path.join(ROOT, 'scripts', 'feed_gate')):
    if p not in sys.path:
        sys.path.insert(0, p)

import kickoff_reread_worker as W                                          # noqa: E402

try:
    from feed_gate import validate_feeds as V
except ImportError:                                                       # the gate is importable flat too
    import validate_feeds as V                                            # noqa: E402


def trap_row(date='2026-12-11', was='19:30', moved='10:30', home='ys:9790', away='ys:10189'):
    """One row shaped the way the twelve are: a correction off a time the layer read in its own zone."""
    return {
        'match_key': '%s|%s|%s|%s' % (date, moved, home, away),
        'date': date,
        'kickoff_utc': '%sT%s:00Z' % (date, moved),
        'kickoff_corrected_from': '%sT%s:00Z' % (date, was),
        'kickoff_policy': 'replaced_by_newer_read',
        'kickoff_source': 'https://www.ysscores.com/ar/match_date_to?December 11,2026',
        'fixture_layer_source': {'kind': 'listing_read', 'feed': 'ys_day', 'read_at_utc': '2026-12-08T12:32:24Z',
                                 'url': 'https://www.ysscores.com/ar/match_date_to?December 11,2026',
                                 'value_utc': '%sT%s:00Z' % (date, was), 'source_display_zone': 'America/Los_Angeles',
                                 'raw_clock': '11:30 ص'},
        'kickoff_sources': [{'kind': 'listing_read', 'feed': 'ys_day',
                             'url': 'https://www.ysscores.com/ar/match_date_to?December 11,2026',
                             'read_at_utc': '2026-12-10T10:50:27Z',
                             'value_utc': '%sT%s:00Z' % (date, moved), 'source_display_zone': 'Asia/Riyadh',
                             'raw_clock': '01:30 م'}],
        'broadcasts': [{'channel': 'beIN 1', 'platform': 'beIN'}],
    }


class TheTwelveAreRestored(unittest.TestCase):
    def test_the_rows_come_back_to_the_time_they_recorded(self):
        doc = {'matches': [trap_row() for _ in range(12)]}
        # twelve distinct fixtures, the way the file carries them
        for n, row in enumerate(doc['matches']):
            row['match_key'] = '2026-12-11|10:%02d|ys:%d|ys:%d' % (30 + n, 9000 + n, 10000 + n)
            row['kickoff_utc'] = '2026-12-11T10:%02d:00Z' % (30 + n)
            row['kickoff_corrected_from'] = '2026-12-11T19:%02d:00Z' % (30 + n)
            row['fixture_layer_source']['value_utc'] = row['kickoff_corrected_from']
            row['kickoff_sources'][0]['value_utc'] = row['kickoff_utc']
        expected = [row['kickoff_corrected_from'] for row in doc['matches']]
        patches = W.repair_zone_shifted(doc)
        self.assertEqual(12, len(patches))
        for want, row in zip(expected, doc['matches']):
            # the restored time is the one the row recorded as the time it replaced, and the trap's time stays on the
            # row as what it moved off
            self.assertEqual(want, row['kickoff_utc'])
            self.assertTrue(row['kickoff_corrected_from'].endswith('10:%s:00Z' % row['kickoff_utc'][14:16]))
            self.assertTrue(row['match_key'].startswith('2026-12-11|19:'), row['match_key'])
            self.assertTrue(any(k.startswith('2026-12-11|10:') for k in row['legacy_keys']), row['legacy_keys'])
            self.assertEqual(W.ZONE_TRAP_WHY, row['kickoff_refused_reads']['recent'][-1]['why'])
            self.assertEqual('Asia/Riyadh',
                             row['kickoff_refused_reads']['recent'][-1]['rejected_reading']['source_display_zone'])
            self.assertEqual('restored_from_source', row['kickoff_policy'])
            self.assertEqual([{'channel': 'beIN 1', 'platform': 'beIN'}], row['broadcasts'])

    def test_a_second_run_changes_nothing(self):
        doc = {'matches': [trap_row()]}
        self.assertEqual(1, len(W.repair_zone_shifted(doc)))
        self.assertEqual([], W.repair_zone_shifted(doc))

    def test_a_reschedule_is_left_alone(self):
        # two and a half hours is not a zone, and three hours between two readings in the same zone is a real move
        a = trap_row(was='19:15', moved='16:45')
        b = trap_row(was='19:30', moved='16:30')
        b['fixture_layer_source']['source_display_zone'] = 'Asia/Riyadh'
        doc = {'matches': [a, b]}
        self.assertEqual([], W.repair_zone_shifted(doc))
        self.assertEqual('2026-12-11T16:45:00Z', a['kickoff_utc'])
        self.assertEqual('2026-12-11T16:30:00Z', b['kickoff_utc'])


class TheTrapIsAZoneThatLiesAboutItself(unittest.TestCase):
    """The old guard failed a row for its zone and named 101 rows whose clocks all converted.

    A zone the session recorded and was not reading in still converts - that is the trap - so the guard asks for a
    second read instead, and the ceiling that let a file sit above zero wrong rows is gone with it.
    """

    def _run(self, rows):
        res = {'status': 'ok', 'records': 0, 'complete': 0, 'partial': 0, 'empty': 0,
               'fields': {}, 'metrics': {}, 'errors': [], 'warnings': []}
        V.check_clock_zone(res, rows, {})
        return res

    def test_the_ceiling_machinery_is_gone(self):
        for name in ('CLOCK_ZONE_CHANGED_CEILING', 'CLOCK_ZONE_CHANGED_CEILING_MEASURED',
                     'CLOCK_ZONE_CHANGED_CEILING_BY_FILE', 'EXPECTED_CLOCK_ZONE'):
            self.assertFalse(hasattr(V, name), name)

    def test_a_fake_zone_that_converts_is_not_caught_by_conversion(self):
        """The twelve: 01:30 م read in Asia/Riyadh is 10:30Z, and the row publishes 10:30Z. Nothing here looks wrong."""
        rows = [('2026-12-11|10:30|ys:9790|ys:10189',
                 {'kickoff_sources': [{'source_display_zone': 'Asia/Riyadh', 'raw_clock': '01:30 م',
                                       'value_utc': '2026-12-11T10:30:00Z'}]})]
        res = self._run(rows)
        self.assertEqual([], res['errors'])
        self.assertEqual(1, res['metrics']['clock_zone_single_source']['count'],
                         'one read, so the conversion is checked and the clock is not confirmed')

    def test_two_reads_that_reach_different_times_are_the_trap(self):
        rows = [('2026-12-11|10:30|ys:9790|ys:10189',
                 {'kickoff_sources': [
                     {'source_display_zone': 'America/Los_Angeles', 'raw_clock': '11:30 ص', 'value_utc': '2026-12-11T19:30:00Z'},
                     {'source_display_zone': 'Asia/Riyadh', 'raw_clock': '01:30 م', 'value_utc': '2026-12-11T10:30:00Z'}]})]
        res = self._run(rows)
        self.assertEqual([('clock_zone_reads_disagree', 1)], [(e['check'], e['count']) for e in res['errors']])


if __name__ == '__main__':
    unittest.main()
