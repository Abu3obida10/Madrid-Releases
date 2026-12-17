"""A released row leaves data/quarantine.json only when its own fixture is past the guard's window, and it is
written to data/quarantine_history.json first.

Owner 2026-12-17 (parent 22:50 Cairo): "نضّف الـreleased - بس الصف يخرج بس لما مباراته تعدّي نافذة الحارس بنفس
قياسه، ويتكتب في data/quarantine_history.json (هو + وقت الخروج + السبب) قبل ما يخرج. الرقم اللي بيقفل: cleared فيه
0 صف عمره أكبر من النافذة، وhistory فيه كل اللي خرج."

The window is the guard's own number, read from the same place the guard reads it (`live_window.read_max_kick_min`),
plus a margin, because the guard measures its window a few seconds later and a row pruned on the exact edge would be
refused by a guard that read a slightly larger one.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_content_not_lost as G  # noqa: E402


def load_quarantine():
    spec = importlib.util.spec_from_file_location(
        'qcr_prune', os.path.join(ROOT, 'scripts', 'quarantine_centre_rows.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


Q = load_quarantine()

NOW = '2026-12-17T20:42:00Z'
WINDOW = 210
OLD = '2026-12-04|12:40|ys:1699505|ys:1523706'      # 13 days old: may leave
LIVE = '2026-12-17|17:30|ys:2529|ys:150414'         # 192 min old: still inside the window
FUTURE = '2026-12-20|19:00|ys:101628|ys:102106'     # not started


def good_row(key):
    return {'match_key': key, 'channel_ar': 'ثمانية 1', 'status': 'finished'}


def released(key):
    return {'match_key': key, 'field': 'channel_ar', 'value': 'ثمانية', 'filled_from': 'match_channels',
            'writer': None, 'state': 'released', 'released_at': '2026-12-17T20:00:00Z',
            'released_because': Q.RELEASED_BECAUSE}


def run(window_min=WINDOW):
    doc = {'matches': [good_row(OLD), good_row(LIVE), good_row(FUTURE)]}
    old = {'rows': [], 'cleared': [released(OLD), released(LIVE), released(FUTURE)]}
    return Q.quarantine(doc, None, {'channels': []}, set(), old, Q._parse(NOW), window_min=window_min,
                        window_source='debug')


class AReleasedRowLeavesOnlyPastTheWindow(unittest.TestCase):
    def test_the_old_row_leaves_and_the_live_one_stays(self):
        _doc, state = run()
        keys = [c['match_key'] for c in state['cleared']]
        self.assertEqual(keys, [LIVE, FUTURE])
        self.assertEqual([p['match_key'] for p in state['pruned']], [OLD])

    def test_no_row_left_in_cleared_is_older_than_the_window(self):
        _doc, state = run()
        for c in state['cleared']:
            age = Q._age_min(c['match_key'], Q._parse(NOW))
            self.assertTrue(age is None or age < WINDOW + Q.PRUNE_MARGIN_MIN,
                            '%s is %s min old and still in cleared' % (c['match_key'], age))

    def test_the_row_that_left_carries_when_and_why(self):
        _doc, state = run()
        p = state['pruned'][0]
        self.assertEqual(p['pruned_at'], NOW)
        self.assertIn('past the guard', p['pruned_because'])
        self.assertEqual(p['window_min'], WINDOW)
        self.assertEqual(p['released_at'], '2026-12-17T20:00:00Z', 'the release it left from is still recorded')

    def test_the_file_carries_the_age_of_the_oldest_row_it_kept(self):
        # Owner 2026-12-17 (parent 23:39 Cairo): a number a reader takes from the file, not one they recompute by
        # the clock - the age of the oldest row still in `cleared`, measured when the file was written.
        _doc, state = run()
        self.assertEqual(state['cleared_max_age_min'], 192, 'LIVE is the oldest row kept: 20:42 minus 17:30')
        self.assertEqual(state['cleared_max_age_key'], LIVE)

    def test_an_empty_cleared_list_says_none_rather_than_zero(self):
        _doc, state = Q.quarantine({'matches': [good_row(FUTURE)]}, None, {'channels': []}, set(),
                                   {'rows': [], 'cleared': [released(FUTURE)]}, Q._parse(NOW), window_min=WINDOW)
        self.assertEqual(state['cleared_max_age_key'], FUTURE)
        self.assertLess(state['cleared_max_age_min'], 0, 'a future fixture has a negative age, and it is written as it is')

    def test_without_a_window_nothing_leaves(self):
        _doc, state = run(window_min=None)
        self.assertEqual(state['pruned'], [])
        self.assertEqual(len(state['cleared']), 3)

    def test_the_guard_allows_the_row_that_left_because_the_window_allows_it(self):
        """The removal has to be one the guard's own rule permits - not one a `removed:` line talks it into."""
        base = {'schema': 1, 'rows': [], 'cleared': [released(OLD), released(LIVE), released(FUTURE)]}
        _doc, state = run()
        state.pop('pruned', None)
        res = G.compare('data/quarantine.json', json.dumps(base), json.dumps(state))
        self.assertEqual(res['missing'], ['match_key=%s' % OLD], 'the guard names the row it would lose')
        gone, still = G.window_scoped_left([OLD], {OLD: released(OLD)}, NOW, WINDOW)
        self.assertEqual(gone, [OLD])
        self.assertEqual(still, [], 'nothing the guard refuses is left behind')

    def test_a_row_inside_the_margin_is_not_pruned(self):
        """201 minutes with a 30 minute margin is still inside: the guard measures a few seconds later."""
        key = '2026-12-17|17:20|ys:1|ys:2'   # 202 minutes before NOW
        doc = {'matches': [good_row(key)]}
        old = {'rows': [], 'cleared': [released(key)]}
        _doc, state = Q.quarantine(doc, None, {'channels': []}, set(), old, Q._parse(NOW), window_min=WINDOW)
        self.assertEqual([c['match_key'] for c in state['cleared']], [key])
        self.assertEqual(state['pruned'], [])


class ARowClearedAgainThisRunIsStillAnOldRow(unittest.TestCase):
    """The owner's number is flat: `cleared` carries 0 rows older than the window, whatever their state.

    A row the build clears again on this run is still a fixture that is long over. Keeping it in `cleared` is what
    left 10 rows from 2026-12-04 in the file while the window said none of them belonged there, and the served row
    still carries `channel_name_unresolved`, so the clear is not lost by not repeating it.
    """

    def test_an_old_row_cleared_this_run_is_pruned_and_counted(self):
        # a Latin channel name is the clear that repeats every run: the field is emptied and the name kept beside it
        key = '2026-12-04|12:40|ys:1699505|ys:1523706'
        doc = {'matches': [{'match_key': key, 'status': 'live', 'channel_ar': 'beIN Xtra 7',
                            'channel_provenance': 'satellite'}]}
        _doc, state = Q.quarantine(doc, None, {'matches': []}, set(), None, Q._parse(NOW), window_min=WINDOW)
        self.assertEqual(state['cleared'], [], 'an old row may not sit in cleared')
        self.assertEqual(state['cleared_this_run'], 1, 'the run still did the work, and says so')
        self.assertEqual([p['match_key'] for p in state['pruned']], [key])
        self.assertEqual(state['pruned'][0]['state'], 'cleared_this_run')


class TheHistoryKeepsEveryRowThatLeft(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'quarantine_history.json')
        self._old = Q.HISTORY
        Q.HISTORY = self.path

    def tearDown(self):
        Q.HISTORY = self._old

    def test_the_row_is_written_before_it_is_gone_and_a_second_run_does_not_duplicate_it(self):
        _doc, state = run()
        pruned = state['pruned']
        self.assertEqual(1, Q.write_history(pruned))
        doc = json.load(open(self.path, encoding='utf-8'))
        self.assertEqual([OLD], [r['match_key'] for r in doc['rows']])
        self.assertEqual(1, doc['rows_left'])
        self.assertEqual(0, Q.write_history(pruned), 'the same row twice is a duplicate, not a record')
        self.assertEqual(1, json.load(open(self.path, encoding='utf-8'))['rows_left'])

    def test_the_file_says_when_and_why(self):
        _doc, state = run()
        Q.write_history(state['pruned'])
        row = json.load(open(self.path, encoding='utf-8'))['rows'][0]
        self.assertEqual(row['pruned_at'], NOW)
        self.assertIn('window', row['pruned_because'])

    def test_nothing_to_write_leaves_no_file(self):
        self.assertEqual(0, Q.write_history([]))
        self.assertFalse(os.path.exists(self.path))


if __name__ == '__main__':
    unittest.main()
