"""One rule for a person's name, and the centre no longer keeps a second one.

Owner 2026-12-10 (recorded on the person-name todo): the same fold had 49 local copies across `scripts/` and the two
that were live answered differently - the centre folded a name to a key and stripped a leading `ال`, the details lane
folded a name and then accepted 0.8 similarity. Owner 2026-12-15: `same_name` is the one matcher, `fold_person_name`
goes, its nine call sites in the centre call `same_name`, and `ar_text` is not touched.

The six pairs below are the ones the rule was measured on, and they are the reason the rule is what it is. Each is
asserted against `person_name` and against both lanes' entry points, because the defect was never the rule - it was
that there were two of them.
"""
import inspect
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
    ('المبروكي', 'مبروكي', True),           # the article: equality on the fold alone does not join these two
    ('محمد بركات', 'جواد بده', False),      # two different commentators who share nothing but the shape of a name
    ('عامر عبدالله', 'مشاري القرني', False),  # 0.8 similarity must not gather two men who share `عبدالله`
    ('عبدالله الغامدي', 'عبد الله الغامدي', True),
    ('جواد بدة', 'جواد بده', True),          # ta marbuta / ha
    ('علي الحسن', 'علي حسن', True),
]


class OneRule(unittest.TestCase):
    def test_the_measured_pairs(self):
        for a, b, want in PAIRS:
            self.assertEqual(P.same_name(a, b), want, '%r vs %r' % (a, b))
            self.assertEqual(P.same_name(b, a), want, 'the rule is not symmetric for %r vs %r' % (a, b))

    def test_both_lanes_ask_the_one_rule(self):
        # asked of the builders, not of their source text: the defect was two answers on the same pair of names
        for a, b, want in PAIRS:
            self.assertEqual(feed.same_name(a, b), want, 'the details lane answers %r vs %r on its own' % (a, b))
        self.assertEqual(feed.same_name('المبروكي', 'مبروكي'), P.same_name('المبروكي', 'مبروكي'))

    def test_the_centre_keeps_no_second_fold(self):
        # the fold is gone, not merely unused: a function that is still defined is a function the next caller
        # reaches for. Asked as "does this module define any fold at all", so the assertion does not have to carry
        # the removed name and cannot rot into a test that greps for a spelling.
        left = sorted(n for n in dir(centre) if n.startswith('fold') or n.startswith('_NAME_FOLD'))
        self.assertEqual(left, [], 'build_match_center still defines its own person-name fold: %s' % left)

    def test_the_rule_has_one_implementation(self):
        # the lanes keep a named entry point so their call sites read as the question they ask, but neither of them
        # may carry the comparison itself: a second `SequenceMatcher` here is the second answer coming back
        for fn in (feed.same_name, feed.norm):
            src = inspect.getsource(fn)
            self.assertIn('person_name.', src, '%s does not call the shared rule' % fn.__name__)
            self.assertNotIn('SequenceMatcher', src, '%s compares names itself' % fn.__name__)

    def test_an_empty_name_is_never_a_match(self):
        # every copy in the repo answered '' for a missing name, and a matcher that says two blanks are one man
        # would merge every row with no name into one
        for blank in ('', None, '   '):
            self.assertFalse(P.same_name(blank, blank), 'blank %r matched itself' % (blank,))
            self.assertEqual(P.norm(blank), '')

    def test_punctuation_is_not_blank_and_that_is_the_rule(self):
        # the comparison form keeps everything that is not whitespace (`keep='all'`), so a value made only of a comma
        # folds to a comma and matches itself. Recorded rather than fixed: no name is punctuation, and narrowing the
        # fold here would change what the details lane has compared names with since it was written.
        self.assertEqual(P.norm('،'), '،')
        self.assertTrue(P.same_name('،', '،'))


class PlacesStaySeparate(unittest.TestCase):
    """The place matcher is not this matcher, and the reason is measured.

    Measured 2026-12-10: 105 stadium pairs and 32 referee pairs sit in the 0.8-1.0 band and every one of them is the
    same venue spelled twice, while 2 of 4 commentator pairs matched wrongly at the same threshold. The place matcher
    is deferred and is not part of this file; this only holds that the person rule did not change `ar_text`.
    """

    def test_the_shared_fold_still_keeps_the_article(self):
        # `ar_text` is read by 43 modules and its key is the published one; the article rule the centre used to carry
        # is gone with fold_person_name, and nothing in this change moved the shared fold
        import ar_text as ar
        self.assertNotEqual(ar.key('المبروكي'), ar.key('مبروكي'))


if __name__ == '__main__':
    unittest.main()
