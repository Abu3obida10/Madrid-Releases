"""A team id is written into the field its own id space owns, and never into a key that claims another."""
import json
import os
import tempfile
import unittest
from unittest import mock

import scripts.build_match_center as C


def _run(rows, corrections):
    tmp = tempfile.mkdtemp()
    os.makedirs(os.path.join(tmp, 'data'))
    with open(os.path.join(tmp, 'data', 'team_ids.json'), 'w', encoding='utf-8') as fh:
        json.dump({'rows': corrections}, fh)
    with mock.patch.object(C, 'ROOT', tmp):
        C.apply_team_ids(rows)
    return rows


class TheIdSpace(unittest.TestCase):
    def test_a_365_id_goes_to_its_own_field_and_never_into_the_key(self):
        row = {'match_key': '2026-12-06|13:30|x3d55d4|x8d6c3f', 'kickoff_utc': '2026-12-06T13:30:00Z',
               'home_team_id': None, 'away_team_id': None, 'canon': '2026-12-06|13:30|x3d55d4|x8d6c3f'}
        corr = [{'match_key': '2026-12-06|13:30|x3d55d4|x8d6c3f', 'home_id': 90073, 'away_id': 149599,
                 'source': '365scores competitor record', 'names': {'home': 'سيويليلي', 'away': 'ديربان سيتي'}}]
        rows = _run([row], corr)
        r = rows[0]
        self.assertEqual(r.get('home_365_id'), 90073)
        self.assertEqual(r.get('away_365_id'), 149599)
        self.assertIsNone(r.get('home_team_id'))
        self.assertIsNone(r.get('away_team_id'))
        self.assertEqual(r.get('team_id_sources')['home']['id_space'], '365')
        self.assertNotIn('ys:90073', json.dumps(r, ensure_ascii=False))
        self.assertEqual(r['canon'], '2026-12-06|13:30|x3d55d4|x8d6c3f')

    def test_a_ys_record_still_fills_the_team_id(self):
        row = {'match_key': 'k', 'kickoff_utc': '2026-12-06T13:30:00Z',
               'home_team_id': None, 'away_team_id': None, 'canon': 'k'}
        corr = [{'match_key': 'k', 'home_id': 1234, 'away_id': 5678, 'source': 'ysscores competitor record',
                 'names': {'home': 'أ', 'away': 'ب'}}]
        r = _run([row], corr)[0]
        self.assertEqual(r.get('home_team_id'), 1234)
        self.assertEqual(r.get('team_id_sources')['home']['id_space'], 'ys')


if __name__ == '__main__':
    unittest.main()
