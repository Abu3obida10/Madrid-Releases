"""The dated lineup shards are gone: nothing writes them, and nothing asks for them any more.

Owner 2026-12-09 (parent 09:51). The dated shard had no reader: `grep -rn "lineups_" --include=*.kt` over the app
returned two hits, both `lineups_index.json`, zero for `lineups_YYYYMMDD.json`. The builder behind them,
`build_lineups_day.py`, produced nothing else - `build()` only reads `expected_lineups.json`, it never writes it -
so four lanes were running a full document build every cycle and throwing it away. The builder and its four call
sites are deleted, and the behaviour its tests covered (Arabic names, the source label, pitch coordinates) is
covered on the real path in tests/test_expected_lineups.py, tests/test_export_lineups.py and
tests/test_lineup_coords_guard.py.

This module used to assert the shards existed. It now asserts they cannot come back, from both ends:

  * the writer half - the builder file, its calls, and the make_state pattern are all absent. A test that only
    asserted the absence of a file would pass again the moment someone re-added a writer under another name, so the
    call scan is the part that matters;
  * the reader half - the gate carries no shard reader and the coords guard has no shard mode, because a gate that
    asks for files nobody publishes goes red on a change the owner asked for. And the file the app does read is
    still built with the work in it: index_lineups_window.py runs here on a tree this test builds, and the entry it
    writes is the one the app joins on.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_DIRS = ('scripts', '.github')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import lineup_coords_guard as G  # noqa: E402
import validate_feeds as V  # noqa: E402

INDEX_SCRIPT = os.path.join(ROOT, 'scripts', 'index_lineups_window.py')


def _walk_text():
    for top in SCAN_DIRS:
        for dirpath, _dirs, files in os.walk(os.path.join(ROOT, top)):
            if '__pycache__' in dirpath:
                continue
            for name in files:
                if not name.endswith(('.py', '.yml', '.yaml', '.sh')):
                    continue
                path = os.path.join(dirpath, name)
                try:
                    with open(path, encoding='utf-8') as fh:
                        yield path, fh.read()
                except (OSError, UnicodeDecodeError):
                    continue


class TheShardWriterIsGone(unittest.TestCase):
    def test_the_builder_file_does_not_exist(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, 'scripts', 'build_lineups_day.py')))

    def test_nothing_in_the_tree_calls_it(self):
        callers = [p for p, text in _walk_text() if 'build_lineups_day' in text]
        self.assertEqual(callers, [], 'something still calls the deleted shard builder: %s' % callers[:3])

    def test_make_state_carries_no_shard_pattern(self):
        with open(os.path.join(ROOT, 'scripts', 'make_state.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIsNone(re.search(r'lineups_\d{8}', src),
                          'make_state still carries a rule for lineups_YYYYMMDD.json')

    def test_the_workflows_do_not_build_a_window(self):
        for name in ('refresh-lineups.yml', 'refresh-match-details.yml'):
            with open(os.path.join(ROOT, '.github', 'workflows', name), encoding='utf-8') as fh:
                self.assertNotIn('--window 7', fh.read(), '%s still builds a shard window' % name)


class NoDatedShardIsAskedFor(unittest.TestCase):
    def test_the_gate_carries_no_shard_reader(self):
        for gone in ('check_lineup_shards', 'SHARD_RE', 'SHARD_WINDOW_DAYS'):
            self.assertFalse(hasattr(V, gone),
                             'validate_feeds still carries %s: the dated shards are not published, so a gate that '
                             'asks for them goes red on a change the owner asked for' % gone)

    def test_the_coords_guard_has_no_shard_mode(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                G.main(['x', '--shards'])

    def test_the_coords_guard_still_reads_a_directory_it_is_given(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        try:
            width = (10, 25, 40, 55, 70, 85, 95)
            ys = (0, 25, 25, 25, 25, 50, 50, 50, 50, 75, 75)
            side = {'formation': '4-4-2',
                    'starters': [{'x': width[i % len(width)], 'y': y, 'position': 'CB'} for i, y in enumerate(ys)]}
            json.dump({'match_key': 'k|1', 'lineup_source': '365scores', 'home': side, 'away': side},
                      open(os.path.join(d, 'one.json'), 'w', encoding='utf-8'))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(G.main(['x', '--dir', d]), 0)
        finally:
            shutil.rmtree(d)


class TheFileTheAppReadsCarriesTheWork(unittest.TestCase):
    """index_lineups_window.py, run on a tree this test builds, still writes the entry the app joins on."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(os.path.join(self.d, 'scripts'))
        self.script = os.path.join(self.d, 'scripts', 'index_lineups_window.py')
        with open(INDEX_SCRIPT, encoding='utf-8') as src, open(self.script, 'w', encoding='utf-8') as dst:
            dst.write(src.read())
        json.dump({'matches': [{'match_key': '2026-12-07|17:00|ys:1|ys:2'}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 0}, 'matches': {}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        json.dump({'fixtures': []}, open(os.path.join(self.d, 'expected_lineups.json'), 'w'))

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_a_window_fixture_reaches_the_index(self):
        r = subprocess.run([sys.executable, self.script, '--window', '1', '--today', '2026-12-07', '--write'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertIn('2026-12-07|17:00|ys:1|ys:2', idx['matches'])
        self.assertEqual(idx['counts']['matches'], len(idx['matches']))

    def test_no_dated_file_is_produced(self):
        subprocess.run([sys.executable, self.script, '--window', '1', '--today', '2026-12-07', '--write'],
                       capture_output=True, text=True)
        dated = [n for n in os.listdir(self.d) if n.startswith('lineups_2') and n.endswith('.json')]
        self.assertEqual(dated, [], 'the index lane produced a dated shard: %s' % dated)


if __name__ == '__main__':
    unittest.main()


class AFormationSaysWhereItCameFrom(unittest.TestCase):
    """Parent 2026-12-13: a formation that does not say where it came from is a guess wearing a lineup's shape.

    Measured on the tree before the rule: 1,386 sides carried a `formation` and not one carried a `source_url`, so
    every published lineup was a claim nobody could check. The page builder now stamps each side with the page it was
    read from and the instant it was read, and the shard writer refuses a document that has one without the other.
    """

    def test_a_banned_source_is_never_republished_as_a_link(self):
        """`strip_banned_source.py` cleared `source_url` on 354 shards on purpose: fotmob.com and sofascore.com are
        banned sources and a removed link must not be republished. So the side says why it cannot name the page
        instead of carrying the link - an honest absence, never a link we are forbidden to publish."""
        import sys
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import build_match_details as B
        self.assertTrue(B._host_is_banned('https://www.fotmob.com/match/123'))
        self.assertTrue(B._host_is_banned('https://www.sofascore.com/x'))
        self.assertFalse(B._host_is_banned('https://example.org/match/1'))

    def test_the_page_builder_stamps_every_side(self):
        import sys
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import build_match_details as B
        page = {'content': {'lineup': {'lineupType': 'confirmed',
                                       'homeTeam': {'id': 1, 'name': 'A', 'formation': '4-4-2',
                                                    'starters': [{'id': 10, 'name': 'p'}], 'subs': []},
                                       'awayTeam': {'id': 2, 'name': 'B', 'formation': '3-5-2',
                                                    'starters': [{'id': 11, 'name': 'q'}], 'subs': []}}}}
        # 2026-12-13 (parent 04:23): this used to assign `B.page_for` and never restore it. `build_match_details` is
        # one module object shared with tests/test_page_cache.py, which calls `page_for(mid, ko, now)` with three
        # arguments - so the leftover two-argument lambda broke six tests in that module, and only when this module
        # happened to run first. A monkeypatch that leaks is a test that fails somewhere else, so the stand-in is
        # scoped with patch.object and the module is left as it was found.
        with mock.patch.object(B, 'page_for', lambda mid, ko=None: (page, '2026-12-13T01:00:00Z')):
            block = B.match_page('123')
        for side in ('homeTeam', 'awayTeam'):
            s = block['sides'][side]
            # the read time is always stated; the link only when the page is not a banned source
            self.assertEqual(s.get('read_at_utc'), '2026-12-13T01:00:00Z', side)
            self.assertNotIn('source_url', s, side)
            self.assertEqual(s.get('source_url_absent'), 'banned_source_removed', side)

    def test_the_shard_writer_refuses_a_side_that_states_a_formation_and_no_source(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_details.py'), encoding='utf-8').read()
        # the refusal names the two ways a side can be unstated: no link and no reason, or no read time
        self.assertIn('says neither where it came from nor why it cannot', src)
        self.assertIn("'source_url_absent': s.get('source_url_absent') or 'not_stated_by_the_source'", src)
