"""The referee-crew reader has to read the page it is actually given.

Parent 2026-12-18 07:05 Cairo. On the file as it stands (`scripts/read_youm7_referee_crews.py` at `a31e1f5c8`) the
reader reads **two** crews from the two stories below; after the reading changes it reads **five**. Both numbers are
measured in this test, not asserted from memory: the previous shapes are written out below as OLD_CHARGE/OLD_FIXTURE
and run over the same text the new reader runs over.

The two fixtures are the pages themselves, saved on 2026-12-18T07:06Z so the test does not depend on the page staying
still:
  tests/fixtures/youm7_7659586_2026-12-17.txt   «الكشف عن حكام مباريات الجمعة فى الجولة السابعة عشرة بدوري»
  tests/fixtures/youm7_7656981_2026-12-15.txt   «لجنة الحكام تعلن أطقم إدارة مباريات الأربعاء في الجولة الـ11»

What changed, and why the page forced it:
  * the pair is joined with «مع» as often as with a waw, and the noun is «لقاء»/«مواجهة» as often as «مباراة»;
  * four crews arrive as «لطاقم تحكيم (يضم|بقيادة) NAME حكمًا للساحة» with no «الحكم» before the name;
  * one arrives as «يتولى الحكم NAME قيادة اللقاء تحكيميًا» with no «حكمًا للساحة» at all;
  * a headline is about referees by a whole word: «إحكام» is not «حكام».

This file carries no carry-forward test: `carry_forward()` is already on main and owns its own.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import read_youm7_referee_crews as R

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
STORY_17 = os.path.join(FIXTURES, 'youm7_7659586_2026-12-17.txt')
STORY_15 = os.path.join(FIXTURES, 'youm7_7656981_2026-12-15.txt')

# the reader as it stood before these changes, written out so the before number is measured and not remembered
OLD_CHARGE = re.compile(r'(?:إلى\s+)?(?:ال)?حكم\s+([\u0600-\u06ff]+(?:\s+[\u0600-\u06ff]+){0,3}?)\s+حكم(?:ا|ًا|اً)\s+للساحة')
OLD_FIXTURE = re.compile(r'مباراة\s+([\u0600-\u06ff][\u0600-\u06ff\s]{1,40}?)\s+و([\u0600-\u06ff][\u0600-\u06ff\s]{0,40}?)\s*([' + R.STOP + r']|$)')


def _read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def _old_crews(text):
    """The previous reader, shape for shape: one charge pattern, one waw-only pair."""
    out = []
    for m in OLD_CHARGE.finditer(text):
        name = m.group(1).strip()
        if not name or len(name.split()) > 3:
            continue
        pairs = list(OLD_FIXTURE.finditer(text[:m.start()]))
        if not pairs:
            continue
        a, b = pairs[-1].group(1).strip(), pairs[-1].group(2).strip()
        a = re.sub(r'^(?:إدارة|ادارة)\s+', '', a).strip()
        if len(a.split()) > R.MAX_NAME_WORDS or len(b.split()) > R.MAX_NAME_WORDS:
            continue
        b = re.sub(r'\s*لل$', '', b).strip()
        a = re.sub(r'\s*لل$', '', a).strip()
        if a and b and a != b:
            out.append((name, a, b))
    return out


class TheReaderReadsThePageItIsGiven(unittest.TestCase):
    def test_before_the_change_the_two_stories_gave_two_crews(self):
        got = _old_crews(_read(STORY_17)) + _old_crews(_read(STORY_15))
        self.assertEqual(len(got), 2, 'the measured before number: 0 from 17 December and 2 from 15 December')
        self.assertEqual([g[0] for g in got], ['محمد عباس قابيل', 'عبد الرحمن صالح'])

    def test_after_the_change_the_two_stories_give_five_crews(self):
        got = R.crews_in(_read(STORY_17)) + R.crews_in(_read(STORY_15))
        self.assertEqual(len(got), 5, 'the measured after number: 3 from 17 December and 2 from 15 December')
        names = [g[0] for g in got]
        for name in ('محمد العتباني', 'عمرو عابدين العطار', 'عمر شلبي', 'محمد عباس قابيل', 'عبد الرحمن صالح'):
            self.assertIn(name, names)

    def test_the_crews_the_new_reader_finds_are_on_the_fixtures_they_belong_to(self):
        pairs = {(h, a) for _n, h, a in R.crews_in(_read(STORY_17))}
        self.assertEqual(pairs, {('الترسانة', 'الإسماعيلي'), ('المنصورة', 'بروكسي'), ('وي', 'ميجاسبورت')})
        pairs15 = {(h, a) for _n, h, a in R.crews_in(_read(STORY_15))}
        self.assertEqual(pairs15, {('المقاولون العرب', 'مودرن سبورت'), ('إنبي', 'طلائع الجيش')})


class TheShapesThePageUses(unittest.TestCase):
    def test_a_fixture_joined_with_me_is_read(self):
        pairs = {(h, a) for _n, h, a in R.crews_in(_read(STORY_17))}
        self.assertIn(('وي', 'ميجاسبورت'), pairs)

    def test_a_fixture_joined_with_waw_is_still_read(self):
        pairs = {(h, a) for _n, h, a in R.crews_in(_read(STORY_15))}
        self.assertIn(('إنبي', 'طلائع الجيش'), pairs)

    def test_a_crew_introduced_by_a_crew_phrase_names_its_referee(self):
        names = [n for n, _h, _a in R.crews_in(_read(STORY_17))]
        self.assertIn('عمر شلبي', names)
        self.assertIn('محمد العتباني', names)

    def test_a_crew_that_leads_the_match_names_its_referee(self):
        self.assertIn('عمرو عابدين العطار', [n for n, _h, _a in R.crews_in(_read(STORY_17))])

    def test_the_old_shape_still_names_its_referee(self):
        names = [n for n, _h, _a in R.crews_in(_read(STORY_15))]
        self.assertIn('محمد عباس قابيل', names)
        self.assertIn('عبد الرحمن صالح', names)

    def test_a_headline_about_the_referees_is_a_crew_story(self):
        self.assertTrue(R.is_a_crew_title('الكشف عن حكام مباريات الجمعة فى الجولة السابعة عشرة بدوري المحترفين'))
        self.assertTrue(R.is_a_crew_title('لجنة الحكام تعلن أطقم إدارة مباريات الأربعاء'))

    def test_a_longer_word_that_contains_the_letters_is_not(self):
        self.assertFalse(R.is_a_crew_title('ضبط شاحنة محملة بالأسمنت دون إحكام ربطها بالطريق الدائري'))


if __name__ == '__main__':
    unittest.main()
