"""The repair touches exactly the two rows it was approved for, and touches them once.

Owner 2026-12-09 (parent 10:33): «عدد الترميم الأول اللي أنا موافق عليه: صفين مش صف» - the row keyed with the other
source's prefix, and the `centre_fill` duplicate the filler added beside it. Measured on the published files: 1
relabelled, 1 removed, 1065 rows before and 1064 after.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import repair_prefix_and_duplicate as R  # noqa: E402

CENTRE = [{'match_key': '2026-12-06|16:00|ys:1799393|ys:101668', 'date': '2026-12-06',
           'home_team_id': 1799393, 'away_team_id': 101668}]
FM_ROW = {'match_key': '2026-12-06|16:00|fm:1799393|fm:101668', 'date': '2026-12-06',
          'canon': '2026-12-06T16:00:00Z|fm:1799393|fm:101668', 'ys_match_id': '49854829',
          'fotmob_home_id': '1799393', 'fotmob_away_id': '101668',
          'broadcasts': [{'channel': 'beIN Xtra 2', 'state': 'confirmed'}], 'status': 'confirmed'}
FILL_ROW = {'match_key': '2026-12-06|16:00|ys:1799393|ys:101668', 'date': '2026-12-06',
            'canon': '2026-12-06T16:00:00Z|ys:1799393|ys:101668', 'origin': 'centre_fill',
            'broadcasts': [{'channel': 'beIN Xtra 2', 'state': 'confirmed'}]}


class TwoRowsAndOnlyTwo(unittest.TestCase):
    def test_the_prefixed_row_is_relabelled_and_the_duplicate_goes(self):
        out, rep = R.repair([dict(FM_ROW), dict(FILL_ROW)], CENTRE)
        self.assertEqual(len(rep['relabelled']), 1)
        self.assertEqual(len(rep['removed']), 1)
        self.assertEqual(len(out), 1)
        kept = out[0]
        self.assertEqual(kept['match_key'], '2026-12-06|16:00|ys:1799393|ys:101668')
        self.assertEqual(kept['canon'], '2026-12-06T16:00:00Z|ys:1799393|ys:101668')
        self.assertEqual(kept.get('ys_match_id'), '49854829')
        self.assertIsNone(kept.get('fotmob_home_id'))
        self.assertIsNone(kept.get('fotmob_away_id'))
        self.assertNotEqual(kept.get('origin'), 'centre_fill')
        self.assertIn('2026-12-06|16:00|fm:1799393|fm:101668', kept.get('legacy_keys') or [])

    def test_a_second_run_finds_nothing(self):
        out, _ = R.repair([dict(FM_ROW), dict(FILL_ROW)], CENTRE)
        again, rep = R.repair(out, CENTRE)
        self.assertEqual(rep, {'relabelled': [], 'removed': []})
        self.assertEqual(len(again), 1)

    def test_a_clean_file_is_left_alone(self):
        rows = [{'match_key': '2026-12-20|16:00|ys:1799393|ys:1111245', 'date': '2026-12-20'}]
        out, rep = R.repair(rows, CENTRE)
        self.assertEqual(rep, {'relabelled': [], 'removed': []})
        self.assertEqual(out, rows)

    def test_it_refuses_to_write_more_than_it_was_approved_for(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        ch = os.path.join(d, 'match_channels.json')
        ct = os.path.join(d, 'match_center.json')
        many = []
        for i in range(8):
            many.append({'match_key': '2026-12-0%d|16:00|fm:1799393|fm:101668' % (i + 1), 'date': '2026-12-0%d' % (i + 1)})
        json.dump({'matches': many}, open(ch, 'w'))
        json.dump({'matches': CENTRE}, open(ct, 'w'))
        before = open(ch).read()
        self.assertEqual(R.main(['--channels', ch, '--centre', ct, '--write']), 1)
        self.assertEqual(open(ch).read(), before)


if __name__ == '__main__':
    unittest.main()
