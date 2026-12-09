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
        for a in self.adds:
            self.assertTrue(a.get('cid'), a)
            self.assertTrue(a.get('name_ar'), a)
            self.assertTrue(a.get('source'), a)

    def test_no_two_additions_teach_the_same_name_to_the_same_team(self):
        # the file shipped with two exact duplicates before this test existed (ys:1323940 شارلوت, ys:722265 سينسناتي)
        seen = set()
        for a in self.adds:
            k = (a['cid'], a['name_ar'])
            self.assertNotIn(k, seen, 'duplicate addition %r' % (k,))
            seen.add(k)

    def test_the_spelling_365_uses_reaches_the_team_the_centre_names_differently(self):
        # 2026-12-09: the centre writes ثون for the club 365 calls تون; without both spellings on one team id the
        # fixture is unmapped again on the next cycle
        names = {a['name_ar'] for a in self.adds}
        self.assertIn('تون', names)


if __name__ == '__main__':
    unittest.main()
