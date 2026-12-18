"""The scorer job reads the current centre, and a publish with identical content writes nothing.

Owner 2026-12-07: the job started from its own published file, so a fixture the centre finished after the file was
seeded was invisible to it for ever. 101 finished matches had no scorer row and three republishes were byte-identical.
"""
import json
import os
import shutil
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
        # 'ys:1' in the match key is a TEAM id, not a match id. Writing it into ys_match_id is what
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


class RepoIds(unittest.TestCase):
    """A row the repo already knows the match id for is mechanical work, not a scrape - and only a ysscores id counts.

    Owner 2026-12-07: after the centre repair, 86 rows were still not_parsed and 72 of them had their ysscores match id
    written in another file of the same repo. The one way to get this wrong is to read an id from a URL that is not
    ysscores: fotmob.com/match/<id> and a 365 gameId have a similar shape and answer 404 on the match page.
    """

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.key = '2026-12-07|18:00|ys:101745|ys:101667'

    def write(self, name, obj):
        with open(os.path.join(self.dir, name), 'w', encoding='utf-8') as fh:
            json.dump(obj, fh)

    def row(self):
        return {'match_key': self.key, 'scorers': [], 'scorers_state': 'not_parsed', 'ys_match_id': None,
                'home_slug': 'ys:101745', 'away_slug': 'ys:101667', 'final_score': [1, 0]}

    def test_the_id_another_file_already_carries_is_attached_and_the_row_still_waits_to_be_fetched(self):
        self.write('match_channels.json', {'matches': [{'match_key': self.key, 'ys_match_id': '6050016'}]})
        doc, n = B.attach_repo_ids({'rows': [self.row()]}, root=self.dir)
        row = doc['rows'][0]
        self.assertEqual(n['filled'], 1)
        self.assertEqual(row['ys_match_id'], '6050016')
        self.assertEqual(row['ys_match_id_source'], 'match_channels.json')
        # the id is not evidence that the page has events: the state and the note both say so
        self.assertEqual(row['scorers_state'], 'not_parsed')
        self.assertIn('not opened', row['ys_match_id_note'])

    def test_two_files_naming_two_ids_hold_the_row_for_review_instead_of_picking_one(self):
        self.write('match_channels.json', {'matches': [{'match_key': self.key, 'ys_match_id': '6050016'}]})
        self.write('match_center.json', {'matches': [{'match_key': self.key, 'source_url':
                                                      'https://www.ysscores.com/ar/match/6050017/x'}]})
        doc, n = B.attach_repo_ids({'rows': [self.row()]}, root=self.dir)
        row = doc['rows'][0]
        self.assertEqual(n['needs_review'], 1)
        self.assertEqual(row['scorers_state'], 'needs_review')
        self.assertIn('match_channels.json', row['note'])
        self.assertIn('match_center.json', row['note'])
        self.assertIsNone(row['ys_match_id'])

    def test_a_fotmob_url_is_not_a_match_id(self):
        os.makedirs(os.path.join(self.dir, 'match_details'), exist_ok=True)
        self.write(os.path.join('match_details', self.key.replace('|', '_').replace(':', '_') + '.json'),
                   {'match_key': self.key, 'venue': {'provenance': {'url': 'https://www.fotmob.com/match/6580844'}}})
        doc, n = B.attach_repo_ids({'rows': [self.row()]}, root=self.dir)
        row = doc['rows'][0]
        self.assertEqual(n['unresolved'], 1)
        self.assertIsNone(row['ys_match_id'])


class Marker(unittest.TestCase):
    """A feed whose content moved and whose marker did not is a file that lies to a caching reader.

    Owner 2026-12-07: the served match_scorers.json was migrated 2 -> 3 at 19:16Z and updated_at stayed at 19:02Z.
    """

    def test_a_write_that_changes_the_content_moves_the_marker(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), 'match_scorers.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 2, 'updated_at': '2026-12-07T19:02:21Z', 'rows': []}, fh)
        changed, was, marker = B.write_feed({'schema': 3, 'rows': []}, path=path)
        self.assertTrue(changed)
        self.assertEqual(was, '2026-12-07T19:02:21Z')
        self.assertNotEqual(marker, was)
        self.assertEqual(json.load(open(path, encoding='utf-8'))['updated_at'], marker)

    def test_a_writer_that_freezes_the_marker_is_refused(self):
        import tempfile
        import feed_stamp
        path = os.path.join(tempfile.mkdtemp(), 'match_scorers.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 2, 'updated_at': '2026-12-07T19:02:21Z', 'rows': []}, fh)
        real = feed_stamp.save_feed
        try:
            # write_feed declares the scope a write touched (the served file carries a scope record), so the
            # fake has to take the same keyword or the test fails on a signature instead of on the marker.
            feed_stamp.save_feed = lambda p, d, now=None, scope=None, read_at=None: (True, '2026-12-07T19:02:21Z')
            with self.assertRaises(SystemExit):
                B.write_feed({'schema': 3, 'rows': []}, path=path)
        finally:
            feed_stamp.save_feed = real
