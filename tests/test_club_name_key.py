"""One club key, and the three answers it is allowed to give - same, ambiguous, different.

Owner 2026-12-09 (parent 09:00): 277 of the 459 "the table has no such club" rows were the same club spelled
another way, so the comparison was the defect. These assertions pin the fold, the refusal (a bare name plus a
nationality is ambiguous, not a guess) and the boundary that «الأهلي» and «شباب الأهلي» are two clubs.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS)

import club_name_key as K  # noqa: E402


class TheClubTypeWordsAreNotTheClub(unittest.TestCase):
    def test_newcastle_and_newcastle_united_are_one_club(self):
        self.assertEqual(K.compare('نيوكاسل', 'نيوكاسل يونايتد'), K.SAME)
        self.assertEqual(K.key('نيوكاسل'), K.key('نيوكاسل يونايتد'))

    def test_tottenham_and_tottenham_hotspur_are_one_club(self):
        self.assertEqual(K.compare('توتنهام', 'توتنهام هوتسبر'), K.SAME)

    def test_the_table_spelling_of_wanderers_is_the_centre_spelling(self):
        # The published table carries «بولتون وانديررز»; the centre carries «بولتون واندررز». One club, and the
        # typo in the table is not something this key is allowed to hide - it only has to stop calling it a
        # missing club.
        self.assertEqual(K.compare('بولتون واندررز', 'بولتون وانديريرز'), K.SAME)
        self.assertEqual(K.compare('بولتون واندررز', 'بولتون وانديررز'), K.SAME)

    def test_fc_is_dropped_as_a_pair_and_a_lone_si_is_not(self):
        self.assertEqual(K.compare('برشلونة إف سي', 'برشلونة'), K.SAME)
        self.assertEqual(K.compare('برشلونة FC', 'برشلونة'), K.SAME)
        # A club whose own name contains «سي» keeps it: dropping single letters would merge clubs.
        self.assertNotEqual(K.key('سي إس صفاقس'), K.key('إس صفاقس'))


class TheFoldIsSpellingNotIdentity(unittest.TestCase):
    def test_hamza_forms_are_one_letter(self):
        self.assertEqual(K.compare('الأهلي', 'الاهلي'), K.SAME)
        self.assertEqual(K.compare('الإسماعيلي', 'الاسماعيلي'), K.SAME)

    def test_tashkeel_is_pronunciation(self):
        self.assertEqual(K.compare('العُماني', 'العماني'), K.SAME)

    def test_taa_marbuta_and_yaa(self):
        self.assertEqual(K.compare('الوحدة', 'الوحده'), K.SAME)
        self.assertEqual(K.compare('المصري', 'المصرى'), K.SAME)

    def test_word_order_does_not_matter(self):
        self.assertEqual(K.compare('ريال مدريد', 'مدريد ريال'), K.SAME)

    def test_a_club_named_only_by_a_club_word_keeps_its_name(self):
        # «يونايتد» is a club's whole name in the published files. Dropping it would key the club to nothing.
        self.assertEqual(K.key('يونايتد'), 'يونايتد')
        self.assertEqual(K.compare('يونايتد', 'يونايتد إف سي'), K.SAME)
        self.assertNotEqual(K.key('يونايتد'), '')

    def test_a_name_that_says_nothing_keys_empty(self):
        for empty in (None, '', '   ', 'إف سي'):
            self.assertEqual(K.key(empty), '', repr(empty))
            self.assertEqual(K.compare(empty, 'الأهلي'), K.DIFFERENT, repr(empty))


class TheKeyRefusesToGuess(unittest.TestCase):
    def test_ahly_and_shabab_ahly_are_two_clubs(self):
        # «شباب» is a name word, not a qualifier, so it never folds away.
        self.assertEqual(K.compare('الأهلي', 'شباب الأهلي'), K.DIFFERENT)
        self.assertEqual(K.compare('شباب الأهلي', 'شباب الأهلي دبي'), K.AMBIGUOUS)

    def test_the_saudi_collision_is_ambiguous_not_a_guess(self):
        # Two clubs are called «الشباب». A bare name plus a nationality is a question for someone who knows which
        # fixture this is, so the answer is ambiguous in both directions.
        self.assertEqual(K.compare('الشباب', 'الشباب السعودي'), K.AMBIGUOUS)
        self.assertEqual(K.compare('الشباب السعودي', 'الشباب'), K.AMBIGUOUS)
        self.assertNotEqual(K.compare('الشباب', 'الشباب السعودي'), K.SAME)

    def test_a_qualifier_never_makes_two_qualified_names_the_same(self):
        self.assertEqual(K.compare('الأهلي المصري', 'الأهلي السعودي'), K.DIFFERENT)
        self.assertEqual(K.compare('الأهلي المصري', 'الأهلي'), K.AMBIGUOUS)

    def test_collisions_lists_every_key_more_than_one_id_claims(self):
        by_id = {
            'ys:101605': 'شباب الأهلي',
            'ys:101745': 'شباب الاهلي',
            'ys:179097': 'شباب الأهلي دبي',
            'ys:2530': 'شباب الأهلي',
            'ys:61224503': 'شباب الأهلى',
            'ys:1': 'ريال مدريد',
        }
        found = K.collisions(by_id)
        self.assertEqual(list(found), [K.key('شباب الأهلي')])
        # Four ids answer to the bare name; the fifth is qualified with a city and is a name of its own, which is
        # the case the key must not fold away.
        self.assertEqual(len(found[K.key('شباب الأهلي')]), 4)
        self.assertNotIn('ys:179097', found[K.key('شباب الأهلي')])
        self.assertNotEqual(K.key('شباب الأهلي دبي'), K.key('شباب الأهلي'))


class ItIsOneFunctionWaitingForOneCaller(unittest.TestCase):
    """The module is standalone until the centre becomes the single source of a club name.

    Both assertions below are the point of the change, not decoration: a key imported by two builders is two
    copies of the rule again, and a key that reads the repo or the network cannot be called from a comparison
    without dragging the file it read into the answer. When the centre lands as the one caller, the second test
    changes to name that one importer - and nothing else may join it.
    """

    def test_it_imports_nothing_from_this_repo(self):
        src = open(os.path.join(SCRIPTS, 'club_name_key.py'), encoding='utf-8').read()
        imports = re.findall(r'^\s*(?:import|from)\s+([\w.]+)', src, re.M)
        self.assertEqual(sorted(imports), ['re', 'unicodedata'])

    def test_no_builder_imports_it_yet(self):
        users = []
        for name in sorted(os.listdir(SCRIPTS)):
            if not name.endswith('.py') or name == 'club_name_key.py':
                continue
            with open(os.path.join(SCRIPTS, name), encoding='utf-8') as f:
                if 'club_name_key' in f.read():
                    users.append(name)
        self.assertEqual(users, [])


if __name__ == '__main__':
    unittest.main()
