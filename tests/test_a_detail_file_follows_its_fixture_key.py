"""A detail file is found by its fixture, not by the kickoff time it was filed under.

2026-12-13 (parent): the match key is `date|HH:MM|home|away`, so a corrected kickoff mints a new key and the file
stays behind on the old one. The key that finds it again leaves the time out: date, both sides, competition. These
cases are the ones that decide whether a move is safe - one candidate row, no target in the way, and a swap of the
two sides that is never a match.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import match_identity as M  # noqa: E402
import orphan_details_guard as G  # noqa: E402
import rekey_orphan_match_details as R  # noqa: E402


def doc(match_key, home='الأهلي', away='الزمالك', competition='الدوري المصري', kickoff='2026-12-10T05:45:00Z'):
    return {'schema': 'match-details/2', 'match_key': match_key, 'kickoff_utc': kickoff,
            'competition_ar': competition, 'home_ar': home, 'away_ar': away}


def centre(match_key, home='الأهلي', away='الزمالك', competition='الدوري المصري',
           kickoff='2026-12-10T14:45:00Z'):
    return {'match_key': match_key, 'kickoff_utc': kickoff, 'competition_ar': competition,
            'home_ar': home, 'away_ar': away}


class Tree(object):
    """A root small enough to read: match_center.json and match_details/, nothing else."""

    def __init__(self, rows, files):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, 'match_details'))
        with open(os.path.join(self.root, 'match_center.json'), 'w', encoding='utf-8') as fh:
            json.dump({'matches': rows}, fh, ensure_ascii=False)
        for name, body in files.items():
            with open(os.path.join(self.root, 'match_details', name), 'w', encoding='utf-8') as fh:
                json.dump(body, fh, ensure_ascii=False, indent=1)

    def path(self, name):
        return os.path.join(self.root, 'match_details', name)

    def read(self, name):
        with open(self.path(name), encoding='utf-8') as fh:
            return json.load(fh)

    def names(self):
        return sorted(n for n in os.listdir(os.path.join(self.root, 'match_details')) if n.endswith('.json'))

    def close(self):
        self.tmp.cleanup()


class TheTimeIsNotPartOfTheFixture(unittest.TestCase):
    def test_two_kickoffs_of_one_fixture_are_one_key(self):
        a = M.fixture_key_no_time('2026-12-10', 'ys:205687', 'ys:550433', 'دوري روشن السعودي')
        b = M.fixture_key_no_time('2026-12-10', 'ys:205687', 'ys:550433', 'دوري روشن السعودي')
        self.assertEqual(a, b)

    def test_the_competition_tells_two_fixtures_on_one_day_apart(self):
        a = M.fixture_key_no_time('2026-12-10', 'ys:1', 'ys:2', 'الدوري المصري')
        b = M.fixture_key_no_time('2026-12-10', 'ys:1', 'ys:2', 'كأس مصر')
        self.assertNotEqual(a, b)

    def test_a_swap_of_the_two_sides_is_another_fixture(self):
        a = M.fixture_key_no_time('2026-12-10', 'ys:1', 'ys:2', 'الدوري المصري')
        b = M.fixture_key_no_time('2026-12-10', 'ys:2', 'ys:1', 'الدوري المصري')
        self.assertNotEqual(a, b)

    def test_the_key_is_read_off_the_row_with_its_time_dropped(self):
        row = centre('2026-12-10|14:45|ys:205687|ys:550433')
        self.assertEqual(M.fixture_key_no_time_of(row),
                         M.fixture_key_no_time('2026-12-10', 'ys:205687', 'ys:550433', 'الدوري المصري'))

    def test_a_row_with_no_key_parts_has_no_identity(self):
        self.assertIsNone(M.fixture_key_no_time_of({'competition_ar': 'x'}))


class AFileMovesToTheKeyTheCentrePublishes(unittest.TestCase):
    def test_the_file_is_renamed_and_the_move_is_written_into_it(self):
        t = Tree([centre('2026-12-10|14:45|ys:205687|ys:550433')],
                 {'2026_12_10_05_45_ys_205687_ys_550433.json':
                  doc('2026-12-10|05:45|ys:205687|ys:550433')})
        try:
            result = R.plan(t.root)
            self.assertEqual((result['orphan'], len(result['moves'])), (1, 1))
            R.apply(t.root, result)
            self.assertEqual(t.names(), ['2026_12_10_14_45_ys_205687_ys_550433.json'])
            body = t.read('2026_12_10_14_45_ys_205687_ys_550433.json')
            self.assertEqual(body['match_key'], '2026-12-10|14:45|ys:205687|ys:550433')
            self.assertEqual(body['rekeyed_from'], ['2026-12-10|05:45|ys:205687|ys:550433'])
            self.assertEqual(body['kickoff_utc'], '2026-12-10T14:45:00Z')
            self.assertEqual(body['kickoff_utc_was'], '2026-12-10T05:45:00Z')
            self.assertIn('rekey_rule', body)
        finally:
            t.close()

    def test_the_second_run_moves_nothing(self):
        t = Tree([centre('2026-12-10|14:45|ys:205687|ys:550433')],
                 {'2026_12_10_05_45_ys_205687_ys_550433.json':
                  doc('2026-12-10|05:45|ys:205687|ys:550433')})
        try:
            R.apply(t.root, R.plan(t.root))
            second = R.plan(t.root)
            self.assertEqual((second['orphan'], second['moves']), (0, []))
        finally:
            t.close()

    def test_a_file_whose_key_states_no_time_takes_the_centres(self):
        t = Tree([centre('2026-12-29|20:15|ys:8466|ys:8654', kickoff='2026-12-29T20:15:00Z')],
                 {'2026_12_29_na_ys_8466_ys_8654.json':
                  doc('2026-12-29|NA|ys:8466|ys:8654', kickoff=None)})
        try:
            result = R.plan(t.root)
            self.assertEqual(result['moves'][0]['class'], 'time_absent_in_file')
            R.apply(t.root, result)
            body = t.read('2026_12_29_20_15_ys_8466_ys_8654.json')
            self.assertEqual(body['kickoff_utc'], '2026-12-29T20:15:00Z')
            self.assertNotIn('kickoff_utc_was', body)
        finally:
            t.close()

    def test_a_centre_with_no_kickoff_keeps_the_time_the_file_states(self):
        t = Tree([centre('2027-01-15|NA|ys:101667|ys:101745', kickoff=None)],
                 {'2027_01_15_17_00_ys_101667_ys_101745.json':
                  doc('2027-01-15|17:00|ys:101667|ys:101745', kickoff='2027-01-15T17:00:00Z')})
        try:
            result = R.plan(t.root)
            self.assertEqual(result['moves'][0]['class'], 'time_absent_in_centre')
            R.apply(t.root, result)
            body = t.read('2027_01_15_na_ys_101667_ys_101745.json')
            self.assertEqual(body['kickoff_utc'], '2027-01-15T17:00:00Z')
            self.assertIn('kickoff_utc_kept', body)
        finally:
            t.close()


class AMoveIsRefusedWhenItIsNotSafe(unittest.TestCase):
    def test_a_served_document_is_never_overwritten(self):
        t = Tree([centre('2026-12-10|14:45|ys:205687|ys:550433')],
                 {'2026_12_10_05_45_ys_205687_ys_550433.json':
                  doc('2026-12-10|05:45|ys:205687|ys:550433'),
                  '2026_12_10_14_45_ys_205687_ys_550433.json':
                  doc('2026-12-10|14:45|ys:205687|ys:550433')})
        try:
            result = R.plan(t.root)
            self.assertEqual((len(result['moves']), len(result['blocked'])), (0, 1))
            R.apply(t.root, result)
            self.assertEqual(t.names(), ['2026_12_10_05_45_ys_205687_ys_550433.json',
                                         '2026_12_10_14_45_ys_205687_ys_550433.json'])
        finally:
            t.close()

    def test_a_fixture_the_centre_does_not_carry_is_left_alone(self):
        t = Tree([], {'2026_11_29_01_30_ys_867280_ys_1427963.json':
                      doc('2026-11-29|01:30|ys:867280|ys:1427963')})
        try:
            result = R.plan(t.root)
            self.assertEqual((result['moves'], result['unplaced']), ([], {'no_centre_row': 1}))
        finally:
            t.close()

    def test_a_swapped_pair_is_named_and_not_moved(self):
        t = Tree([centre('2026-11-29|19:00|ys:101628|ys:1426272')],
                 {'2026_11_29_19_00_ys_1426272_ys_101628.json':
                  doc('2026-11-29|19:00|ys:1426272|ys:101628')})
        try:
            result = R.plan(t.root)
            self.assertEqual(result['moves'], [])
            self.assertEqual([s['file'] for s in result['swapped']],
                             ['2026_11_29_19_00_ys_1426272_ys_101628.json'])
        finally:
            t.close()

    def test_two_centre_rows_on_one_key_is_not_a_decision(self):
        t = Tree([centre('2026-12-10|14:45|ys:205687|ys:550433'),
                  centre('2026-12-10|17:45|ys:205687|ys:550433')],
                 {'2026_12_10_05_45_ys_205687_ys_550433.json':
                  doc('2026-12-10|05:45|ys:205687|ys:550433')})
        try:
            result = R.plan(t.root)
            self.assertEqual(result['moves'], [])
            self.assertEqual(result['unplaced'].get('ambiguous'), 1)
        finally:
            t.close()


class TheGuardSaysHowManyThereAre(unittest.TestCase):
    def test_the_count_is_the_orphans_and_the_ones_the_centre_serves_under_another_key(self):
        t = Tree([centre('2026-12-10|14:45|ys:205687|ys:550433')],
                 {'2026_12_10_05_45_ys_205687_ys_550433.json':
                  doc('2026-12-10|05:45|ys:205687|ys:550433'),
                  '2026_12_10_14_45_ys_205687_ys_550433.json':
                  doc('2026-12-10|14:45|ys:205687|ys:550433')})
        try:
            counts = G.count(t.root)
            self.assertEqual((counts['orphan'], counts['duplicate_of_served'], counts['placeable']), (1, 1, 0))
            # an index that names a detail file nobody wrote is the served side of the same question
            with open(os.path.join(t.root, 'match_details', 'index.json'), 'w', encoding='utf-8') as fh:
                json.dump({'matches': {}, 'not_indexed': {'reasons': {'row_without_file': ['a', 'b']}}}, fh)
            self.assertEqual(G.count(t.root)['index_rows_without_file'], 2)
        finally:
            t.close()


if __name__ == '__main__':
    unittest.main()
