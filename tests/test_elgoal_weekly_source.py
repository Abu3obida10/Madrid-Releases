"""The weekly table's channel is a row of its own, and a fixture the centre does not carry is counted.

Owner 2026-12-10 (parent 15:00): elgoal was first on the repair list because the reader and the table both
already existed - 112 rows stored, 17 with a channel, and no workflow calling the reader, so the lane printed
`not_built`. This reads the stored table; the fetcher is the separate patch that brings it in.

The match is on the fixture AND the kickoff, compared on one clock: the table prints Cairo time and the centre
carries UTC, and two meetings of the same clubs must not swap rows. Measured on the table published
2026-12-09T22:16Z against the 797 rows match_channels.json carries: 5 of the 17 channel rows land, and the
other 12 are fixtures the centre does not carry, counted `out_of_scope` with their own date.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as CM  # noqa: E402


def table_row(home='أندرلخت', away='هوفنهايم', channel='beIN Xtra 2', commentator='منتصر الأزهري',
              date='2026-12-10', time='19:45'):
    return {'date': date, 'cairo_time': time, 'competition_ar': 'الدوري الأوروبي',
            'home_ar': home, 'away_ar': away, 'channel_ar': channel, 'commentator_ar': commentator}


def centre_row(home='أندرلخت', away='هوفنهايم', kickoff='2026-12-10T17:45:00', key='2026-12-10|17:45|a|b'):
    """match_channels carries `home`/`away`; the centre carries `home_ar`/`away_ar`. The reader reads both."""
    return {'match_key': key, 'home': home, 'away': away, 'kickoff_utc': kickoff}


class ElgoalWeekly(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'elgoal_weekly.json')
        self._saved = CM.ELGOAL
        CM.ELGOAL = self.path

    def tearDown(self):
        CM.ELGOAL = self._saved

    def store(self, rows):
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump({'read_at_utc': '2026-12-09T22:16:00Z', 'rows': rows}, f, ensure_ascii=False)

    def test_the_lane_is_a_source_with_a_reader(self):
        self.assertIn('elgoal:weekly', CM.SOURCES)

    def test_the_table_and_the_centre_are_compared_on_the_same_clock(self):
        # 17:45 UTC is 19:45 in Cairo in December
        self.assertEqual(CM.cairo_stamp('2026-12-10T17:45:00'), '2026-12-10 19:45')
        self.assertEqual(CM.cairo_stamp('2026-12-10T20:00:00'), '2026-12-10 22:00')

    def test_a_fixture_the_centre_carries_is_a_row(self):
        self.store([table_row()])
        out, health = CM.read_elgoal([centre_row()])
        self.assertEqual(health['rows_contributed'], 1)
        rec = out['2026-12-10|17:45|a|b'][0]
        self.assertEqual(rec['channel'], 'beIN Xtra 2')
        self.assertEqual(rec['commentator'], 'منتصر الأزهري')
        self.assertEqual(rec['lane'], 'elgoal:weekly')

    def test_the_reader_reads_both_row_shapes(self):
        self.store([table_row()])
        ar = centre_row(key='k1')
        ar.pop('home'), ar.pop('away')
        ar.update({'home_ar': 'أندرلخت', 'away_ar': 'هوفنهايم'})
        out, health = CM.read_elgoal([ar])
        self.assertEqual(health['rows_contributed'], 1, 'the centre shape was not read')

    def test_a_fixture_the_centre_does_not_carry_is_counted_with_its_date(self):
        self.store([table_row(home='بورنموث', away='فيكتوريا بلزين', time='22:00')])
        out, health = CM.read_elgoal([centre_row()])
        self.assertEqual(out, {})
        self.assertEqual(health['out_of_scope'], 1)
        self.assertEqual(health['out_of_scope_newest'], '2026-12-10 22:00')
        self.assertEqual(health['out_of_scope_sample'][0]['table_row']['home_ar'], 'بورنموث')

    def test_the_same_two_clubs_on_another_day_do_not_swap_rows(self):
        self.store([table_row(date='2026-11-05', time='19:45')])
        out, health = CM.read_elgoal([centre_row()])
        self.assertEqual(out, {})
        self.assertEqual(health['out_of_scope'], 1)

    def test_a_table_row_with_no_channel_contributes_nothing_and_is_not_out_of_scope(self):
        self.store([table_row(channel='')])
        out, health = CM.read_elgoal([centre_row()])
        self.assertEqual(out, {})
        self.assertEqual(health['rows_with_channel'], 0)
        self.assertEqual(health['out_of_scope'], 0)

    def test_a_missing_table_is_a_refusal_not_an_empty_run(self):
        out, health = CM.read_elgoal([centre_row()])
        self.assertFalse(health['ok'])
        self.assertEqual(out, {})


if __name__ == '__main__':
    unittest.main()
