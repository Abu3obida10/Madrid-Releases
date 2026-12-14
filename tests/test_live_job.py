import shutil
import datetime as dt, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import live_job as L
import write_attempt as wt  # noqa: E402  the job records its attempt through this module

# the attempt record for a run belongs in a throwaway directory here, not in the repo's health/write_attempts/
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
import atexit  # noqa: E402
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)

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
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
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

    def test_fetch_fills_live_and_leaves_the_hidden_cards_file_alone(self):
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
        # 2026-12-13 (parent 20:42Z): this run used to fill ys_cards.json - a file with a writer and no reader in the
        # app, which the worker hides by decision. The writer is gone, so the file the setUp still plants is left
        # exactly as it was found: this pins the removal, not the old fill.
        cards = json.load(open(os.path.join(self.d, 'ys_cards.json')))
        self.assertEqual(len(cards['rows']), 1)
        self.assertEqual(cards['rows'][0]['referee'], 'keep')
        self.assertEqual(cards['generated_at'], 'old')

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



    def test_a_run_that_reads_stamps_the_read_clock(self):
        """Pipeline parent 2026-12-11: the fallback republished match_live.json with no read clock, so a lane that
        was reading looked exactly like a lane that had stopped. Measured on the served file: the worker's last
        read was 22:58:36Z while the mirror published at 01:58 and 02:31, and neither publication could say it had
        read anything. A run that read the pages says when."""
        L.run(NOW, 40, 0, False, fetch=lambda u: (LIST if '/fixtures' in u else PAGE), sleep=lambda s: None)
        live = json.load(open(os.path.join(self.d, 'match_live.json')))
        self.assertEqual(live['last_read_utc'], '2026-12-01T11:00:00Z')
        later = NOW + dt.timedelta(minutes=30)
        L.run(later, 40, 0, False, fetch=lambda u: (LIST if '/fixtures' in u else PAGE), sleep=lambda s: None)
        again = json.load(open(os.path.join(self.d, 'match_live.json')))
        self.assertEqual(again['last_read_utc'], '2026-12-01T11:30:00Z')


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


class TicksHeader(unittest.TestCase):
    """2026-12-08 (owner): the header states the age of the content, not the age of the write.

    At 13:25Z the served live_ticks.json said generated_utc 13:25:04Z, served_at_utc the same instant, age_s 0 and
    lane_state live over a matches map byte-identical to the 11:07:23Z document, because generated_utc was set to the
    run's own instant on every publish. A file that grades itself fresh is the defect: the app reads generated_utc
    and tells the user the score is current.
    """

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self._ticks = L.TICKS
        L.TICKS = os.path.join(self.d, 'live_ticks.json')
        self.prev = {'schema': 1, 'build': 'v109', 'generated_utc': '2026-12-08T11:07:23.173Z',
                     'served_at_utc': '2026-12-08T11:07:23.704Z', 'last_poll_utc': '2026-12-08T11:07:23.173Z',
                     'age_s': 1, 'paused': False,
                     'matches': {'2026-12-08|11:00|ys:1|ys:2': {'status': 'FT', 'home_goals': 1, 'away_goals': 0}}}
        L.dump(L.TICKS, self.prev)

    def tearDown(self):
        L.TICKS = self._ticks
        shutil.rmtree(self.d, ignore_errors=True)

    def test_no_rows_carries_the_build_stamp_and_reports_the_real_age(self):
        L.write_ticks([], dt.datetime(2026, 12, 8, 13, 25, 4, tzinfo=dt.timezone.utc))
        doc = L.load(L.TICKS)
        self.assertEqual(doc['generated_utc'], '2026-12-08T11:07:23.173Z')
        self.assertEqual(doc['served_at_utc'], '2026-12-08T13:25:04.000Z')
        self.assertEqual(doc['age_s'], 8260)
        self.assertEqual(doc['lane_state'], 'stale')
        # A run with no rows carries the published map: no row is added, dropped or re-valued. The one field that
        # does move is the per-row read age, and it is None here because this row carries no read clock at all -
        # a row written before the clock existed has no age to report, and None says that where 0 would lie.
        # 2026-12-13 (parent): this run computes two fields on every carried row - the read age and the state that
        # says which kind of unknown the age is. Both are this writer's, neither is content the published map owns,
        # so both are excluded from the comparison and then pinned below. Excluding the new one alone would have
        # left the test passing on a file that already carried it and failing on one that did not, which is a test
        # about the fixture rather than about the writer.
        carried = {k: {f: v for f, v in row.items() if f not in ('score_read_age_s', 'score_read_state')}
                   for k, row in doc['matches'].items()}
        self.assertEqual(carried, self.prev['matches'])
        for row in doc['matches'].values():
            self.assertIsNone(row['score_read_age_s'])
            self.assertEqual(row['score_read_state'], 'never_read')

    def test_a_row_this_run_changed_moves_the_stamp(self):
        L.write_ticks([{'canon': '2026-12-08|11:00|ys:1|ys:2', 'status': 'live', 'minute': '45',
                        'score_home': 2, 'score_away': 0}],
                      dt.datetime(2026, 12, 8, 13, 25, 4, tzinfo=dt.timezone.utc))
        doc = L.load(L.TICKS)
        self.assertEqual(doc['generated_utc'], '2026-12-08T13:25:04.000Z')
        self.assertEqual(doc['age_s'], 0)
        self.assertEqual(doc['lane_state'], 'live')

    def test_an_idle_merge_leaves_the_stamp_alone_and_goes_stale(self):
        rows = [{'canon': '2026-12-08|11:00|ys:1|ys:2', 'status': 'finished',
                 'score_home': 1, 'score_away': 0}]
        L.write_ticks(rows, dt.datetime(2026, 12, 8, 13, 25, 4, tzinfo=dt.timezone.utc))
        first = L.load(L.TICKS)['generated_utc']
        L.write_ticks(rows, dt.datetime(2026, 12, 8, 13, 31, 4, tzinfo=dt.timezone.utc))
        doc = L.load(L.TICKS)
        self.assertEqual(doc['generated_utc'], first)
        self.assertEqual(doc['age_s'], 360)
        self.assertEqual(doc['lane_state'], 'stale')

    def test_the_read_error_is_recorded_and_cleared_by_a_read(self):
        L.write_ticks([], dt.datetime(2026, 12, 8, 13, 25, 4, tzinfo=dt.timezone.utc),
                      read_error='worker lane unreadable: HTTP Error 429')
        self.assertEqual(L.load(L.TICKS)['last_read_error'], 'worker lane unreadable: HTTP Error 429')
        L.write_ticks([], dt.datetime(2026, 12, 8, 13, 25, 34, tzinfo=dt.timezone.utc))
        self.assertEqual(L.load(L.TICKS)['last_read_error'], 'worker lane unreadable: HTTP Error 429')
        L.write_ticks([{'canon': '2026-12-08|11:00|ys:1|ys:2', 'status': 'live', 'minute': '46',
                        'score_home': 2, 'score_away': 0}],
                      dt.datetime(2026, 12, 8, 13, 26, 4, tzinfo=dt.timezone.utc), read_error='stale text')
        self.assertIsNone(L.load(L.TICKS)['last_read_error'])

    def test_a_row_whose_canon_is_the_iso_form_still_lands_in_the_map(self):
        """2026-12-08 (owner): canon is ISO since 4e77ac2c, TICK_KEY wants the tick form.

        Taking canon first skipped every row, so the fallback wrote a tick map with no keys in it and the header
        moved over a body that could not change. The tick form is chosen from whichever field carries it.
        """
        L.write_ticks([{'canon': '2026-12-08T15:00:00Z|ys:101747|ys:205190',
                        'match_key': '2026-12-08|15:00|ys:101747|ys:205190',
                        'status': 'not_started'}],
                      dt.datetime(2026, 12, 8, 13, 40, 4, tzinfo=dt.timezone.utc))
        doc = L.load(L.TICKS)
        self.assertIn('2026-12-08|15:00|ys:101747|ys:205190', doc['matches'])
        self.assertEqual(doc['matches']['2026-12-08|15:00|ys:101747|ys:205190']['status'], 'NS')
        self.assertEqual(doc['lane_state'], 'live')

    def test_a_row_with_no_tick_shaped_key_is_skipped(self):
        L.write_ticks([{'canon': '2026-12-08T15:00:00Z|ys:1|ys:2'}],
                      dt.datetime(2026, 12, 8, 13, 40, 4, tzinfo=dt.timezone.utc))
        self.assertEqual(sorted(L.load(L.TICKS)['matches']), ['2026-12-08|11:00|ys:1|ys:2'])


ANCHOR = ('<a href="https://www.ysscores.com/ar/match/5996772/T-vs-W" home_name="T" away_name="W" '
          'match_id="5996772" home_link="https://www.ysscores.com/ar/team/101747/T" '
          'away_link="https://www.ysscores.com/ar/team/205190/W">x</a>')
PAGE_PAIR = ('<script type="application/ld+json">{"startDate":"2026-12-01T10:00:00+00:00"}</script>'
             '<b id="home-score-5996772" class="x">1</b><b id="away-score-5996772">0</b>'
             '<span id="between-time-5996772" class="t">45</span>')


class TeamPairKey(unittest.TestCase):
    """2026-12-08 (owner): a row keyed on the two TEAM ids is read through the pair the fixtures page prints.

    Talaea El Gaish v Wadi Degla is published as 2026-12-08|15:00|ys:101747|ys:205190, where 101747 is the team id;
    the ys match id is 5996772. urls.get('101747') found nothing, so the page was never read and the tick row sat at
    NS with read_at_utc null. 35 of today's 354 published rows carry a team id in ys_match_id, none with a url.
    """

    def setUp(self):
        self.d = tempfile.mkdtemp(); L.ROOT = self.d
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self._ticks = L.TICKS
        L.TICKS = os.path.join(self.d, 'live_ticks.json')
        feed = {'matches': [{'match_key': '2026-12-01|10:00|ys:101747|ys:205190', 'ys_match_id': '101747',
                             'date': '2026-12-01', 'kickoff_utc': '2026-12-01T10:00:00Z',
                             'home_name_ar': 'T', 'away_name_ar': 'W', 'competition': 'C', 'pairs': []}]}
        json.dump(feed, open(os.path.join(self.d, 'match_channels.json'), 'w'))
        json.dump({'source': 'YSscores', 'generated_at': 'old', 'rows': []},
                  open(os.path.join(self.d, 'ys_cards.json'), 'w'))

    def tearDown(self):
        L.TICKS = self._ticks
        shutil.rmtree(self.d)

    def test_the_pair_map_and_the_match_id_helpers(self):
        self.assertEqual(L.list_page_pairs(ANCHOR), {('101747', '205190'):
                         'https://www.ysscores.com/ar/match/5996772/T-vs-W'})
        self.assertEqual(L.ys_pair({'match_key': '2026-12-01|10:00|ys:101747|ys:205190'}), ('101747', '205190'))
        self.assertIsNone(L.ys_pair({'match_key': 'k1'}))
        self.assertEqual(L.match_id_of('https://www.ysscores.com/ar/match/5996772/T-vs-W', '101747'), '5996772')
        self.assertEqual(L.match_id_of(None, '101747'), '101747')

    def test_a_row_keyed_on_team_ids_is_read_and_scored(self):
        calls = []
        def fetch(u):
            calls.append(u); return ANCHOR if '/fixtures' in u else PAGE_PAIR
        r = L.run(NOW, 40, 0, False, fetch=fetch, sleep=lambda s: None)
        self.assertEqual(r['fetched'], 1)
        self.assertEqual(len(calls), 2)
        live = json.load(open(os.path.join(self.d, 'match_live.json')))
        row = live['rows'][0]
        self.assertEqual((row['status'], row['score_home'], row['score_away']), ('live', 1, 0))
        self.assertTrue(row['read_at_utc'])
        self.assertIn('/match/5996772/', row['source_url'])
        ticks = json.load(open(os.path.join(self.d, 'live_ticks.json')))
        e = ticks['matches']['2026-12-01|10:00|ys:101747|ys:205190']
        self.assertEqual((e['status'], e['home_goals'], e['away_goals']), ('LIVE', 1, 0))


FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def saved(name):
    with open(os.path.join(FIXTURES, name), encoding='utf-8') as f:
        return f.read()


class SavedPages(unittest.TestCase):
    """Owner 2026-12-08 (parent): one saved page per state, read from the repo, so the reader cannot go blind again.

    The pages under tests/fixtures/ys_match_* are the real pages as served on 2026-12-08: a finished match, a
    match live at 25 minutes, and one decided on penalties. They are saved because the defect was a shape the
    old reader had never seen: the finished page prints its score with no id, so `id="home-score-<mid>"` found
    nothing and the row kept saying not_started with no score.
    """

    def test_finished_page_prints_its_score_and_its_state(self):
        p = L.parse(saved('ys_match_18883390_finished.html'), '18883390')
        self.assertEqual((p['score_home'], p['score_away']), ('1', '0'))
        self.assertEqual(p['status_code'], '4')
        self.assertEqual(p['status_text'], '\u0627\u0646\u062a\u0647\u062a \u0627\u0644\u0645\u0628\u0627\u0631\u0627\u0629')
        self.assertEqual(L.status_of(p, L.parse_iso(p['start_utc']), dt.datetime(2026, 12, 8, 14, 30, tzinfo=dt.timezone.utc)), 'finished')

    def test_live_page_keeps_its_score_and_says_live(self):
        p = L.parse(saved('ys_match_77093782_live.html'), '77093782')
        self.assertEqual((p['score_home'], p['score_away']), ('0', '0'))
        self.assertEqual(p['status_code'], '1')
        self.assertEqual(L.status_of(p, L.parse_iso(p['start_utc']), dt.datetime(2026, 12, 8, 14, 30, tzinfo=dt.timezone.utc)), 'live')

    def test_shootout_keeps_the_penalties_apart_from_the_score(self):
        p = L.parse(saved('ys_match_6844532_shootout.html'), '6844532')
        self.assertEqual((p['score_home'], p['score_away']), ('2', '2'))
        self.assertEqual((p.get('pen_home'), p.get('pen_away')), ('5', '6'))
        self.assertEqual(L.status_of(p, L.parse_iso(p['start_utc']), dt.datetime(2026, 12, 8, 14, 30, tzinfo=dt.timezone.utc)), 'finished')

    def test_the_pages_own_code_carries_the_state_when_no_words_are_printed(self):
        for code, want in (('0', 'not_started'), ('14', 'postponed')):
            p = L.parse('<input id="match_status" hidden type="text" value="%s">' % code, '5781825')
            self.assertIsNone(p['score_home'])
            self.assertEqual(L.status_of(p, None, NOW), want)

    def test_a_score_is_not_a_status(self):
        p = L.parse('<div class="main-result"><b>2</b><span></span><b>1</b></div>', '9')
        self.assertEqual((p['score_home'], p['score_away']), ('2', '1'))
        start = dt.datetime(2026, 12, 1, 10, tzinfo=dt.timezone.utc)
        self.assertEqual(L.status_of(p, start, NOW), 'live')
        self.assertEqual(L.status_of(p, start, start + dt.timedelta(hours=4)), 'finished')

    def test_two_signals_that_disagree_write_no_score(self):
        h = ('<title>\u0646\u062a\u064a\u062c\u0629 \u0645\u0628\u0627\u0631\u0627\u0629 \u0623 \u0648 \u0628 3-1 | \u0628\u0637\u0648\u0644\u0629</title>'
             '<div class="main-result"><b>2</b><span>\u0627\u0646\u062a\u0647\u062a \u0627\u0644\u0645\u0628\u0627\u0631\u0627\u0629</span><b>1</b></div>')
        p = L.parse(h, '9')
        self.assertIsNone(p['score_home'])
        self.assertIsNone(p['score_away'])
        self.assertEqual(p['score_disagreement'], {'page': ['2', '1'], 'title': ['3', '1']})


class NullScoreRetry(unittest.TestCase):
    """Owner 2026-12-08 (parent): a live page with no score is read again before the row is marked.

    The 15:00Z Egyptian fixture was read live with no score at 15:05:51Z and the same page carried 0-0 three
    minutes later, so one read of a live match can miss what it is already showing.
    """

    LIVE = ('<script type="application/ld+json">{"startDate":"2026-12-01T10:00:00+00:00"}</script>'
            '<div class="main-result"><b>1</b><span>\u0627\u0644\u0634\u0648\u0637 \u0627\u0644\u0623\u0648\u0644</span><b>0</b></div>'
            '<input id="match_status" hidden type="text" value="1">')
    EMPTY = '<div class="main-result"><b>0</b></div>'

    def rows(self):
        return {'9': {'status': 'live', 'score_home': None,
                      'source_url': 'https://www.ysscores.com/ar/match/9/x'}}

    def test_a_late_score_is_picked_up_and_the_minute_stays_a_number(self):
        rows = self.rows()
        out = L.reread_null_scores(rows, lambda u: self.LIVE, lambda s: None, 0)
        self.assertEqual(out['filled'], 1)
        self.assertEqual((rows['9']['score_home'], rows['9']['score_away']), (1, 0))
        self.assertIsNone(rows['9']['minute'])
        self.assertEqual(rows['9']['minute_text'], '\u0627\u0644\u0634\u0648\u0637 \u0627\u0644\u0623\u0648\u0644')
        self.assertNotIn('score_null_after_retries', rows['9'])

    def test_a_score_that_never_arrives_is_marked(self):
        rows = self.rows()
        out = L.reread_null_scores(rows, lambda u: self.EMPTY, lambda s: None, 0)
        self.assertTrue(rows['9'].get('score_null_after_retries'))
        self.assertEqual(out['attempts'], 2)
        self.assertEqual(out['still_null'], 1)

    def test_offline_reads_nothing(self):
        rows = self.rows()

        def boom(_u):
            raise AssertionError('no fetch offline')

        out = L.reread_null_scores(rows, boom, lambda s: None, 0, offline=True)
        self.assertEqual(out['attempts'], 0)
        self.assertEqual(out['pages'], 0)
