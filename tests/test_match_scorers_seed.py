"""The scorer job reads the current centre, and a publish with identical content writes nothing.

Owner 2026-12-07: the job started from its own published file, so a fixture the centre finished after the file was
seeded was invisible to it for ever. 101 finished matches had no scorer row and three republishes were byte-identical.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as B  # noqa: E402


def centre(*rows):
    return {'matches': list(rows)}


def fin(key, h=2, a=1, status='finished'):
    return {'match_key': key, 'status': status, 'date': key[:10], 'kickoff_utc': key[:10] + 'T18:00:00Z',
            'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
            'score': {'home': h, 'away': a}}


class Seed(unittest.TestCase):
    def test_a_finished_centre_fixture_missing_from_the_file_is_seeded(self):
        doc = {'rows': [{'match_key': 'old|key', 'scorers': []}]}
        doc, n = B.seed_from_centre(doc, 'now', centre(fin('2026-12-07|18:00|ys:1|ys:2')))
        self.assertEqual(n, 1)
        row = [r for r in doc['rows'] if r['match_key'].startswith('2026-12-07')][0]
        self.assertEqual(row['final_score'], [2, 1])
        # Owner 2026-12-07: 'ys:1' in the match key is a TEAM id, not a match id. Writing it into ys_match_id is what
        # sent 340 seeded rows to /ar/match/<team id>/x and made a live source look dead. The row keeps null.
        self.assertIsNone(row['ys_match_id'])
        self.assertEqual(row['scorers'], [])
        self.assertEqual(row['scorers_state'], 'not_parsed')
        self.assertIn('match_center', row['note'])

    def test_the_goals_the_centre_carries_are_seeded_rather_than_dropped(self):
        row = fin('2026-11-29|16:00|ys:101745|ys:101667', h=4, a=0)
        row['scorers'] = {'home': [{'player': 'محمود صلاح', 'minute': 15, 'type': 'goal', 'photo': 'p1'},
                                   {'player': 'طاهر محمد طاهر', 'minute': 46, 'type': 'penalty_goal', 'photo': 'p2'},
                                   {'player': 'أشرف بنشرقي', 'minute': 32, 'type': 'goal', 'photo': 'p3'},
                                   {'player': 'محمد شريف', 'minute': 84, 'type': 'goal', 'photo': 'p4'}],
                         'away': []}
        doc, _ = B.seed_from_centre({'rows': []}, 'now', centre(row))
        seeded = doc['rows'][0]
        self.assertEqual(seeded['scorers_state'], 'parsed')
        self.assertEqual(seeded['scorers_source'], 'match_center')
        self.assertEqual([g['player_name_ar'] for g in seeded['scorers']],
                         ['محمود صلاح', 'طاهر محمد طاهر', 'أشرف بنشرقي', 'محمد شريف'])
        self.assertEqual(seeded['scorers'][1]['type'], 'penalty')
        self.assertEqual([g['side'] for g in seeded['scorers']], ['home'] * 4)

    def test_a_centre_list_that_disagrees_with_its_own_score_is_held_for_review(self):
        row = fin('k2', h=2, a=1)
        row['scorers'] = {'home': [{'player': 'أ', 'minute': 10, 'type': 'goal'}], 'away': []}
        doc, _ = B.seed_from_centre({'rows': []}, 'now', centre(row))
        seeded = doc['rows'][0]
        self.assertEqual(seeded['scorers_state'], 'needs_review')
        self.assertEqual(seeded['scorers'], [])
        self.assertNotIn('scorers_source', seeded)
        self.assertIn('disagrees', seeded['note'])

    def test_a_fixture_that_has_not_finished_is_not_seeded(self):
        doc = {'rows': []}
        doc, n = B.seed_from_centre(doc, 'now', centre(fin('k', status='not_started')))
        self.assertEqual((n, doc['rows']), (0, []))

    def test_a_finished_fixture_with_no_score_is_not_seeded(self):
        row = fin('k')
        row['score'] = {'home': None, 'away': None}
        doc, n = B.seed_from_centre({'rows': []}, 'now', centre(row))
        self.assertEqual(n, 0)

    def test_a_row_that_exists_is_never_touched(self):
        doc = {'rows': [{'match_key': '2026-12-07|18:00|ys:1|ys:2', 'scorers': [{'minute': 9}]}]}
        before = json.dumps(doc, sort_keys=True)
        doc, n = B.seed_from_centre(doc, 'now', centre(fin('2026-12-07|18:00|ys:1|ys:2')))
        self.assertEqual(n, 0)
        self.assertEqual(json.dumps(doc, sort_keys=True), before)

    def test_it_is_idempotent(self):
        doc, first = B.seed_from_centre({'rows': []}, 'now', centre(fin('a'), fin('b')))
        doc, second = B.seed_from_centre(doc, 'later', centre(fin('a'), fin('b')))
        self.assertEqual((first, second), (2, 0))

    def test_the_signature_ignores_only_the_stamps(self):
        a = {'rows': [{'x': 1}], 'updated_at': 'a', 'note': 'n1'}
        b = {'rows': [{'x': 1}], 'updated_at': 'b', 'note': 'n2'}
        c = {'rows': [{'x': 2}], 'updated_at': 'a'}
        self.assertEqual(B.content_signature(a), B.content_signature(b))
        self.assertNotEqual(B.content_signature(a), B.content_signature(c))


if __name__ == '__main__':
    unittest.main()
