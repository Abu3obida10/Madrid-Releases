import shutil
"""The qualifier is written once on the rows match_live publishes, carried rows included.

Measured 2026-12-10 on the published files: 8 of 379 rows in match_live.json and the same 8 in match_stats.json
said الأهلي السعودي السعودي while match_center.json and match_channels.json said الأهلي السعودي for the same
fixture. The feed prints the qualified name and team_display_names decides the qualifier for the same id, so this
lane appended a second one. The number this test holds is 0 doubled names in what the run publishes, and the one
pair that would fold is the feed row below.
"""
import datetime as dt, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import live_job as L

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)
PAGE = '<html></html>'
LIST = '<a href="https://www.ysscores.com/ar/match/2530/x" class="c" home_name="A" away_name="B">x</a>'

DOUBLED = ['الأهلي السعودي السعودي', 'الفيصلي الأردني الأردني', 'النجمة السعودي السعودي',
           'النصر الإماراتي الإماراتي', 'الوحدة الإماراتي الإماراتي', 'الشباب العُماني العُماني',
           'الجيش العراقي العراقي', 'الحسين العراقي العراقي']
ONCE = ['الأهلي السعودي', 'الفيصلي الأردني', 'النجمة السعودي', 'النصر الإماراتي',
        'الوحدة الإماراتي', 'الشباب العُماني', 'الجيش العراقي', 'الحسين العراقي']


class Repair(unittest.TestCase):
    def test_the_eight_published_names_lose_one_qualifier(self):
        self.assertEqual([L.repair_doubled_qualifier(n) for n in DOUBLED], ONCE)

    def test_a_name_that_is_already_single_is_left_alone(self):
        for n in ONCE + ['شباب الأهلي', 'الأهلي', 'القاسم', 'شباب الأهلي دبي', '']:
            self.assertEqual(L.repair_doubled_qualifier(n), n)


class Published(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self._root, self._ticks = L.ROOT, L.TICKS
        L.ROOT = self.d
        L.TICKS = os.path.join(self.d, 'live_ticks.json')
        self.feed = {'matches': [
            {'match_key': 'k1', 'ys_match_id': '2530', 'date': '2026-12-09',
             'kickoff_utc': '2026-12-09T11:00:00Z', 'home_name_ar': 'الأهلي السعودي السعودي',
             'away_name_ar': 'شباب الأهلي', 'competition': 'C', 'pairs': []}]}
        json.dump(self.feed, open(os.path.join(self.d, 'match_channels.json'), 'w'))
        json.dump({'source': 'YSscores', 'generated_at': 'old', 'rows': []},
                  open(os.path.join(self.d, 'ys_cards.json'), 'w'))

    def tearDown(self):
        L.ROOT, L.TICKS = self._root, self._ticks
        shutil.rmtree(self.d)

    def _fetch(self, u):
        return LIST if '/fixtures' in u else PAGE

    def test_a_read_row_is_published_with_one_qualifier(self):
        L.run(NOW, 40, 0, False, fetch=self._fetch, sleep=lambda s: None)
        live = json.load(open(os.path.join(self.d, 'match_live.json')))
        row = [x for x in live['rows'] if x.get('ys_match_id') == '2530'][0]
        self.assertEqual(row['home_ar'], 'الأهلي السعودي')
        self.assertEqual(row['away_ar'], 'شباب الأهلي')
        self.assertEqual(live['team_names_doubled_repaired'], 1)
        self.assertEqual(len(live['rows']), 1)

    def test_a_carried_row_is_published_with_one_qualifier(self):
        # a row outside this run's window is carried from the published file: it is still published by this run
        carried = {'match_key': '2026-12-01|10:00|ys:1|ys:2', 'ys_match_id': '1', 'kickoff_utc': '2026-12-01T10:00:00Z',
                   'date': '2026-12-01', 'home_ar': 'الجيش العراقي العراقي', 'away_ar': 'المصافي',
                   'status': 'finished', 'minute': None}
        json.dump({'updated': '2026-12-09T10:00:00Z', 'rows': [carried]},
                  open(os.path.join(self.d, 'match_live.json'), 'w'))
        L.run(NOW, 40, 0, False, fetch=self._fetch, sleep=lambda s: None, merge_published=True)
        live = json.load(open(os.path.join(self.d, 'match_live.json')))
        row = [x for x in live['rows'] if x.get('match_key') == carried['match_key']][0]
        self.assertEqual(row['home_ar'], 'الجيش العراقي')

    def test_the_hidden_cards_file_is_not_touched_at_all(self):
        # 2026-12-13 (parent 20:42Z): this repair ran inside the ys_cards.json block. That file has no reader in the
        # app and the worker hides it, so the writer is gone - and with it this repair. The file a run finds is the
        # file it leaves, doubled name included: repairing a file nobody reads is work with no reader either.
        json.dump({'source': 'YSscores', 'generated_at': 'old', 'rows': [
            {'id': '2530', 'home': 'الأهلي السعودي السعودي', 'away': 'شباب الأهلي', 'referee': None, 'stadium': None}]},
            open(os.path.join(self.d, 'ys_cards.json'), 'w'))
        before = open(os.path.join(self.d, 'ys_cards.json'), 'rb').read()
        L.run(NOW, 40, 0, False, fetch=self._fetch, sleep=lambda s: None)
        self.assertEqual(before, open(os.path.join(self.d, 'ys_cards.json'), 'rb').read())

    def test_no_published_name_carries_a_doubled_word(self):
        L.run(NOW, 40, 0, False, fetch=self._fetch, sleep=lambda s: None)
        live = json.load(open(os.path.join(self.d, 'match_live.json')))
        bad = [r[k] for r in live['rows'] for k in ('home_ar', 'away_ar')
               if r.get(k) and len(r[k].split()) > 1
               and any(r[k].split()[i] == r[k].split()[i + 1] for i in range(len(r[k].split()) - 1))]
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
