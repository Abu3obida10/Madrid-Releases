import sys, os, json, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import league_scorers_guard as g

NOW = '2026-12-07T00:36:03Z'
EG_SRC = 'https://data.fotmob.com/stats/519/season/1000000504/goals.json'
ECL_SRC = 'https://data.fotmob.com/stats/10216/season/47761/goals.json'
EG = [{'rank': 1, 'player_en': 'Mahmoud Mamdouh', 'value': 8}]
ASSIST = [{'rank': 1, 'player_en': 'Mohamed Chibi', 'value': 3}]


def row(lid, ar, source=None, updated=NOW, scorers=None, assists=None):
    return {'competition_ar': ar, 'fotmob_league_id': lid, 'source': source, 'updated': updated,
            'status': 'ok' if (scorers or assists) else 'no_source',
            'scorers': list(scorers or []), 'assists': list(assists or [])}


class TestAttribution(unittest.TestCase):
    def test_league_of_reads_the_id_in_a_stats_url(self):
        self.assertEqual(g.league_of(EG_SRC), '519')
        self.assertIsNone(g.league_of(''))
        self.assertIsNone(g.league_of('https://www.fotmob.com/leagues/519/stats/x/players'))

    def test_a_body_without_its_own_source_is_not_sourced(self):
        self.assertFalse(g.body_is_sourced(row(139, 'كأس السوبر الإسباني', None, scorers=EG, assists=ASSIST)))
        self.assertTrue(g.body_is_sourced(row(519, 'الدوري المصري الممتاز', EG_SRC, scorers=EG, assists=ASSIST)))
        self.assertTrue(g.body_is_sourced(row(139, 'كأس السوبر الإسباني')))  # no table, nothing to attribute

    def test_a_source_naming_another_league_is_not_a_source(self):
        # the shape of the defect: id 139 pointing at the Egyptian league's file
        r = row(139, 'كأس السوبر الإسباني', EG_SRC, scorers=EG, assists=ASSIST)
        self.assertFalse(g.body_is_sourced(r))

    def test_page_links_are_kept_only_for_the_league_asked_for(self):
        page = '<a href="%s">x</a><a href="%s">y</a>' % (EG_SRC, ECL_SRC)
        self.assertEqual(g.pick_stats_urls(page, '519'), {'goals': EG_SRC})
        self.assertEqual(g.pick_stats_urls(page, '10216'), {'goals': ECL_SRC})
        self.assertEqual(g.pick_stats_urls(page, '10074'), {})  # no page of its own -> nothing to fetch
        self.assertEqual(g.pick_stats_urls('', '139'), {})

    def test_a_copy_with_one_stamp_cannot_be_published(self):
        rows = [row(519, 'الدوري المصري الممتاز', EG_SRC, scorers=EG, assists=ASSIST),
                row(139, 'كأس السوبر الإسباني', EG_SRC, scorers=EG, assists=ASSIST)]
        with self.assertRaises(ValueError) as e:
            g.guard_no_copies(rows)
        self.assertIn('139', str(e.exception))
        self.assertIn('519', str(e.exception))

    def test_same_rows_at_a_different_stamp_are_not_refused(self):
        # two competitions legitimately listing the same player must not trip the guard: the stamp differs
        rows = [row(519, 'الدوري المصري الممتاز', EG_SRC, scorers=EG, assists=ASSIST),
                row(10216, 'دوري المؤتمر الأوروبي', ECL_SRC, updated='2026-12-07T00:37:48Z',
                    scorers=EG, assists=ASSIST)]
        g.guard_no_copies(rows)

    def test_empty_rows_are_never_copies(self):
        rows = [row(139, 'كأس السوبر الإسباني'), row(10074, 'كأس السوبر السعودي')]
        g.guard_no_copies(rows)

    def test_repair_drops_the_table_and_says_why(self):
        rows = [row(139, 'كأس السوبر الإسباني', None, scorers=EG, assists=ASSIST)]
        rows, repaired = g.repair_unsourced(rows, '2026-12-07T01:00:00Z')
        self.assertEqual(len(repaired), 1)
        r = rows[0]
        self.assertEqual((r['status'], r['scorers'], r['assists'], r['source']), ('no_source', [], [], None))
        self.assertEqual(r['competition_ar'], 'كأس السوبر الإسباني')
        self.assertEqual(r['updated'], '2026-12-07T01:00:00Z')
        self.assertIn('could not attribute', r['refresh_note'])
        g.guard_no_copies(rows)  # a repaired file is publishable

    def test_repair_leaves_a_sourced_row_alone(self):
        rows = [row(519, 'الدوري المصري الممتاز', EG_SRC, scorers=EG, assists=ASSIST)]
        before = json.dumps(rows, ensure_ascii=False, sort_keys=True)
        rows, repaired = g.repair_unsourced(rows, '2026-12-07T01:00:00Z')
        self.assertEqual(repaired, [])
        self.assertEqual(json.dumps(rows, ensure_ascii=False, sort_keys=True), before)


class TestPublishedFile(unittest.TestCase):
    """The file the worker serves: no table without its own source, no two competitions with one table."""

    def setUp(self):
        p = os.path.join(os.path.dirname(__file__), '..', 'league_scorers.json')
        self.rows = json.load(open(p, encoding='utf-8'))['competitions']

    def test_every_published_table_names_its_own_league(self):
        bad = [(r.get('fotmob_league_id'), r.get('competition_ar')) for r in self.rows if not g.body_is_sourced(r)]
        self.assertEqual(bad, [])

    def test_no_two_competitions_carry_the_same_rows(self):
        g.guard_no_copies(self.rows)


if __name__ == '__main__':
    unittest.main()
