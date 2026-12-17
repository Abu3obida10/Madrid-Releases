"""A row dated before this build's window comes back from the published file.

Owner 2026-12-17 (parent 06:58 EET). Run #2545: base_rows 130, local_rows 122, missing_rows 10, all ten a
2026-12-15 fixture; the content guard refused the push at its ceiling of 3 and the lane has never published.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_expected_lineups as b  # noqa: E402


def _published(path, rows):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'fixtures': rows}, f, ensure_ascii=False)


def test_yesterdays_row_comes_back_and_todays_build_wins():
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'expected_lineups.json')
        _published(out, [
            {'match_key': '2026-12-15|18:00|ys:1|ys:2', 'date': '2026-12-15', 'xi_state': {'home': 'confirmed'}},
            {'match_key': '2026-12-17|18:00|ys:3|ys:4', 'date': '2026-12-17', 'xi_state': {'home': 'old'}},
        ])
        built = [{'match_key': '2026-12-17|18:00|ys:3|ys:4', 'date': '2026-12-17', 'xi_state': {'home': 'new'}},
                 {'match_key': '2026-12-18|18:00|ys:5|ys:6', 'date': '2026-12-18', 'xi_state': {}}]
        carried = b.carry_rows_outside_the_window(built, out)
        keys = [f['match_key'] for f in built]
        assert carried == 1, carried
        assert '2026-12-15|18:00|ys:1|ys:2' in keys, keys
        assert built[0]['xi_state'] == {'home': 'new'}, 'the build lost to the published copy on a row it built'
        assert keys.count('2026-12-17|18:00|ys:3|ys:4') == 1, keys


def test_nothing_to_carry_when_the_file_is_missing():
    with tempfile.TemporaryDirectory() as tmp:
        built = [{'match_key': '2026-12-17|18:00|ys:3|ys:4', 'date': '2026-12-17'}]
        assert b.carry_rows_outside_the_window(built, os.path.join(tmp, 'nope.json')) == 0
        assert len(built) == 1
