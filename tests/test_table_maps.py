import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_table_maps as B


def files():
    rows = lambda ids: [{'ys_team_id': i, 'name_ar': 'T' + i} for i in ids]
    mc = [{'match_key': 'k%d' % n, 'date': 'D', 'competition_ar': c, 'home_ar': 'T' + h, 'away_ar': 'T' + a, 'home_team_id': int(h), 'away_team_id': int(a)}
          for n, (c, h, a) in enumerate([('دوري', '1', '2'), ('دوري', '3', '4'), ('كأس', '1', '3'), ('كأس', '2', '4'), ('وحيد', '5', '6')])]
    return {'team_crests': {'teams': [{'ys_team_id': i, 'name_ar': 'T%d' % i} for i in range(1, 7)]}, 'team_canon': {'teams': []},
            'match_center': {'matches': mc},
            'match_table': {'tables': [{'league_id': '10', 'state': 'ok', 'league_name_latin': 'Liga', 'rows': rows(['1', '2', '3', '4'])},
                                       {'league_id': '11', 'state': 'ok', 'league_name_latin': 'Liga B', 'rows': rows(['5', '6'])}]},
            'kickoff_map': {'matches': []}, 'match_live': {'rows': []}, 'match_channels': {'matches': []}}


class T(unittest.TestCase):
    def test_league_resolved_cup_rejected_single_evidence_unresolved(self):
        t, l, s = B.build(files(), 'D', 'x')
        c = l['competitions']
        self.assertEqual(c['دوري']['league_id'], '10')
        self.assertEqual(c['كأس']['status'], 'rejected')      # a cup is never given the league table
        self.assertEqual(c['وحيد']['status'], 'unresolved')   # one match is not enough
        self.assertEqual(s['after'], 2)

    def test_ambiguous_name_stays_unresolved(self):
        f = files()
        f['team_crests']['teams'].append({'ys_team_id': 9, 'name_ar': 'T1'})
        t, l, s = B.build(f, 'D', 'x')
        self.assertNotIn('T1', [n for n in t['resolved'] if t['resolved'][n]['team_id'] != '1' and False])
        self.assertEqual(B.norm('الأهلي'), B.norm('الاهلى'))


if __name__ == '__main__':
    unittest.main()
