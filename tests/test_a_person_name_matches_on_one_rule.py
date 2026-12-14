"""One rule for a person's name: the two live helpers answer the same question the same way.

Owner 2026-12-10 (recorded on the person-name todo): the same fold had 49 local copies across `scripts/` and the
two that were live answered differently - the centre folded a name to a key and stripped a leading `ال`, the details
lane folded a name and then accepted 0.8 similarity. Nothing in the repo said which answer was the repo's.

The six pairs below are the ones the rule was measured on that day, and they are the reason the rule is what it is:
it joins the spellings a reader reads as one man and it refuses the two pairs that a bar alone gets wrong. Each one
is asserted against `person_name` and against both helpers, because the defect was never the rule - it was that
there were two of them.
"""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as centre  # noqa: E402
import build_match_details_feed as feed  # noqa: E402
import person_name as P  # noqa: E402

# (a, b, are they one man?) - the measured set.
PAIRS = [
    ('المبروكي', 'مبروكي', True),           # the article: `ar_text.name_key` alone does not join these two
    ('محمد بركات', 'جواد بده', False),      # two different commentators who share nothing but the shape of a name
    ('عامر عبدالله', 'مشاري القرني', False),  # 0.8 similarity must not gather two men who share `عبدالله`
    ('عبدالله الغامدي', 'عبد الله الغامدي', True),
    ('جواد بدة', 'جواد بده', True),          # ta marbuta / ha
    ('علي الحسن', 'علي حسن', True),
]


class OneRule(unittest.TestCase):
    def test_the_measured_pairs(self):
        for a, b, want in PAIRS:
            self.assertEqual(P.same_person(a, b), want, '%r vs %r' % (a, b))
            self.assertEqual(P.same_person(b, a), want, 'the rule is not symmetric for %r vs %r' % (a, b))

    def test_the_two_live_helpers_are_the_one_rule(self):
        # asked of the builders, not of their source text: the defect was two answers on the same pair of names
        for a, b, want in PAIRS:
            self.assertEqual(centre.fold_person_name(a) == centre.fold_person_name(b),
                             P.person_key(a) == P.person_key(b),
                             'the centre folds %r / %r differently from the shared rule' % (a, b))
            self.assertEqual(feed.same_person(a, b), want, 'the details lane answers %r vs %r on its own' % (a, b))

    def test_an_empty_name_is_never_a_match(self):
        # every copy in the repo answered '' for a missing name, and a matcher that says two blanks are one man
        # would merge every row with no name into one
        for blank in ('', None, '   ', '،'):
            self.assertFalse(P.same_person(blank, blank), 'blank %r matched itself' % (blank,))
            self.assertEqual(P.person_key(blank), '')

    def test_a_name_that_is_only_the_article_is_not_emptied(self):
        # `الله` is four letters: the article rule must not turn the word into nothing and then match it to a blank
        self.assertEqual(P.person_key('الله'), 'الله')
        self.assertEqual(P.person_key('عبد الله'), 'عبدالله')
        self.assertFalse(P.same_person('الله', ''))


class PlacesStaySeparate(unittest.TestCase):
    """The place matcher is not this matcher, and the reason is measured.

    Measured 2026-12-10: 105 stadium pairs and 32 referee pairs sit in the 0.8-1.0 band and every one of them is the
    same venue spelled twice, while 2 of 4 commentator pairs matched wrongly at the same threshold. So the details
    lane keeps `same_name` for a venue and a referee, and this holds that the two questions stayed two questions.
    """

    def test_the_venue_matcher_is_still_its_own_question(self):
        self.assertIsNot(feed.same_name, feed.same_person)
        # a stadium and a person name the same way: the venue matcher accepts similarity, the person rule reads the
        # article and the fold, and both must answer their own question rather than one replacing the other
        self.assertTrue(feed.same_name('ملعب أولد ترافورد', 'أولد ترافورد'))
        self.assertTrue(feed.same_person('أحمد علي', 'أحمد على'))


if __name__ == '__main__':
    unittest.main()
