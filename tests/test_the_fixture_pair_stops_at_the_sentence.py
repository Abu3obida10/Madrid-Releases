"""The fixture pair stops where its sentence stops, and a name longer than a name is refused, not published.

Owner 2026-12-15 (parent 21:19). Measured on the 15 December story (youm7 7656981): the page ends the clause after
«طلائع الجيش» with a paragraph break, `_text()` collapsed that break to a space, and the pair came out as
`('إنبي', 'طلائع الجيش يشهد ستاد السلام')` - the opening of the next sentence riding on a team name. A referee row
keyed to a team called «طلائع الجيش يشهد ستاد السلام» matches no fixture, so the crew is lost silently and the
record looks empty rather than wrong.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import read_youm7_referee_crews as Y  # noqa: E402

# The sentence as the story prints it, then the break, then the charge.
STORY = ('تشهد إقامة ثلاث مواجهات تجمع المقاولون العرب مع مودرن سبورت، وإنبي مع طلائع الجيش، '
         'والمصري مع غزل المحلة.\n'
         'مباراة إنبي وطلائع الجيش\n'
         'إلى الحكم عبد الرحمن صالح حكما للساحة')


class ThePairStopsAtTheSentence(unittest.TestCase):
    def setUp(self):
        del Y.REFUSED[:]

    def test_the_name_that_swallowed_the_next_sentence_is_gone(self):
        self.assertEqual(Y.crews_in(STORY), [('عبد الرحمن صالح', 'إنبي', 'طلائع الجيش')])

    def test_a_three_word_name_stays_whole(self):
        story = ('مباراة الأهلي بنغازي الليبي وبترول أسيوط\n'
                 'إلى الحكم إبراهيم محمد حكما للساحة')
        self.assertEqual(Y.crews_in(story), [('إبراهيم محمد', 'الأهلي بنغازي الليبي', 'بترول أسيوط')])

    def test_a_pair_with_no_separator_still_parses(self):
        story = 'مباراة زد والسويس بتروجت للحكم محمود بسيونى حكما للساحة'
        self.assertEqual(Y.crews_in(story), [('محمود بسيونى', 'زد', 'السويس بتروجت')])

    def test_a_name_longer_than_a_name_is_refused_with_its_reason(self):
        story = ('مباراة إنبي وطلائع الجيش يشهد ستاد السلام في\n'
                 'إلى الحكم عبد الرحمن صالح حكما للساحة')
        self.assertEqual(Y.crews_in(story), [])
        self.assertEqual(len(Y.REFUSED), 1)
        self.assertEqual(Y.REFUSED[0]['reason'], 'name_longer_than_3_words')
        # the point is the length, not the exact tail: whatever the sentence carried past the name is refused
        self.assertGreater(len(Y.REFUSED[0]['away_ar'].split()), 3)
        self.assertTrue(Y.REFUSED[0]['away_ar'].startswith('طلائع الجيش'))

    def test_a_paragraph_break_survives_the_text_pass(self):
        html = '<p>مباراة إنبي وطلائع الجيش</p><p>يشهد ستاد السلام في تمام</p>'
        self.assertIn('\n', Y._text(html))
        self.assertNotIn('الجيش يشهد', Y._text(html))


if __name__ == '__main__':
    unittest.main()
