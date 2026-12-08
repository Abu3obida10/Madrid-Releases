"""The channels lane gets the same qualifier the centre uses, on the ids its canon carries."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'refresh_channels_under_test', os.path.join(ROOT, 'scripts', 'refresh_channels.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RC = load()


class TheCanonGivesTheTwoIds(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._real = RC.team_display_names.apply
        self._real_shared = RC.team_display_names.shared_ids

        def fake_apply(view, table=None, shared=None):
            self.calls.append({'view': view, 'shared': shared})
            for v in view:
                if v.get('home_id') in (shared or ()):
                    v['home_ar'] = 'النصر الكويتي'
            return {'shared_ids': len(shared or []), 'qualified': 1, 'changed': 1,
                    'unresolved': [], 'conflicts': []}

        RC.team_display_names.apply = fake_apply
        RC.team_display_names.shared_ids = lambda rows: set(
            'ys:%s' % r[f] for r in (rows or []) for f in ('home_team_id', 'away_team_id') if r.get(f))

    def tearDown(self):
        RC.team_display_names.apply = self._real
        RC.team_display_names.shared_ids = self._real_shared

    def test_the_qualified_name_lands_in_the_field_this_lane_prints(self):
        rows = [{'match_key': 'k', 'canon': '|ys:1|ys:2', 'home_name_ar': 'النصر', 'away_name_ar': 'الشباب',
                 'home': 'النصر', 'away': 'الشباب'}]
        rep = RC.apply_display_names(rows, [{'home_team_id': 1, 'away_team_id': 2}])
        assert rows[0]['home_name_ar'] == 'النصر الكويتي'
        assert rows[0]['away_name_ar'] == 'الشباب'
        assert rep['changed'] == 1

    def test_the_shared_set_comes_from_the_centre_rows(self):
        rows = [{'match_key': 'k', 'canon': '|ys:1|ys:2', 'home_name_ar': 'النصر', 'away_name_ar': 'الشباب'}]
        RC.apply_display_names(rows, [{'home_team_id': 1, 'away_team_id': 2}])
        assert self.calls[0]['shared'] == {'ys:1', 'ys:2'}

    def test_a_row_with_no_ys_id_is_left_alone_and_counted(self):
        rows = [{'match_key': 'k', 'canon': 'n:النصر|n:الشباب', 'home_name_ar': 'النصر', 'away_name_ar': 'الشباب'}]
        rep = RC.apply_display_names(rows, [{'home_team_id': 1, 'away_team_id': 2}])
        assert rows[0]['home_name_ar'] == 'النصر'
        assert rep['no_ys_id'] == 1
        assert self.calls[0]['view'] == []

    def test_no_centre_means_no_qualifier(self):
        rows = [{'match_key': 'k', 'canon': '|ys:1|ys:2', 'home_name_ar': 'النصر', 'away_name_ar': 'الشباب'}]
        rep = RC.apply_display_names(rows, [])
        assert rows[0]['home_name_ar'] == 'النصر'
        assert rep['changed'] == 0


class TheSecondPassDoesNotQualifyTwice(unittest.TestCase):
    """«النصر السعودي» qualified again is «النصر السعودي السعودي» - the module's guard is the name it started from."""

    def setUp(self):
        self._apply = RC.team_display_names.apply
        self._shared = RC.team_display_names.shared_ids

        def fake_apply(view, table=None, shared=None):
            changed = 0
            for v in view:
                if v.get('home_id') != 'ys:1':
                    continue
                base = v.get('home_ar_qualified_from') or v.get('home_ar') or ''
                new = (base + ' السعودي').strip() if 'السعودي' not in base else base
                if new != v.get('home_ar'):
                    v['home_ar'] = new
                    v['home_ar_qualified_from'] = base
                    changed += 1
            return {'shared_ids': 1, 'qualified': 1, 'changed': changed, 'unresolved': [], 'conflicts': []}

        RC.team_display_names.apply = fake_apply
        RC.team_display_names.shared_ids = lambda rows: {'ys:1'}

    def tearDown(self):
        RC.team_display_names.apply = self._apply
        RC.team_display_names.shared_ids = self._shared

    def test_two_runs_leave_one_qualifier(self):
        rows = [{'match_key': 'k', 'canon': '|ys:1|ys:2', 'home_name_ar': 'النصر', 'away_name_ar': 'خصم'}]
        RC.apply_display_names(rows, [])
        first = rows[0]['home_name_ar']
        RC.apply_display_names(rows, [])
        assert rows[0]['home_name_ar'] == first == 'النصر السعودي'


class ADoubledQualifierIsRepaired(unittest.TestCase):
    """A name this lane qualified twice gets one qualifier back, and a correct name is not touched."""

    def test_a_doubled_qualifier_keeps_one(self):
        assert RC.repair_doubled_qualifier('النصر المصري المصري') == 'النصر المصري'
        assert RC.repair_doubled_qualifier('الشباب الكويتي الكويتي') == 'الشباب الكويتي'

    def test_a_single_qualifier_is_left_alone(self):
        assert RC.repair_doubled_qualifier('الأهلي السعودي') == 'الأهلي السعودي'

    def test_a_plain_name_is_left_alone(self):
        assert RC.repair_doubled_qualifier('الأهلي') == 'الأهلي'
        assert RC.repair_doubled_qualifier(None) is None

    def test_the_call_repairs_a_doubled_name_in_the_row(self):
        rows = [{'match_key': 'k', 'canon': 'n:س|n:ص', 'home_name_ar': 'الوحدة السعودي السعودي',
                 'away_name_ar': 'خصم'}]
        RC.apply_display_names(rows, [])
        assert rows[0]['home_name_ar'] == 'الوحدة السعودي'
