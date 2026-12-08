"""The name tables run again on the file as it stands after the layers, so the last write carries them."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'refresh_channels_last_write', os.path.join(ROOT, 'scripts', 'refresh_channels.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RC = load()
TABLE = RC.team_names.load()


class TheLastWriteCarriesTheDecidedName(unittest.TestCase):
    def test_a_bare_name_the_table_already_decided_is_renamed_and_mirrored(self):
        tid, row = next((t, r) for t, r in TABLE.items() if r.get('name'))
        name = row['name']
        rows = [{'match_key': '2026-12-01|12:30|ys:%s|ys:1' % tid,
                 'home_name_ar': name + ' القديم', 'home': name + ' القديم',
                 'away_name_ar': 'خصم', 'away': 'خصم'}]
        rep = RC.reapply_names(rows, [], shared={}, split={})
        assert rows[0]['home_name_ar'] == name
        assert rows[0]['home'] == name, 'the mirror has to follow, or the row prints two names'
        assert rep['from_table'] >= 1

    def test_a_name_that_is_already_right_is_left_alone(self):
        tid, row = next((t, r) for t, r in TABLE.items() if r.get('name'))
        rows = [{'match_key': '2026-12-01|12:30|ys:%s|ys:1' % tid,
                 'home_name_ar': row['name'], 'home': row['name'],
                 'away_name_ar': 'خصم', 'away': 'خصم'}]
        rep = RC.reapply_names(rows, [], shared={}, split={})
        assert rows[0]['home_name_ar'] == row['name']
        assert rep['from_table'] == 0

    def test_the_centre_name_wins_for_an_id_the_table_does_not_hold(self):
        rows = [{'match_key': '2026-12-01|12:30|ys:999999|ys:1',
                 'home_name_ar': 'اسم اللين', 'home': 'اسم اللين',
                 'away_name_ar': 'خصم', 'away': 'خصم'}]
        rep = RC.reapply_names(rows, [], shared={'999999': 'اسم المركز'}, split={})
        assert rows[0]['home_name_ar'] == 'اسم المركز'
        assert rep['from_centre'] == 1
