"""An absent form read cannot erase earlier results or claim they were freshly read."""
import unittest

from tests.test_a_shorter_form_is_held_not_refused import B, doc

OLD_AT = '2026-12-17T10:47:12Z'
NEW_AT = '2026-12-18T08:12:29Z'
TEAM = 'Fixture team'


def table_row(d):
    return next(iter(d['competitions'].values()))['tables'][0]['rows'][0]


class StandingsKeepsFormWhenTheReadOmitsIt(unittest.TestCase):
    def test_absent_null_and_empty_forms_keep_the_old_value_source_and_time(self):
        for extra in ({}, {'form': None}, {'form': []}):
            with self.subTest(extra=extra):
                old = doc([{'name_ar': TEAM, 'form': ['W', 'D'], 'form_source': 'old-provider',
                            'read_at': OLD_AT, 'form_held': {'reads': 2}}])
                new = doc([{'name_ar': TEAM, 'read_at': NEW_AT, 'rank': 2, **extra}])
                self.assertEqual(1, B.hold_shorter_forms(new, old))
                row = table_row(new)
                self.assertEqual(['W', 'D'], row['form'])
                self.assertEqual('old-provider', row['form_source'])
                self.assertEqual(OLD_AT, row['form_held']['as_of'])
                self.assertEqual(NEW_AT, row['read_at'], 'the standings row itself was read again')
                self.assertEqual(0, row['form_held']['reads'], 'omission is not a confirmed shorter form')
                self.assertEqual('source_form_absent', row['form_held']['reason'])

    def test_guard_requires_missing_form_rows_to_be_named_even_if_count_is_unchanged(self):
        old = doc([{'name_ar': TEAM, 'form': ['W', 'D']}])
        new = doc([{'name_ar': TEAM}, {'name_ar': 'Different team', 'form': ['L']}])
        before, after, lost = B.standings_form_losses(old, new, [])
        self.assertEqual((1, 1, 2), (before, after, len(lost)))
        declared = [{'path': path} for path in lost]
        self.assertEqual((1, 1, []), B.standings_form_losses(old, new, declared))
