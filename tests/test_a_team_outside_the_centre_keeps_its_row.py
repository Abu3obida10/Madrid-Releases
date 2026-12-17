"""A team the centre no longer carries keeps the row it was published with.

Owner 2026-12-17 (parent 08:58 EET). refresh-match-details #639 lost 45 team rows - 283 on origin/main, 238 built -
because the builder mirrors the centre's window and never reads the file it publishes over.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_team_results_365 as b  # noqa: E402


def _published(path, teams):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'teams': teams}, f, ensure_ascii=False)


def test_a_team_the_centre_dropped_keeps_its_published_row():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'team_results_365.json')
        _published(path, [{'id_365': 1, 'game_ids': [10]}, {'id_365': 2, 'game_ids': [20, 21]}])
        teams = [{'id_365': 1, 'game_ids': [10, 11]}]
        carried = b.carry_teams_the_centre_no_longer_has(teams, path)
        assert carried == 1, carried
        by_id = {t['id_365']: t for t in teams}
        assert by_id[2]['game_ids'] == [20, 21], by_id.get(2)
        assert by_id[1]['game_ids'] == [10, 11], 'the centre must win on a team it still carries'


def test_a_missing_published_file_carries_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        teams = [{'id_365': 1, 'game_ids': [10]}]
        assert b.carry_teams_the_centre_no_longer_has(teams, os.path.join(tmp, 'nope.json')) == 0
        assert len(teams) == 1
