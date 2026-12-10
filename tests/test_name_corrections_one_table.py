"""One name table, applied by every lane that prints a name, and one identity rule for both lanes.

Owner 2026-12-08 (parent): `data/name_corrections.json` was applied by the centre lane only, so the same fixture
printed `فيلم تيلبورغ ٢` on one card and `فيلم تيلبورغ II` on the other, both under
`2026-12-05|15:30|ys:8525|ys:10235`. A correction that lands in one file and not in the others that read the same
field is a correction the other file contradicts. These tests hold the two rules that fix it:

* `scripts/name_corrections.py` owns the table and the rule; both lanes call it, and a lane whose field names
  differ maps them instead of keeping a second copy.
* `match_identity.identity_of` is the identity both lanes compute: the match_key when the row has one, the
  name-based fixture key only as the fallback.
"""
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import centre_guard  # noqa: E402
import match_identity as M  # noqa: E402
import name_corrections as N  # noqa: E402

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)

CHANNELS_ALIAS = {'home_name_ar': 'home_ar', 'away_name_ar': 'away_ar', 'competition': 'competition_ar'}


def _table(from_, to, field='home_ar'):
    return {(field, N.norm(from_)): {'field': field, 'from': from_, 'to': to,
                                     'method': 'transliteration', 'note': 'a test row'}}


def _first_call_line(src, name):
    """The first line that calls `name`, skipping comments and the definition itself. None when there is none."""
    for n, line in enumerate(src.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith('#') or stripped.startswith('def '):
            continue
        if name in stripped:
            return n
    return None


class BothLanesReadOneTable(unittest.TestCase):
    def test_the_channels_field_names_reach_the_same_row(self):
        rows = [{'home_name_ar': 'جريميو', 'away_name_ar': 'بالميراس'}]
        self.assertEqual(N.apply(rows, _table('جريميو', 'غريميو'), CHANNELS_ALIAS), 1)
        self.assertEqual(rows[0]['home_name_ar'], 'غريميو')
        self.assertEqual(rows[0]['away_name_ar'], 'بالميراس')

    def test_a_row_already_carrying_the_canonical_name_is_left_alone(self):
        rows = [{'home_ar': 'غريميو'}]
        self.assertEqual(N.apply(rows, _table('جريميو', 'غريميو')), 0)
        self.assertNotIn('home_ar_renamed_from', rows[0])

    def test_the_replaced_value_and_the_method_stay_on_the_row(self):
        rows = [{'home_ar': 'جريميو'}]
        N.apply(rows, _table('جريميو', 'غريميو'))
        self.assertEqual(rows[0]['home_ar_renamed_from'], 'جريميو')
        self.assertEqual(rows[0]['name_correction_notes'][0]['method'], 'transliteration')

    def test_a_second_run_does_not_read_its_own_output_as_a_name(self):
        rows = [{'home_ar': 'جريميو'}]
        table = _table('جريميو', 'غريميو')
        N.apply(rows, table)
        self.assertEqual(N.apply(rows, table), 0)

    def test_the_centre_lane_calls_the_same_function(self):
        centre_row = [{'home_ar': 'جريميو'}]
        mine = [{'home_ar': 'جريميو'}]
        table = _table('جريميو', 'غريميو')
        self.assertEqual(bmc.apply_name_corrections(centre_row), N.apply(mine, N.load()))
        self.assertEqual(centre_row[0].get('name_correction_notes'), mine[0].get('name_correction_notes'))

    def test_the_channels_lane_applies_it_before_it_writes(self):
        # call sites, not raw text: this compared src.index() of two strings, so the first mention anywhere won -
        # and a comment above the code (line 645, the patch-0059 note about the scope declaration) mentioned the
        # writer and made the guard fail on a lane that was in the right order all along.
        with open(os.path.join(ROOT, 'scripts', 'refresh_channels.py'), encoding='utf-8') as f:
            src = f.read()
        apply_at = _first_call_line(src, 'name_corrections.apply')
        write_at = _first_call_line(src, '_save_feed')
        self.assertIsNotNone(apply_at, 'refresh_channels.py no longer calls name_corrections.apply')
        self.assertIsNotNone(write_at, 'refresh_channels.py no longer calls _save_feed')
        self.assertLess(apply_at, write_at,
                        'the correction has to run before the write or the file keeps the old name')


class OneIdentityRule(unittest.TestCase):
    def test_a_row_with_a_key_is_identified_by_the_key(self):
        row = {'match_key': '2026-12-06|16:15|ys:9851|ys:8521', 'home_name_ar': 'ستاد رين',
               'away_name_ar': 'ستاد بريست 29'}
        self.assertEqual(M.identity_of(row), ('key', '2026-12-06', '16:15', 'ys:9851', 'ys:8521'))

    def test_a_row_without_a_key_falls_back_to_the_names(self):
        row = {'date': '2026-12-06', 'home_ar': 'شالكه', 'away_ar': 'دورتموند'}
        self.assertEqual(M.identity_of(row)[0], 'names')

    def test_a_key_that_is_not_a_match_key_is_not_used(self):
        row = {'match_key': 'postponed|ys:7866|ys:207873', 'date': '2026-12-08',
               'home_ar': 'أورلاندو بايرتس', 'away_ar': 'ستيلينبوش'}
        self.assertEqual(M.identity_of(row)[0], 'names')

    def test_two_names_for_one_key_are_not_a_missing_fixture(self):
        ch = {'matches': [{'match_key': '2026-12-06|16:15|ys:9851|ys:8521',
                           'home_name_ar': 'ستاد رين', 'away_name_ar': 'ستاد بريست 29'}]}
        ct = {'matches': [{'match_key': '2026-12-06|16:15|ys:9851|ys:8521',
                           'home_ar': 'رين', 'away_ar': 'بريست'}]}
        chan, centre, missing, only, name_diff, kick_diff, two_names = centre_guard.compare(ch, ct)
        self.assertEqual((len(missing), len(only)), (0, 0))
        self.assertEqual(len(name_diff), 1)
        self.assertEqual(two_names, [])

    def test_a_stated_kickoff_that_contradicts_the_key_is_reported(self):
        ch = {'matches': [{'match_key': '2026-12-10|15:00|ys:103017|ys:517894', 'kickoff_utc': '2026-12-09T15:00:00Z',
                           'home_name_ar': 'منتخب السويس بتروجت', 'away_name_ar': 'بيراميدز'}]}
        ct = {'matches': [{'match_key': '2026-12-10|15:00|ys:103017|ys:517894', 'kickoff_utc': '2026-12-10T15:00:00Z',
                           'home_ar': 'منتخب السويس بتروجت', 'away_ar': 'بيراميدز'}]}
        _, _, _, _, _, kick_diff, _ = centre_guard.compare(ch, ct)
        self.assertEqual([(k[1], side) for k, side, _ in kick_diff], [('2026-12-10', 'channels')])

    def test_a_row_with_no_kickoff_is_not_disagreeing_with_its_key(self):
        ch = {'matches': [{'match_key': '2026-12-06|15:45|ys:1|ys:2', 'kickoff_utc': None,
                           'home_name_ar': 'أ', 'away_name_ar': 'ب'}]}
        ct = {'matches': [{'match_key': '2026-12-06|15:45|ys:1|ys:2', 'kickoff_utc': None,
                           'home_ar': 'أ', 'away_ar': 'ب'}]}
        _, _, _, _, _, kick_diff, _ = centre_guard.compare(ch, ct)
        self.assertEqual(kick_diff, [])

    def test_one_team_id_with_two_names_is_reported_whichever_lane_prints_it(self):
        ct = {'matches': [
            {'match_key': '2026-12-01|10:00|ys:9|ys:8', 'home_team_id': 9, 'home_ar': 'مان يونايتد',
             'away_team_id': 8, 'away_ar': 'أرسنال'},
            {'match_key': '2026-12-02|10:00|ys:9|ys:7', 'home_team_id': 9, 'home_ar': 'مانشستر يونايتد',
             'away_team_id': 7, 'away_ar': 'تشيلسي'}]}
        ch = {'matches': [{'match_key': '2026-12-03|10:00|ys:9|ys:6', 'home_name_ar': 'مانشستر يونايتد',
                           'away_name_ar': 'ليفربول'}]}
        _, _, _, _, _, _, two_names = centre_guard.compare(ch, ct)
        self.assertEqual([t for t, _ in two_names], ['9'])
        self.assertEqual(sorted(two_names[0][1]), ['مان يونايتد', 'مانشستر يونايتد'])


class TheTableItself(unittest.TestCase):
    def test_every_row_says_how_the_name_was_obtained(self):
        table = N.load()
        self.assertTrue(table)
        for (field, _key), c in table.items():
            self.assertIn(c.get('method'), ('numeral', 'attested', 'transliteration'),
                          '%s -> %s has no method' % (c.get('from'), c.get('to')))
            self.assertNotEqual(c['from'], c['to'])

    def test_no_name_is_told_to_become_two_different_things(self):
        by = {}
        for (field, key), c in N.load().items():
            by.setdefault((field, key), set()).add(c['to'])
        clashing = {k: v for k, v in by.items() if len(v) > 1}
        self.assertEqual(clashing, {}, 'one spelling is being sent to more than one name')


if __name__ == '__main__':
    unittest.main()
