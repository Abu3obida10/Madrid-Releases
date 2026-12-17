#!/usr/bin/env python3
"""The four standing reds are recorded at their size, and the guards fail when one grows.

Owner 2026-12-09 (parent): "الـbaseline مش عفو. الـbaseline معناه: الرقم متسجل، ولو زاد الحارس يبقى أحمر تاني. فمش
«سيبها خضرا وخلاص» — كل حارس من الأربعة يتسجل فيه رقمه النهاردة، والحارس يقع لو الرقم كبر. والرقم المسجل لازم يكون
في الملف نفسه (زي ما served_refs_guard عامل بـ٤١٠)، مش في راسك، عشان يبان في اللوج."

Why: centre_guard, lineup_coords_guard, stats_guard and check_update_manifest were red on every run for standing
reasons, so the whole lane was red on every run - 274 of 282 runs failed on 2026-12-09 - and a new failure could not
be told from the standing ones. A recorded number is what makes the difference visible again.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_baseline as B  # noqa: E402


def quiet(*_a, **_k):
    pass


class TheRecordedNumberIsTheGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'x.baseline')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('# a comment\n\nmissing 1\ntwo_names 13\n')

    def tearDown(self):
        self.tmp.cleanup()

    def test_it_reads_name_and_number_and_ignores_comments(self):
        self.assertEqual(B.read(self.path), {'missing': 1, 'two_names': 13})

    def test_no_file_reads_as_nothing(self):
        self.assertEqual(B.read(os.path.join(self.tmp.name, 'absent.baseline')), {})

    def test_the_same_numbers_are_green(self):
        self.assertTrue(B.compare('g', {'missing': 1, 'two_names': 13}, self.path, out=quiet))

    def test_a_grown_number_is_red(self):
        self.assertFalse(B.compare('g', {'missing': 2, 'two_names': 13}, self.path, out=quiet))

    def test_a_fall_is_red_for_a_defect_count(self):
        """A recorded number that is no longer the number lets the next regression pass underneath it."""
        self.assertFalse(B.compare('g', {'missing': 0, 'two_names': 13}, self.path, out=quiet))

    def test_a_fall_is_only_a_note_for_a_count_that_moves_with_the_data(self):
        self.assertTrue(B.compare('g', {'missing': 0, 'two_names': 13}, self.path, moving=True, out=quiet))

    def test_a_number_nobody_recorded_is_red(self):
        self.assertFalse(B.compare('g', {'missing': 1, 'two_names': 13, 'centre_only': 0}, self.path, out=quiet))

    def test_a_recorded_number_this_run_did_not_count_is_red(self):
        self.assertFalse(B.compare('g', {'missing': 1}, self.path, out=quiet))

    def test_no_baseline_at_all_is_red_and_says_so(self):
        lines = []
        ok = B.compare('g', {'missing': 1}, os.path.join(self.tmp.name, 'absent.baseline'), out=lines.append)
        self.assertFalse(ok)
        self.assertIn('no numbers recorded', lines[0])

    def test_the_path_is_next_to_the_guard_that_asked(self):
        self.assertEqual(B.path_for('/repo/scripts/centre_guard.py'), '/repo/scripts/centre_guard.baseline')


class TheFourStandingRedsAreWrittenDown(unittest.TestCase):
    """The numbers the parent named, in the files, where a reader and the log can both see them."""

    def test_centre_guard(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'centre_guard.baseline'))
        # 2026-12-10: `missing` became `missing_in_scope` - the 365 fixtures outside his scope are printed and
        # are not a baseline number, so the recorded 0 now means "no fixture he asked for is absent".
        self.assertEqual(got.get('missing_in_scope'), 0)
        # 2026-12-13 (parent): this said 3 while the file says 0. The baseline came down on 2026-12-11 to the
        # measurement - its own note records centre_only 2->0, two_names 3->0, one_id_two_names 4->0,
        # index_unlisted_no_kickoff 5->0 on the served pair - and the assertion was not moved with it, so the test
        # was red on main for two days while the file was right. The baseline is the record; this reads it.
        self.assertEqual(got.get('two_names'), 0)

    def test_lineup_coords_guard(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'lineup_coords_guard.baseline'))
        self.assertEqual(got.get('coords_scale'), 542)
        self.assertEqual(got.get('coords_axis'), 515)

    def test_stats_guard(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'stats_guard.baseline'))
        # 2026-12-09 10:10 EET: both recorded on the one Ghazl x Ahly row, rekeyed by hand in 3e11d55e5.
        # 2026-12-10: no_centre was 135, not 0. The competition fence took those rows' centre rows out of
        # match_center.json, and all 135 were named in data/scope_dropped.json (checked row by row, 135 of 135).
        # 2026-12-11: it is 0, and that is the same fact seen after the file caught up. The 135 are gone from
        # match_stats.json, all 135 as out_of_scope_34 (135 of 135, 0 unexplained), and the rebuilt file carries
        # 353 rows with none outside the centre: 309 that were already in scope plus 44 that entered it. The
        # baseline came down in the commit that rebuilt the file, which is the only way this guard can tell an
        # improvement from a defect - held at 135 it read the improvement as a regression and stopped the lane.
        # The guard counts only rows the fence record names; a row with no centre row and no record fails it
        # at any size, so this number cannot absorb a row the centre should carry.
        self.assertEqual(got.get('no_centre'), 0)
        self.assertEqual(got.get('dangling_key'), 0)

    def test_check_update_manifest(self):
        # 2026-12-17: `version_disagrees` was retired on 2026-12-13 and moved to the guard's EXPECTED
        # set (update.json is held at the version the owner confirmed on his television), so a line
        # for it in the baseline reads as GONE on every run - the baseline says so in its own words.
        # The standing red this test guards is the one the file still carries: the `apk` branch holds
        # builds the manifest does not point at. Assert the key that exists, not the retired name.
        got = B.read(os.path.join(ROOT, 'scripts', 'check_update_manifest.baseline'))
        self.assertEqual(got.get('apk_branch_carries_a_build'), 1)
        self.assertIsNone(
            got.get('version_disagrees'),
            'version_disagrees is retired; a line for it reads as GONE on every run',
        )

    def test_centre_guard_records_the_silent_row_under_a_timed_key(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'centre_guard.baseline'))
        # 2026-12-10: measured 0 on main fa263f3b - the nine rows stopped stating a time the key does not.
        self.assertEqual(got.get('key_declares_time_row_silent'), 0)

    def test_every_baseline_says_when_it_was_measured(self):
        for name in ('centre_guard', 'lineup_coords_guard', 'stats_guard', 'check_update_manifest'):
            with open(os.path.join(ROOT, 'scripts', name + '.baseline'), encoding='utf-8') as fh:
                self.assertIn('2026-12-09', fh.read(), '%s does not say when its numbers were measured' % name)


class TheKeyThatStatesATimeWhileTheRowIsSilent(unittest.TestCase):
    """Owner 2026-12-09 (parent): a third case of one fact, and the only one nothing measured.

    `kickoff_vs_key` asks whether a row states a time its key does not. This asks the opposite: the key carries
    HH:MM and the row says `kickoff_utc: None`. Measured on the centre: 9 rows.
    """

    def setUp(self):
        import centre_guard
        self.C = centre_guard

    def test_a_timed_key_over_a_silent_row_is_counted(self):
        rows = [{'match_key': '2026-12-06|15:45|ys:10217|ys:10218', 'kickoff_utc': None,
                 'home_ar': 'أدو دن هاخ', 'away_ar': 'إكسلسيور'}]
        self.assertEqual(len(self.C.key_time_row_silent(rows)), 1)

    def test_an_na_key_is_not_this_defect(self):
        # the row says it does not know yet and the key says the same. Nothing to report.
        rows = [{'match_key': '2026-12-10|NA|ys:101752|ys:101745', 'kickoff_utc': None,
                 'home_ar': 'غزل المحلة', 'away_ar': 'الأهلي المصري'}]
        self.assertEqual(self.C.key_time_row_silent(rows), [])

    def test_a_row_that_states_its_own_kickoff_is_not_this_defect(self):
        rows = [{'match_key': '2026-12-06|15:45|ys:10217|ys:10218', 'kickoff_utc': '2026-12-06T15:45:00Z',
                 'home_ar': 'أدو دن هاخ', 'away_ar': 'إكسلسيور'}]
        self.assertEqual(self.C.key_time_row_silent(rows), [])


if __name__ == '__main__':
    unittest.main()
