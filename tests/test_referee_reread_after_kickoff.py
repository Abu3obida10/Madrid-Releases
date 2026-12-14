"""A page read before the whistle could not have named this fixture's referee.

The ysscores match page states the referee for a fixture that has been played, and for many competitions
only from the day of the match. The lane's selection used to treat a row that already carried a channel
as settled, so a page read the day before kickoff was never opened again and its silence about the
referee was published as if the page had been asked after the match. These tests pin the second read:
one per fixture, only after kickoff, and the row records that it happened.

No network, no published files: every case builds a temp tree and points the lane's paths at it.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import ys_channel_layer as yl  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
KICKED = (NOW - dt.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')     # an hour ago
LATER = (NOW + dt.timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M:%SZ')      # not played yet
BEFORE = (NOW - dt.timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%SZ')     # read before that kickoff
AFTER = (NOW - dt.timedelta(minutes=20)).strftime('%Y-%m-%dT%H:%M:%SZ')   # read after it

PAGE_WITH_REFEREE = (
    '<div class="match-info-item"><div class="title">الحكم</div>'
    '<div class="content">محمد الحكيم</div></div>'
)
PAGE_WITHOUT_REFEREE = ('<div class="match-info-item"><div class="title">ملعب المباراة</div>'
                        '<div class="content">ملعب</div></div>')


def prev_row(**kw):
    row = {'match_key': '2026-12-10|17:45|ys:1957|ys:9826', 'kickoff_utc': KICKED,
           'fetched_at': BEFORE, 'channel': 'بي إن سبورت 1', 'referee': None}
    row.update(kw)
    return row


class ReadAfterKickoff(unittest.TestCase):
    def test_a_read_at_the_kickoff_minute_counts_as_after(self):
        self.assertTrue(yl.read_after_kickoff(prev_row(fetched_at=KICKED)))

    def test_a_read_before_the_kickoff_does_not(self):
        self.assertFalse(yl.read_after_kickoff(prev_row(fetched_at=BEFORE)))

    def test_no_kickoff_means_no_answer(self):
        self.assertFalse(yl.read_after_kickoff(prev_row(kickoff_utc=None, fetched_at=AFTER)))

    def test_an_unreadable_stamp_is_not_a_read(self):
        self.assertFalse(yl.read_after_kickoff(prev_row(fetched_at='not a time')))


class RefereeRereadDue(unittest.TestCase):
    def test_a_pre_kickoff_read_that_named_no_referee_is_due_after_the_whistle(self):
        self.assertTrue(yl.referee_reread_due({}, prev_row(), NOW))

    def test_a_row_that_already_named_a_referee_is_not_due(self):
        self.assertFalse(yl.referee_reread_due({}, prev_row(referee='محمد الحكيم'), NOW))

    def test_a_read_after_kickoff_that_named_none_has_answered(self):
        self.assertFalse(yl.referee_reread_due({}, prev_row(fetched_at=AFTER), NOW))

    def test_the_second_read_is_recorded_so_it_is_not_paid_for_twice(self):
        self.assertFalse(yl.referee_reread_due(
            {}, prev_row(referee_read_after_kickoff_at=AFTER), NOW))

    def test_not_due_inside_the_settling_time_after_kickoff(self):
        t0 = dt.datetime.strptime(KICKED, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc) \
            + dt.timedelta(minutes=yl.REFEREE_AFTER_MIN - 1)
        self.assertFalse(yl.referee_reread_due({}, prev_row(), t0))

    def test_due_once_the_settling_time_has_passed(self):
        t0 = dt.datetime.strptime(KICKED, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc) \
            + dt.timedelta(minutes=yl.REFEREE_AFTER_MIN)
        self.assertTrue(yl.referee_reread_due({}, prev_row(), t0))

    def test_not_due_after_the_window_closes(self):
        t0 = dt.datetime.strptime(KICKED, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc) \
            + dt.timedelta(hours=yl.REFEREE_WINDOW_H + 1)
        self.assertFalse(yl.referee_reread_due({}, prev_row(), t0))

    def test_a_row_never_read_is_not_a_reread(self):
        self.assertFalse(yl.referee_reread_due({}, None, NOW))


class TheRowThatComesBack(unittest.TestCase):
    """The selection and the record, on a temp tree with the source replaced."""

    KEY = '2026-12-10|17:45|ys:1957|ys:9826'

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self._paths = (yl.CHANNELS, yl.LAYER, yl.ADDITIONS, yl.FETCH_STATE, yl.FETCH_LOG)
        yl.CHANNELS = os.path.join(self.root, 'match_channels.json')
        yl.LAYER = os.path.join(self.root, 'channel_ys_layer.json')
        yl.ADDITIONS = os.path.join(self.root, 'no_additions.json')
        yl.FETCH_STATE = os.path.join(self.root, 'pipeline', 'ys_fetch_state.json')
        yl.FETCH_LOG = os.path.join(self.root, 'pipeline', 'ys_fetch_log.json')
        os.makedirs(os.path.join(self.root, 'pipeline'), exist_ok=True)
        self.pub = {'matches': [{'match_key': self.KEY, 'kickoff_utc': KICKED,
                                 'home': 'ليفربول', 'away': 'مانشستر سيتي',
                                 'home_name_ar': 'ليفربول', 'away_name_ar': 'مانشستر سيتي',
                                 'competition': 'الدوري الإنجليزي',
                                 'pairs': [{'channel': 'بي إن سبورت 1'}]}]}
        self.layer = {'schema': 1, 'matches': [{'match_key': self.KEY, 'ys_match_id': '6112340',
                                                'url': 'https://www.ysscores.com/ar/match/6112340/x',
                                                'home': 'ليفربول', 'away': 'مانشستر سيتي',
                                                'competition': 'الدوري الإنجليزي',
                                                'kickoff_utc': KICKED,
                                                'fetched_at': BEFORE, 'source': 'ysscores',
                                                'match_score': 2.0, 'home_away_swapped': False,
                                                'channel': 'بي إن سبورت 1',
                                                'channel_state': 'listed'}]}
        self._write_tree()
        self._old = (yl.get, yl.ys_index, yl.followed_keys)
        yl.followed_keys = lambda: set()
        yl.ys_index = lambda need_tomorrow=True, gap=None: {'6112340': ('ليفربول', 'مانشستر سيتي')}
        self.reads = []

    def tearDown(self):
        yl.get, yl.ys_index, yl.followed_keys = self._old
        yl.CHANNELS, yl.LAYER, yl.ADDITIONS, yl.FETCH_STATE, yl.FETCH_LOG = self._paths

    def _write_tree(self):
        for path, doc in ((yl.CHANNELS, self.pub), (yl.LAYER, self.layer)):
            with open(path, 'w', encoding='utf8') as f:
                json.dump(doc, f, ensure_ascii=False)

    def _page(self, html):
        def get(url):
            self.reads.append(url)
            return html
        yl.get = get

    def _rows(self):
        with open(yl.LAYER, encoding='utf8') as f:
            return {r['match_key']: r for r in json.load(f)['matches']}

    def test_a_page_that_names_the_referee_after_kickoff_puts_it_on_the_row(self):
        self._page(PAGE_WITH_REFEREE)
        yl.fetch({'--max-pages': '1', '--gap': '0'})
        row = self._rows()[self.KEY]
        self.assertEqual(len(self.reads), 1, 'the page read before kickoff was not opened again')
        self.assertEqual(row.get('referee'), 'محمد الحكيم')
        self.assertNotIn('referee_read_after_kickoff_at', row)

    def test_a_page_that_still_names_none_says_so_once(self):
        self._page(PAGE_WITHOUT_REFEREE)
        yl.fetch({'--max-pages': '1', '--gap': '0'})
        row = self._rows()[self.KEY]
        self.assertNotIn('referee', row)
        self.assertEqual(row.get('referee_read_after_kickoff_at'), row['fetched_at'])
        yl.fetch({'--max-pages': '1', '--gap': '0'})
        self.assertEqual(len(self.reads), 1, 'the question was asked again after the page had answered')

    def test_a_fixture_that_has_not_kicked_off_is_not_reread_for_the_referee(self):
        self.pub['matches'][0]['kickoff_utc'] = LATER
        self.layer['matches'][0]['kickoff_utc'] = LATER
        self._write_tree()
        self._page(PAGE_WITH_REFEREE)
        yl.fetch({'--max-pages': '1', '--gap': '0'})
        self.assertEqual(self.reads, [])


if __name__ == '__main__':
    unittest.main()
