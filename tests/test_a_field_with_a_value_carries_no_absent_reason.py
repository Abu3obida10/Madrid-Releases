"""A field that carries a value may not also carry the reason it was absent.

Owner 2026-12-18 (parent 02:11 Cairo): "الصف بينقض نفسه - القيمة موجودة وسبب الغياب لسه مكتوب ... لما الحقل يتملى، سبب
الغياب يتمسح في نفس الكتابة ... وعدّاد: صف فيه قيمة وسبب غياب = 0، يفشل لو رجع."

Measured on the served centre at 2026-12-18T00:03:32Z, 880 rows:

    referee_ar filled 363 · filled AND absent_reason 103  (no_source 61, read_carried_nothing 30,
                                                           no_read_issued 7, not_appointed_yet 4)
    stadium_ar filled 773 · filled AND absent_reason  76  (no_source 67, arabic_name_not_published 4,
                                                           source_has_no_name 3, read_carried_nothing 2)

The reason is written by the pass that found nothing and the value by a later pass that found it, and nothing removed
the reason. The provenance is a separate field with its own source and URL, so the stale reason is not a second
meaning - it is the first meaning left behind. This module holds the clearing, the counter, and the guard that fails
if it comes back.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = load('bmc_absent', 'build_match_center.py')
G = load('guard_absent', 'guard_no_absent_reason_with_a_value.py')


def filled_row():
    """The shape measured on 2026-12-01|18:00|ys:96927|ys:8696: a value, the stale reason, and real provenance."""
    return {'match_key': '2026-12-01|18:00|ys:96927|ys:8696',
            'referee_ar': 'اليخاندرو  هيرنانديز',
            'referee_ar_absent_reason': 'no_source',
            'referee_ar_provenance': {'source': '365scores_game',
                                      'source_url': 'https://webws.365scores.com/web/game/?gameId=1'},
            'referee_ar_read_age_hours': 0.0,
            'stadium_ar': 'استاد أدولفو سواريز',
            'stadium_ar_absent_reason': 'source_has_no_name',
            'stadium_ar_absent': 'sources_read_none_named_one',
            'stadium_ar_absent_note': 'the page was read and carried nothing for this field',
            'stadium_ar_provenance': {'source': 'ysscores_page'}}


def empty_row():
    """A row whose field really is empty: the reason belongs there and must stay."""
    return {'match_key': '2026-12-18|13:00|ys:550433|ys:1787233',
            'referee_ar': None,
            'referee_ar_absent': 'not_read',
            'referee_ar_absent_reason': 'not_appointed_yet',
            'stadium_ar': None,
            'stadium_ar_absent_reason': 'no_source'}


class TheReasonGoesWithTheValue(unittest.TestCase):
    def test_a_filled_field_loses_the_reason_the_state_and_the_note(self):
        row = filled_row()
        C.clear_the_reason_the_value_answered([row], quiet=True)
        self.assertNotIn('referee_ar_absent_reason', row)
        self.assertNotIn('stadium_ar_absent_reason', row)
        self.assertNotIn('stadium_ar_absent', row)
        self.assertNotIn('stadium_ar_absent_note', row)
        self.assertEqual(row['referee_ar'], 'اليخاندرو  هيرنانديز', 'the value is untouched')
        self.assertEqual(row['stadium_ar'], 'استاد أدولفو سواريز')

    def test_the_provenance_stays_because_it_is_the_other_question(self):
        row = filled_row()
        C.clear_the_reason_the_value_answered([row], quiet=True)
        self.assertEqual(row['referee_ar_provenance']['source'], '365scores_game')
        self.assertEqual(row['referee_ar_read_age_hours'], 0.0)
        self.assertEqual(row['stadium_ar_provenance']['source'], 'ysscores_page')

    def test_an_empty_field_keeps_its_reason(self):
        row = empty_row()
        C.clear_the_reason_the_value_answered([row], quiet=True)
        self.assertEqual(row['referee_ar_absent_reason'], 'not_appointed_yet')
        self.assertEqual(row['referee_ar_absent'], 'not_read')
        self.assertEqual(row['stadium_ar_absent_reason'], 'no_source')

    def test_the_counter_names_the_field_and_says_none_are_left(self):
        C.clear_the_reason_the_value_answered([filled_row(), empty_row()], quiet=True)
        self.assertEqual(C.ABSENT_REASON['cleared'], 2)
        self.assertEqual(C.ABSENT_REASON['fields'], {'referee_ar': 1, 'stadium_ar': 1})
        self.assertEqual(C.ABSENT_REASON['remaining'], 0)
        self.assertEqual(C.ABSENT_REASON['remaining_keys'], [])

    def test_the_counter_finds_a_row_that_still_carries_both(self):
        found = C.rows_with_a_value_and_a_reason([filled_row(), empty_row()])
        self.assertEqual(sorted(found), ['referee_ar', 'stadium_ar'])
        self.assertEqual(found['referee_ar'], ['2026-12-01|18:00|ys:96927|ys:8696'])


class TheGuardFailsWhenItComesBack(unittest.TestCase):
    def _run(self, doc):
        fd, path = tempfile.mkstemp(suffix='.json')
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        try:
            return G.main([path])
        finally:
            os.unlink(path)

    def test_a_contradicting_row_fails_the_run(self):
        self.assertEqual(self._run({'matches': [filled_row()]}), 1)

    def test_a_clean_file_passes(self):
        self.assertEqual(self._run({'matches': [empty_row()]}), 0)

    def test_a_file_that_cannot_be_read_is_not_a_pass(self):
        self.assertEqual(G.main([os.path.join(ROOT, 'no-such-file.json')]), 1)


if __name__ == '__main__':
    unittest.main()
