import datetime as dt, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import live_job as L

NOW = dt.datetime(2026, 12, 1, 11, 0, tzinfo=dt.timezone.utc)
PAGE = ('<script type="application/ld+json">{"startDate":"2026-12-01T10:00:00+00:00"}</script>'
        '<b id="home-score-77" class="x">1</b><b id="away-score-77">0</b><span id="between-time-77" class="t">02:02 \u0627\u0644\u0634\u0648\u0637 \u0627\u0644\u062b\u0627\u0646\u064a</span>'
        '<div class="title">\u0645\u0644\u0639\u0628 \u0627\u0644\u0645\u0628\u0627\u0631\u0627\u0629</div>\n<div class="content"><a href="/s">\u0627\u0633\u062a\u0627\u062f \u0645\u062b\u0627\u0644</a></div>'
        '<a class="match-info-referees__name" href="/r">\u062d\u0643\u0645 \u0645\u062b\u0627\u0644</a>')
LIST = '<a href="https://www.ysscores.com/ar/match/77/A-vs-B" class="c" home_name="A" away_name="B">x</a>'


class Parse(unittest.TestCase):
    def test_fields(self):
        p = L.parse(PAGE, '77')
        self.assertEqual((p['score_home'], p['score_away']), ('1', '0'))
        self.assertEqual(p['stadium_ar'], '\u0627\u0633\u062a\u0627\u062f \u0645\u062b\u0627\u0644')
        self.assertEqual(p['referee_ar'], '\u062d\u0643\u0645 \u0645\u062b\u0627\u0644')
        self.assertEqual(L.status_of(p, dt.datetime(2026, 12, 1, 10, tzinfo=dt.timezone.utc), NOW), 'live')

    def test_missing_fields_stay_null(self):
        p = L.parse('<html></html>', '5')
        self.assertIsNone(p['stadium_ar']); self.assertIsNone(p['referee_ar']); self.assertIsNone(p['score_home'])
        self.assertEqual(L.status_of(p, NOW + dt.timedelta(hours=2), NOW), 'not_started')

    def test_list(self):
        self.assertEqual(L.list_page(LIST), {'77': 'https://www.ysscores.com/ar/match/77/A-vs-B'})


class Run(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); L.ROOT = self.d
        # Owner 2026-12-08 (parent): TICKS is computed from ROOT when the module is imported, so setting ROOT alone
        # left write_ticks() writing the real live_ticks.json in the repo - the k1/k3 keys in the served file came
        # from this test's own feed. A test that writes a published file is writing data into the repository.
        self._ticks = L.TICKS
        L.TICKS = os.path.join(self.d, 'live_ticks.json')
        feed = {'matches': [
            {'match_key': 'k1', 'ys_match_id': '77', 'date': '2026-12-01', 'kickoff_utc': '2026-12-01T10:00:00Z', 'home_name_ar': 'A', 'away_name_ar': 'B', 'competition': 'C', 'pairs': [{'channel': 'ch', 'commentator': 'cm'}]},
            {'match_key': 'k2', 'ys_match_id': '78', 'date': '2026-12-01', 'kickoff_utc': '2026-12-05T10:00:00Z', 'home_name_ar': 'X', 'away_name_ar': 'Y', 'competition': 'C', 'pairs': []}]}
        json.dump(feed, open(os.path.join(self.d, 'match_channels.json'), 'w'))
        json.dump({'source': 'YSscores', 'generated_at': 'old', 'rows': [{'id': '1', 'referee': 'keep'}]}, open(os.path.join(self.d, 'ys_cards.json'), 'w'))

    def tearDown(self):
        L.TICKS = self._ticks
        shutil.rmtree(self.d)

    def test_fetch_fills_live_and_cards_and_respects_window(self):
        calls = []
        def fetch(u):
            calls.append(u); return LIST if '/fixtures' in u else PAGE
        r = L.run(NOW, 40, 0, False, fetch=fetch, sleep=lambda s: None)
        self.assertEqual(r['window'], 1); self.assertEqual(r['fetched'], 1)
        self.assertEqual(len(calls), 2)   # one list page + one match page; the Dec 5 match is outside 24 h
        live = json.load(open(os.path.join(self.d, 'match_live.json')))
        row = live['rows'][0]
        self.assertEqual((row['status'], row['score_home'], row['score_away']), ('live', 1, 0))
        self.assertEqual(row['match_key'], 'k1')
        cards = json.load(open(os.path.join(self.d, 'ys_cards.json')))
        self.assertEqual(len(cards['rows']), 2)
        self.assertEqual(cards['rows'][0]['referee'], 'keep')
        self.assertEqual(cards['rows'][1]['referee'], '\u062d\u0643\u0645 \u0645\u062b\u0627\u0644')

    def test_stops_on_429_and_keeps_partial(self):
        def fetch(u):
            if '/fixtures' in u: return LIST
            raise L.Stop('429 ' + u)
        r = L.run(NOW, 40, 0, False, fetch=fetch, sleep=lambda s: None)
        self.assertTrue(r['stopped'].startswith('429')); self.assertEqual(r['fetched'], 0)
        self.assertEqual(len(json.load(open(os.path.join(self.d, 'match_live.json')))['rows']), 1)

    def test_page_cap(self):
        feed = json.load(open(os.path.join(self.d, 'match_channels.json')))
        feed['matches'].append(dict(feed['matches'][0], ys_match_id='79', match_key='k3'))
        json.dump(feed, open(os.path.join(self.d, 'match_channels.json'), 'w'))
        calls = []
        L.run(NOW, 2, 0, False, fetch=lambda u: (calls.append(u), LIST if '/fixtures' in u else PAGE)[1], sleep=lambda s: None)
        self.assertLessEqual(len(calls), 2)



class RowKeyShape(unittest.TestCase):
    """The hourly rebuild must not put a name key back on a row whose ids it already carries.

    Owner 2026-12-07: live_job copies match_channels' key, and match_channels is name-keyed, so every hourly rebuild
    wiped the re-key that live_from_lane had just applied. That is why a base from 10:18:49Z still keyed 284 of 285
    rows on club names while 262 of them carried a non-null ys_match_id."""

    def feed_row(self, **kw):
        m = {'match_key': '2026-12-07|18:15|al-hilal|al-nassr', 'date': '2026-12-07',
             'kickoff_utc': '2026-12-07T18:15:00Z', 'canon': None, 'ys_match_id': None,
             'home_name_ar': 'الهلال', 'away_name_ar': 'النصر', 'pairs': []}
        m.update(kw)
        return m

    def test_a_feed_row_with_ids_is_keyed_on_them(self):
        row = L.row_from_feed(self.feed_row(canon='2026-12-07T18:15:00Z|ys:101614|ys:102145', ys_match_id='999'))
        self.assertEqual(row['match_key'], '2026-12-07|18:15|ys:101614|ys:102145')
        self.assertEqual(row['match_key_shape'], 'ys')

    def test_a_feed_row_without_ids_keeps_the_feed_key(self):
        row = L.row_from_feed(self.feed_row())
        self.assertEqual(row['match_key'], '2026-12-07|18:15|al-hilal|al-nassr')
        self.assertEqual(row['match_key_shape'], 'name')

if __name__ == '__main__':
    unittest.main()
