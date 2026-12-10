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


SEEN_IN_THE_FILES = [
    # (the spelling the centre publishes, the spelling the table publishes) - every pair below was read out of the
    # two published files, not invented. Owner 2026-12-09 (parent 09:08): the transliteration map is data, so a new
    # entry arrives with the pair that showed it, and that pair is the entry's test.
    ('نيوكاسل', 'نيوكاسل يونايتد'),
    ('توتنهام', 'توتنهام هوتسبر'),
    ('بولتون واندررز', 'بولتون وانديررز'),
    ('وست بروميتش ألبيون', 'وست بروميتش'),
    ('ديربي كاونتي', 'دربي كاونتي'),
    ('تشارلتون أتليتك', 'تشارلتون اثلتيك'),
    ('إيبسويتش', 'إبسويتش تاون'),
    ('نوتينغهام', 'نوتنجهام فورست'),
    ('نوريتش سيتي', 'نورويتش سيتي'),
    ('ميلوول', 'ميلوال'),
    ('سيلتا فيغو', 'سيلتا فيجو'),
    ('فرايبورغ', 'فرايبورج'),
    ('أوجسبورغ', 'اوغسبورغ'),
    ('هامبورغ', 'هامبورج'),
    ('ستراسبورغ', 'ستراسبورج'),
    ('إلفيرسبيرج', 'إلفيرسبيرغ'),
    ('هارتبرغ', 'هارثبيرغ'),
    ('سيلتك', 'سيلتيك'),
    ('فينيسيا', 'فينيزيا'),
    ('نيميجين', 'نيميخين'),
    ('هيرينفين', 'هيرنفين'),
    ('أوترخت', 'أوتريخت'),
    ('باناثينايكوس', 'باناثينيكوس'),
    ('لوجانو', 'لوغانو'),
    ('تلستار', 'تيلستار'),
    ('غرونينغن', 'غرونينغين'),
    ('يانغ أفريكانز', 'يانج افريكانز'),
    ('أوليسوند', 'أوليسوندس'),
    ('غراتزر', 'غرازير'),
    ('كولومب سبورتيف', 'كولومبي سبورتيف'),
    ('ريد أروز', 'ريد أروس'),
    ('بريميرو دي أجوستو', 'بريميرو دي اوجوستو'),
    ('بيترو أتلتيكو', 'بترو اتليتكو'),
    ('برمنجام', 'برمنغهام'),
    ('سبورتنج براجا', 'سبورتينج براغا'),
]

# Pairs the same read offered as near matches that are NOT the same club. They are here because an automatic map
# would have taken them: the distance between نوتينغهام and توتنهام هوتسبر is small, and لاسك against لانس is
# smaller still.
DIFFERENT_CLUBS = [
    ('نوتينغهام', 'توتنهام هوتسبر'),
    ('لاسك', 'لانس'),
    ('مانشستر سيتي', 'مانشستر يونايتد'),
    ('أتلتيكو مدريد', 'مدريد'),
    ('الأهلي', 'شباب الأهلي'),
    ('ريال مدريد', 'ريال سوسييداد'),
]


class EveryEntryCameFromARow(unittest.TestCase):
    def test_every_pair_seen_in_the_files_is_one_club(self):
        for centre_name, table_name in SEEN_IN_THE_FILES:
            with self.subTest(pair=(centre_name, table_name)):
                self.assertEqual(K.compare(centre_name, table_name), K.SAME)

    def test_every_transliteration_entry_is_covered_by_a_seen_pair(self):
        covered = set()
        for centre_name, table_name in SEEN_IN_THE_FILES:
            covered |= set(K.folded_tokens(centre_name)) & set(K.TRANSLIT)
            covered |= set(K.folded_tokens(table_name)) & set(K.TRANSLIT)
        self.assertEqual(sorted(set(K.TRANSLIT) - covered), [],
                         'entry with no pair that showed it')

    def test_the_near_misses_stay_two_clubs(self):
        for a, b in DIFFERENT_CLUBS:
            with self.subTest(pair=(a, b)):
                self.assertEqual(K.compare(a, b), K.DIFFERENT)

    def test_the_map_is_data_and_a_letter_rule_would_have_merged_these(self):
        # If the module ever replaces TRANSLIT with a per-letter rule, these two assertions are what fails: the
        # letters of نوتينغهام and توتنهام are close, and the clubs are not.
        self.assertEqual(K.compare('نوتينغهام', 'نوتنجهام فورست'), K.SAME)
        self.assertEqual(K.compare('نوتينغهام', 'توتنهام هوتسبر'), K.DIFFERENT)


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

    def test_the_key_has_two_named_importers_and_no_third(self):
        """The centre landed: team_id_fill.py and build_match_details_feed.py, and a third is still two copies.

        2026-12-10 (parent): this guard used to prove that no builder imported the key yet. team_id_fill.py now
        does, which is the state the guard was waiting for, so it names that one importer instead of forbidding
        all of them. The rule has not moved: exactly one builder holds it.

        2026-12-11 (parent): build_match_details_feed.py imports the same module for the same decision - a details
        row matched to a club by the one key - so the count of importers was never the thing to pin: two callers of
        one rule is the rule working. What the guard pins is that the list is closed and named: a third importer is
        a decision to make, not a change to slip in. The re-write check below is the part that catches a second copy.
        """
        users = []
        for name in sorted(os.listdir(SCRIPTS)):
            if not name.endswith('.py') or name == 'club_name_key.py':
                continue
            with open(os.path.join(SCRIPTS, name), encoding='utf-8') as f:
                if 'club_name_key' in f.read():
                    users.append(name)
        self.assertEqual(users, ['build_match_details_feed.py', 'team_id_fill.py'],
                         'two named callers of one key; a third is a decision, not an edit')

    def test_every_importer_calls_the_key_instead_of_carrying_its_own_copy(self):
        """An import that is not called proves nothing, and a caller with its own fold is a second rule."""
        for name, call in (('team_id_fill.py', 'cnk.compare('),
                           ('build_match_details_feed.py', 'club_name_key.compare(')):
            src = open(os.path.join(SCRIPTS, name), encoding='utf-8').read()
            self.assertIn(call, src, '%s decides "same club" with the key, not with a second copy' % name)

    def test_the_one_caller_uses_it_in_the_fill_path(self):
        """An import that nothing calls is not a caller: the fill has to reach the key's compare on its own path."""
        src = open(os.path.join(SCRIPTS, 'team_id_fill.py'), encoding='utf-8').read()
        self.assertIn('cnk.compare(', src, 'the fill decides "same club" with the key, not with a second copy')
        build = open(os.path.join(SCRIPTS, 'build_match_table.py'), encoding='utf-8').read()
        self.assertIn('team_id_fill.lookup(', build, 'the builder reaches the fill through lookup()')
        self.assertIn('def fill_ids(', build, 'and fill_ids is the step that does it')


if __name__ == '__main__':
    unittest.main()
