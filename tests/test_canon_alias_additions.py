import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'data', 'canon_alias_additions.json')


class TestCanonAliasAdditions(unittest.TestCase):
    def setUp(self):
        with open(PATH, encoding='utf-8') as f:
            self.doc = json.load(f)
        self.adds = self.doc.get('additions') or []

    def test_every_addition_names_a_team_and_says_where_it_came_from(self):
        # 2026-12-14: an addition may carry name_latin instead of name_ar - the crosswalk matches on both halves,
        # and a club spelled one way in Arabic and another in Latin needs the Latin half to reach the 365 matcher.
        # The rule the test enforces is unchanged: an addition names a team, in at least one of the two spellings.
        for a in self.adds:
            self.assertTrue(a.get('cid'), a)
            self.assertTrue(a.get('name_ar') or a.get('name_latin'), a)
            self.assertTrue(a.get('source'), a)

    def test_no_two_additions_teach_the_same_name_to_the_same_team(self):
        # the file shipped with two exact duplicates before this test existed (ys:1323940 شارلوت, ys:722265 سينسناتي)
        seen = set()
        for a in self.adds:
            for field in ('name_ar', 'name_latin'):
                if not a.get(field):
                    continue
                k = (a['cid'], field, a[field])
                self.assertNotIn(k, seen, 'duplicate addition %r' % (k,))
                seen.add(k)

    def test_the_spelling_365_uses_reaches_the_team_the_centre_names_differently(self):
        # 2026-12-09: the centre writes ثون for the club 365 calls تون; without both spellings on one team id the
        # fixture is unmapped again on the next cycle
        names = {a['name_ar'] for a in self.adds if a.get('name_ar')}
        self.assertIn('تون', names)


if __name__ == '__main__':
    unittest.main()
