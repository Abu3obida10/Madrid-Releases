import os, re, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_sources as b

NEED = {'match_center', 'match_channels', 'match_satellite', 'match_stats', 'match_scorers', 'competition_standings',
        'competition_scorers', 'expected_lineups', 'news', 'team_crests', 'channels_frequencies', 'quran', 'adhkar',
        'weather', 'logos'}


class Sources(unittest.TestCase):
    def setUp(self):
        self.doc = b.build()

    def test_covers_every_required_source(self):
        self.assertTrue(NEED <= {s['id'] for s in self.doc['sources']})

    def test_state_in_list_and_arabic(self):
        for s in self.doc['sources']:
            self.assertIn(s['state'], b.STATES)
            self.assertTrue(re.search('[\u0600-\u06ff]', s['state_ar']), s['id'])

    def test_unverified_carries_a_note(self):
        for s in self.doc['sources']:
            if not s['verified']:
                self.assertTrue(s['verified_note'], s['id'])

    def test_age_comes_from_the_read_time(self):
        import datetime as dt
        now = dt.datetime(2030, 1, 1, tzinfo=dt.timezone.utc)
        for s in b.build(now=now)['sources']:
            if s['read_at_utc']:
                self.assertGreater(s['age_min'], 1000)

    def test_a_source_with_no_file_is_unknown_never_ok(self):
        for s in self.doc['sources']:
            if s['file'] is None:
                self.assertEqual(s['state'], 'unknown')


if __name__ == '__main__':
    unittest.main()
