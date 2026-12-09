"""The dated lineup shards are gone: nothing writes lineups_YYYYMMDD.json any more.

Owner 2026-12-09 (parent 09:51). The dated shard had no reader: `grep -rn "lineups_" --include=*.kt` over the app
returned two hits, both `lineups_index.json`, zero for `lineups_YYYYMMDD.json`. The builder behind them,
`build_lineups_day.py`, produced nothing else - `build()` only reads `expected_lineups.json`, it never writes it -
so four lanes were running a full document build every cycle and throwing it away. The builder and its four call
sites are deleted, and the behaviour its tests covered (Arabic names, the source label, pitch coordinates) is
covered on the real path in tests/test_expected_lineups.py, tests/test_export_lineups.py and
tests/test_lineup_coords_guard.py.

This module used to assert the shards existed. It now asserts they cannot come back: the file, the calls, and the
make_state pattern are all absent. A test that only asserted the absence of a file would pass again the moment
someone re-added a writer under another name, so the call scan is the part that matters.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_DIRS = ('scripts', '.github')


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
        self.assertIsNone(re.search(r'lineups_\\d\{8\}', src),
                          'make_state still carries a rule for lineups_YYYYMMDD.json')

    def test_the_workflows_do_not_build_a_window(self):
        for name in ('refresh-lineups.yml', 'refresh-match-details.yml'):
            with open(os.path.join(ROOT, '.github', 'workflows', name), encoding='utf-8') as fh:
                self.assertNotIn('--window 7', fh.read(), '%s still builds a shard window' % name)


if __name__ == '__main__':
    unittest.main()
