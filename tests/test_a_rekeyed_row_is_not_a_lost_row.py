"""A row that changed its name is not a row that left.

2026-12-15 (parent 22:57 Cairo). `match_scorers` was refused on every run for 20 hours, and the row it was refused
over never left the file: `2026-12-20|16:00|ys:102049|ys:101745` had been keyed backwards since 2026-12-05, when
`match_live` listed the fixture with the away side at home. The source corrected the orientation, the builder keyed
it `ys:101745|ys:102049`, and the base row had been carrying that very key in `legacy_keys` the whole time. The guard
compared `match_key` alone, so a re-key read as a loss and the screen stayed frozen to protect a key nobody needed.

Pinned here, against a real git history rather than a mocked one:
  1. the real pair from the live files is a re-key, and the guard passes it;
  2. a row that really went missing is still refused - in the same run, next to the re-key, so the test cannot pass
     by making the guard blind;
  3. a re-key is written to health/ as `rekeyed`, never mixed into `allowed`;
  4. the three `|NA|` future rows are not called re-keys: nothing names them, so they stay unexplained;
  5. `in_window` is false for a kickoff in the future - the docstring said so before the code did.
"""
import contextlib
import datetime as dt
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# the module under test lives in scripts/, and this file moved from scripts/tests/ to tests/ so that
# scripts/tests_for_paths.py selects it on a change to either module. tests_for_paths.py only lists tests/,
# so a test left in scripts/tests/ is a test no push runs.
sys.path.insert(0, os.path.join(_ROOT, 'scripts'))

import guard_content_not_lost as G  # noqa: E402
import live_window as W  # noqa: E402

WINDOW = 210


def _at(minutes_ago):
    """A kickoff `minutes_ago` minutes ago, as (match key, kickoff stamp).

    2026-12-17 (parent 19:24 EET): these were pinned to 2026-12-15 and `main()` reads the real clock, so two days
    later the row that "started 31 minutes ago, inside the window" had started two days ago and was past the window.
    The guard was right to let it go; the case this test exists for had stopped existing. Every row below is now an
    offset from the moment the test runs.
    """
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minutes_ago)
    return t.strftime('%Y-%m-%d|%H:%M') + '|ys:101628|ys:101629', t.strftime('%Y-%m-%dT%H:%M:%SZ')


def _future(minutes_ahead):
    t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minutes_ahead)
    return t.strftime('%Y-%m-%d|%H:%M'), t.strftime('%Y-%m-%dT%H:%M:%SZ')


_LIVE_KEY, _LIVE_KICK = _at(31)
_FUTURE_KEY, _FUTURE_KICK = _future(5 * 24 * 60)
NOW_ISO = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
OLD = _FUTURE_KEY + '|ys:102049|ys:101745'   # in match_scorers.json, keyed backwards
NEW = _FUTURE_KEY + '|ys:101745|ys:102049'   # the same fixture as match_live keys it today
LOST_LIVE = _LIVE_KEY                         # started 31 minutes ago: inside the window
NA_ROWS = ['2027-01-10|NA|ys:8633|ys:8581', '2027-01-17|NA|ys:9864|ys:8633', '2027-01-24|NA|ys:8633|ys:8603']


def _old_row():
    return {'match_key': OLD, 'kickoff_utc': _FUTURE_KICK, 'status': 'not_started',
            'home_name_ar': 'الأهلي', 'home_slug': 'al-ahly-egypt', 'away_slug': 'raja-club-athletic',
            'legacy_keys': ['2026-12-20|16:00|al-ahly-egypt|raja-club-athletic', NEW]}


def _new_row():
    return {'match_key': NEW, 'kickoff_utc': _FUTURE_KICK, 'status': 'not_started',
            'home_slug': 'al-ahly-egypt', 'away_slug': 'raja-club-athletic', 'legacy_keys': [OLD]}


def _lost_row():
    return {'match_key': LOST_LIVE, 'kickoff_utc': _LIVE_KICK, 'status': 'live'}


def _na_row(key):
    return {'match_key': key, 'kickoff_utc': None, 'status': 'not_started'}


class ReKeyTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._cwd = os.getcwd()
        os.chdir(self.dir)
        self.git('init', '-q')
        self.git('config', 'user.email', 't@example.com')
        self.git('config', 'user.name', 't')

    def tearDown(self):
        os.chdir(self._cwd)

    def git(self, *args):
        return subprocess.run(['git'] + list(args), capture_output=True, text=True, cwd=self.dir)

    def write(self, rows):
        with open(os.path.join(self.dir, 'match_scorers.json'), 'w', encoding='utf-8') as fh:
            json.dump({'rows': rows}, fh, ensure_ascii=False)

    def commit(self, message):
        self.git('add', 'match_scorers.json')
        self.git('commit', '-q', '-m', message)

    def run_guard(self, record=True):
        argv = ['guard', '--base', 'HEAD~1', '--message', 'x'] + ([] if record else ['--no-record'])
        buf = io.StringIO()
        with mock.patch.object(sys, 'argv', argv), \
                mock.patch.object(W, 'read_max_kick_min', return_value=(WINDOW, 'debug')), \
                contextlib.redirect_stdout(buf):
            code = G.main()
        return code, buf.getvalue()

    def health(self):
        path = os.path.join(self.dir, 'health', 'content_guard_allowed.json')
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)

    # 1. the real pair, through compare(): a re-key is not a loss
    def test_the_real_pair_is_a_re_key_and_not_a_loss(self):
        base = json.dumps({'rows': [_old_row()]}, ensure_ascii=False)
        local = json.dumps({'rows': [_new_row()]}, ensure_ascii=False)
        res = G.compare('match_scorers.json', base, local)
        self.assertEqual([], res['missing'], 'the fixture is still in the file, under the key the base row lists')
        self.assertEqual({OLD: NEW}, res['rekeyed'])
        self.assertEqual(0, res['counts']['missing_rows'])
        self.assertEqual(1, res['counts']['rekeyed_rows'])

    # 2. the guard passes the re-key, and still refuses a real loss in the SAME run
    def test_a_re_key_passes_and_a_real_loss_is_refused_in_the_same_run(self):
        self.write([_old_row(), _lost_row()])
        self.commit('base')
        self.write([_new_row()])
        self.commit('rebuild on the corrected orientation')
        code, out = self.run_guard(record=False)
        self.assertEqual(1, code, 'a started row inside the window that nothing names is still a loss')
        self.assertIn(LOST_LIVE, out, 'the lost row is named')
        self.assertNotIn('-> ' + LOST_LIVE, out, 'the lost row is not explained away as a re-key')
        # 2026-12-17: on a refusal the guard prints the pair inside the file's own line, not as `OLD -> NEW`; what
        # the test is about is that the re-key is named at all while the loss beside it is still refused.
        self.assertIn(OLD, out, 'the re-key is named as a re-key')
        self.assertIn(NEW, out, 'and with the key it became')

    # 3. a re-key alone passes, and health/ records it as rekeyed, not as allowed
    def test_a_re_key_alone_passes_and_is_recorded_as_rekeyed(self):
        self.write([_old_row()])
        self.commit('base')
        self.write([_new_row()])
        self.commit('rebuild on the corrected orientation')
        code, out = self.run_guard()
        self.assertEqual(0, code, 'the fixture never left the file, so the push is allowed')
        self.assertIn('%s -> %s' % (OLD, NEW), out)
        doc = self.health()
        self.assertEqual([], doc['allowed'], 'a re-key is not a permitted loss')
        self.assertEqual([{'path': 'match_scorers.json', 'rows': {OLD: NEW}}], doc['rekeyed'])

    # 4. the reversed key alone is proof enough, even with no legacy_keys on the row
    def test_the_reversed_key_is_a_re_key_without_legacy_keys(self):
        row = {'match_key': OLD, 'kickoff_utc': '2026-12-20T16:00:00Z', 'status': 'not_started'}
        base = json.dumps({'rows': [row]}, ensure_ascii=False)
        local = json.dumps({'rows': [{'match_key': NEW, 'kickoff_utc': '2026-12-20T16:00:00Z',
                                      'status': 'not_started'}]}, ensure_ascii=False)
        res = G.compare('match_scorers.json', base, local)
        self.assertEqual({OLD: NEW}, res['rekeyed'])
        self.assertEqual([], res['missing'])

    # 5. the three |NA| rows are not called re-keys - nothing names them, so they stay unexplained
    def test_the_three_na_rows_are_not_called_re_keys(self):
        base = json.dumps({'rows': [_na_row(k) for k in NA_ROWS] + [_new_row()]}, ensure_ascii=False)
        local = json.dumps({'rows': [_new_row()]}, ensure_ascii=False)
        res = G.compare('match_scorers.json', base, local)
        self.assertEqual({}, res['rekeyed'], 'nothing in the file names these three, so none is a re-key')
        self.assertEqual(['match_key=' + k for k in sorted(NA_ROWS)], res['missing'])
        self.assertEqual(3, res['counts']['missing_rows'])

    # 6. in_window: the future is not inside it, and the started row still is
    def test_in_window_is_false_for_a_kickoff_that_has_not_happened(self):
        self.assertFalse(W.in_window({'kickoff_utc': _FUTURE_KICK}, NOW_ISO, WINDOW),
                         'a fixture in five days is not inside a 210 min window')
        self.assertTrue(W.in_window({'kickoff_utc': _at(5)[1]}, NOW_ISO, WINDOW), 'five minutes in')
        self.assertFalse(W.in_window({'kickoff_utc': _at(300)[1]}, NOW_ISO, WINDOW), 'five hours past')
        self.assertFalse(W.in_window({'kickoff_utc': None}, NOW_ISO, WINDOW), 'no kickoff proves nothing')


if __name__ == '__main__':
    unittest.main()
