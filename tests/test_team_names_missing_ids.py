"""A team id that prints two names and has no decided row is a gap the gate fails on.

Owner 2026-12-08 (parent): `team_names.apply` is called by the production builders, but `seed` - the only function
that writes data/team_names.json - is called by nothing, so the table can never grow. A new team id with two
spellings would pass `apply` untouched and the defect would come back silently.

The decision: `apply` records the id in `missing_ids`, the centre publishes the list on its own file, and the gate
fails on it by name. It is never filled in automatically, because the name is decided by a rule and by a person,
and a table that grew itself would make a team's first appearance the decision - which nobody saw.

What counts as a gap is measured, not assumed: the table holds the ids that disagreed, not every team in the feed.
On the served centre 534 team ids have no row in the table and are not gaps, because each prints one name.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tn = _load('team_names', os.path.join('scripts', 'team_names.py'))
pi = _load('publish_integrity', os.path.join('scripts', 'publish_integrity.py'))

TABLE = {'1': {'name': 'ريال مدريد', 'method': 'majority', 'evidence': '8 vs 3'}}


class TheTableReportsWhatItCannotDecide(unittest.TestCase):
    def test_an_id_that_prints_two_names_and_has_no_row_is_recorded(self):
        missing = []
        tn.apply([{'home_team_id': '99', 'home_ar': 'فريق جديد'},
                  {'home_team_id': '99', 'home_ar': 'الفريق الجديد'}], table=TABLE, centre=True, missing=missing)
        self.assertEqual(sorted({m['team_id'] for m in missing}), ['99'])

    def test_an_id_with_no_row_that_prints_one_name_is_not_a_gap(self):
        # the table holds the ids that disagreed, not every team in the feed
        missing = []
        tn.apply([{'home_team_id': '99', 'home_ar': 'فريق'},
                  {'home_team_id': '99', 'home_ar': 'فريق'}], table=TABLE, centre=True, missing=missing)
        self.assertEqual(missing, [])

    def test_a_known_id_is_never_recorded_however_it_prints(self):
        missing = []
        tn.apply([{'home_team_id': '1', 'home_ar': 'ريال'},
                  {'home_team_id': '1', 'home_ar': 'ريال مدريد'}], table=TABLE, centre=True, missing=missing)
        self.assertEqual(missing, [])

    def test_one_entry_per_field_not_one_per_row(self):
        missing = []
        tn.apply([{'home_team_id': '99', 'home_ar': 'أ'},
                  {'home_team_id': '99', 'home_ar': 'ب'},
                  {'home_team_id': '99', 'home_ar': 'ج'},
                  {'away_team_id': '99', 'away_ar': 'د'}], table=TABLE, centre=True, missing=missing)
        self.assertEqual(sorted(m['field'] for m in missing), ['away_ar', 'home_ar'])

    def test_the_channels_shape_is_read_from_the_key(self):
        missing = []
        tn.apply([{'match_key': '2026-12-10|15:00|ys:99|ys:1', 'home_name_ar': 'أ'},
                  {'match_key': '2026-12-11|15:00|ys:99|ys:1', 'home_name_ar': 'ب'}],
                 table=TABLE, centre=False, missing=missing)
        self.assertEqual(sorted({m['team_id'] for m in missing}), ['99'])

    def test_the_table_is_never_written_by_apply(self):
        import inspect
        src = inspect.getsource(tn.apply)
        for writer in ('seed(', 'json.dump', 'open('):
            self.assertNotIn(writer, src, 'apply must report the gap, never fill it')

    def test_the_gate_reads_the_list_and_fails_on_it(self):
        self.assertEqual(pi.MISSING_NAME_FILES, {'match_center.json'})
        doc = {'team_names_missing': [{'team_id': '99', 'field': 'home_ar', 'name': 'أ'}]}
        self.assertEqual(pi.missing_name_problems(doc), [('99', 'home_ar', 'أ')])
        with open(os.path.join(ROOT, 'scripts', 'publish_integrity.py'), encoding='utf-8') as f:
            src = f.read()
        line = [l for l in src.splitlines() if l.strip().startswith('file_problems = bool(')][0]
        self.assertIn('no_name', line, 'an undecided team has to fail the run, not only print')
        self.assertIn('failed = file_problems', src, 'a problem in the files has to reach the exit code')

    def test_the_centre_publishes_the_list(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn("doc['team_names_missing'] = _missing_names", src)
        self.assertIn('missing=_missing_names', src)


if __name__ == '__main__':
    unittest.main()
