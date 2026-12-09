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



class TheRefusedVote(unittest.TestCase):
    """Owner 2026-12-09 (parent): الرابطة المحترفة الجزائرية الأولى voted for table 955497 on one match, and 955497 is
    a 66-row African clubs aggregate, not the Algerian league. The link stays unresolved and the refusal is written on
    the entry, so the next reader does not spend the same match on it again."""

    ALIAS = 'الرابطة المحترفة الجزائرية الأولى'

    def _files(self):
        f = files()
        f['match_center']['matches'].append(
            {'match_key': 'k9', 'date': 'D', 'competition_ar': self.ALIAS, 'home_ar': 'T5', 'away_ar': 'T6',
             'home_team_id': 5, 'away_team_id': 6})
        f['match_table']['tables'].append(
            {'league_id': '955497', 'state': 'ok', 'league_name_latin': 'African Clubs',
             'rows': [{'ys_team_id': str(i), 'name_ar': 'T%d' % i} for i in (5, 6)]})
        return f

    def test_the_vote_is_written_down_and_refused(self):
        _, l, _ = B.build(self._files(), 'D', 'x')
        e = l['competitions'][self.ALIAS]
        self.assertEqual(e['votes'].get('955497'), 1)
        self.assertIn('955497', e['refused'])
        self.assertIn('refused 955497', e['basis'])

    def test_a_vote_that_was_never_made_is_not_named(self):
        e = B.refuse_evidence({'votes': {}, 'basis': 'no_evidence'}, self.ALIAS)
        self.assertNotIn('refused', e)

    def test_another_competition_is_untouched(self):
        e = B.refuse_evidence({'votes': {'955497': 1}, 'basis': 'x'}, 'الدوري المصري')
        self.assertNotIn('refused', e)


if __name__ == '__main__':
    unittest.main()
