"""The filler matches by the two ids, whatever prefix the key was written under.

Owner 2026-12-09 (parent 10:32). `match_channels.json` held `2026-12-06|16:00|fm:1799393|fm:101668` (ويلييتي سبورت x
بترو أتلتيكو) while the centre published the same fixture as `2026-12-06|16:00|ys:1799393|ys:101668`. The numbers are
the centre's own, the prefix is the other source's, and side_ids read an id only when the prefix was `ys:` - so the
match fell back to names, `ويلييتي سبورت` did not equal `ويليتي`, and the filler added a second row for a fixture the
file already carried.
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

import fill_channels_from_centre as F  # noqa: E402


def _centre_row(home='ويليتي', away='بيترو أتلتيكو', h=1799393, a=101668, kick='2026-12-06T16:00:00Z'):
    return {'match_key': '2026-12-06|16:00|ys:%s|ys:%s' % (h, a), 'kickoff_utc': kick, 'date': kick[:10],
            'home_ar': home, 'away_ar': away, 'home_team_id': h, 'away_team_id': a,
            'competition_ar': 'دوري أبطال أفريقيا', 'channel_ar': None}


class TheVeliaRowIsOneFixtureNotTwo(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.ch = os.path.join(self.d, 'match_channels.json')
        self.ct = os.path.join(self.d, 'match_center.json')
        json.dump({'matches': [{
            'match_key': '2026-12-06|16:00|fm:1799393|fm:101668', 'date': '2026-12-06',
            'kickoff_utc': '2026-12-06T16:00:00Z', 'home': 'ويلييتي سبورت', 'away': 'بترو أتلتيكو',
            'home_name_ar': 'ويلييتي سبورت', 'away_name_ar': 'بترو أتلتيكو',
            'canon': '2026-12-06T16:00:00Z|fm:1799393|fm:101668',
            'fotmob_home_id': '1799393', 'fotmob_away_id': '101668', 'ys_match_id': '49854829',
            'broadcasts': [{'channel': 'beIN Xtra 2', 'state': 'confirmed'}], 'status': 'confirmed'}]},
            open(self.ch, 'w', encoding='utf-8'), ensure_ascii=False)
        json.dump({'matches': [_centre_row()]}, open(self.ct, 'w', encoding='utf-8'), ensure_ascii=False)
        self._old = (F.CH, F.CT, F.CANON)
        F.CH, F.CT, F.CANON = self.ch, self.ct, os.path.join(self.d, 'team_canon.json')

    def tearDown(self):
        F.CH, F.CT, F.CANON = self._old

    def test_no_second_row_is_added_for_a_fixture_the_file_holds(self):
        rc = F.main()
        self.assertEqual(rc, 0)
        rows = json.load(open(self.ch, encoding='utf-8'))['matches']
        self.assertEqual(len(rows), 1, [r.get('match_key') for r in rows])
        self.assertEqual(rows[0]['match_key'], '2026-12-06|16:00|fm:1799393|fm:101668')
        self.assertNotEqual(rows[0].get('origin'), 'centre_fill')

    def test_a_fixture_the_file_does_not_hold_is_still_added(self):
        json.dump({'matches': [_centre_row(home='الأهلي', away='الزمالك', h=101745, a=101752)]},
                  open(self.ct, 'w', encoding='utf-8'), ensure_ascii=False)
        F.main()
        rows = json.load(open(self.ch, encoding='utf-8'))['matches']
        self.assertEqual(len(rows), 2)
        self.assertTrue(any(r.get('origin') == 'centre_fill' for r in rows))


class TheIdComesOutOfAnySourceSlot(unittest.TestCase):
    def test_a_ys_slot_gives_its_number(self):
        self.assertEqual(F.side_ids({'canon': '2026-12-06T16:00:00Z|ys:1|ys:2'}), ('1', '2'))

    def test_an_fm_slot_gives_its_number_too(self):
        self.assertEqual(F.side_ids({'canon': '2026-12-06T16:00:00Z|fm:1799393|fm:101668'}),
                         ('1799393', '101668'))

    def test_a_name_placeholder_is_never_an_id(self):
        self.assertEqual(F.side_ids({'canon': 'x|n:فريق|n:تاني'}), ('', ''))


if __name__ == '__main__':
    unittest.main()
