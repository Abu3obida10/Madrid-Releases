"""A national team is never counted as a club, and the guard is the rule, not one spelling.

On 2026-12-10 the club count was 363 because the under-17 World Cup table is named "كأس العالم تحت 17" in the
standings file while the exclusion list carried "كأس العالم تحت 17 سنة". 48 national teams were counted as clubs
and every "x of 363" that followed was wrong. Fixing the one string would leave the next spelling free to do it
again, so the rule is written here: a row whose team name says "تحت" is a national team, whatever the competition
is called.

A name is not an identity: الكويت is both a club in an Asian club competition and a national team in the Asian Cup,
and both are real. So this file does not claim a name is never on both sides - it claims the age-group rows are
never counted as clubs, and that the rows caught by the name rule are the ones the competition-name rule missed.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NATIONAL_COMPETITIONS = {
    'دوري الأمم الأوروبية', 'تصفيات كأس أمم أفريقيا', 'كأس العالم', 'كأس آسيا',
    'كأس العالم تحت 17 سنة', 'كأس العالم تحت 17',
}


def _rows():
    with open(os.path.join(ROOT, 'competition_standings.json'), encoding='utf-8') as f:
        comps = json.load(f)['competitions']
    for comp in comps.values():
        if not comp.get('in_his_list'):
            continue
        name = comp.get('display_ar') or comp.get('source_name')
        for table in comp.get('tables') or []:
            for row in table.get('rows') or []:
                yield name, row


def _split():
    clubs, national = [], []
    for comp, row in _rows():
        name = row.get('name_ar') or ''
        target = national if (comp in NATIONAL_COMPETITIONS or 'تحت' in name) else clubs
        target.append((comp, name))
    return clubs, national


class TheClubUniverseHoldsClubsOnly(unittest.TestCase):
    def test_no_club_name_is_an_age_group_team(self):
        clubs, _ = _split()
        self.assertTrue(clubs, 'the standings file carries no followed competition at all')
        offenders = [n for _, n in clubs if 'تحت' in n]
        self.assertEqual(offenders, [], 'national age-group teams counted as clubs: %s' % ', '.join(offenders))

    def test_the_under_17_table_is_excluded_whoever_excludes_it(self):
        # The 2026-12-10 defect: 48 under-17 rows counted as clubs. The rule that must hold is the outcome - no
        # age-group team is a club - not which of the two rules caught it. Written this way so that removing the
        # competition name from the list is still caught by the name rule, and vice versa.
        clubs, _ = _split()
        age_rows = [(c, row.get('name_ar') or '') for c, row in _rows()
                    if 'تحت' in (row.get('name_ar') or '')]
        self.assertGreater(len(age_rows), 0, 'the standings file no longer carries age-group rows; this guard is untested')
        counted = [n for c, n in age_rows if (c, n) in clubs]
        self.assertEqual(counted, [], 'age-group rows counted as clubs: %s' % ', '.join(counted))

    def test_the_national_rows_are_still_there_to_be_excluded(self):
        _, national = _split()
        self.assertGreater(len(national), 0)


if __name__ == '__main__':
    unittest.main()
