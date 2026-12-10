import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as B  # noqa: E402
import unmapped_coverage as U  # noqa: E402

ROW = {'home_ar': 'إيبيريا', 'away_ar': 'ريد ستار بلغراد', 'kickoff_utc': '2026-12-10T17:45:00+00:00',
       'competition_ar': 'دوري المؤتمر الأوروبي'}


class TestListingNotRead(unittest.TestCase):
    """A listing we never read is not a source that carries nothing.

    The builder writes `days[day] = []` when the fetch for that day raises, and `classify` read
    that empty list as `source_does_not_cover` - "the day listing is empty, so it carries no game of any kind". The
    source never answered; the claim is about the source. The two cases must not share a word.
    """

    def test_a_failed_fetch_is_not_a_coverage_verdict(self):
        got = U.classify(ROW, [], aliases={}, listing_read=False)
        self.assertEqual(got['coverage'], 'listing_not_read')
        self.assertIn('was not read', got['coverage_evidence'])
        # the sentence must not name the source: it was never reached
        self.assertNotIn('carries no game', got['coverage_evidence'])

    def test_a_listing_that_answered_with_nothing_is_still_a_coverage_verdict(self):
        # the other world: the request came back and the day carried no game at all
        got = U.classify(ROW, [], aliases={}, listing_read=True)
        self.assertEqual(got['coverage'], 'source_does_not_cover')

    def test_the_two_worlds_never_share_a_value(self):
        read = U.classify(ROW, [], aliases={}, listing_read=True)['coverage']
        unread = U.classify(ROW, [], aliases={}, listing_read=False)['coverage']
        self.assertNotEqual(read, unread)

    def test_a_verified_pair_does_not_need_the_listing(self):
        aliases = {U.key('إيبيريا', 'ريد ستار بلغراد'): {
            'home_ar': 'إيبيريا', 'away_ar': 'ريد ستار بلغراد', 'source_home_ar': 'سابورتالو',
            'source_away_ar': 'ريد ستار بلغراد', 'source_kickoff_utc': '2026-12-10T17:45:00+00:00',
            'verified_at': '2026-12-09'}}
        got = U.classify(ROW, [], aliases=aliases, listing_read=False)
        self.assertEqual(got['coverage'], 'name_variant')


class TestUnclassifiedIsItsOwnWord(unittest.TestCase):
    """A row the classifier could not place must not publish the matcher's sentence.

    The sentence "no game at that kickoff with both names matching" reads as a fault in our names. When the classifier
    says `unclassified`, no name was shown to disagree - the row says so instead of borrowing a verdict.
    """

    def test_unclassified_does_not_fall_through_to_the_sentence(self):
        got = B._reason_class('no game at that kickoff with both names matching', 'unclassified')
        self.assertEqual(got, 'unclassified')

    def test_the_sentence_still_wins_when_there_is_no_coverage_verdict(self):
        # unchanged: with no verdict at all the matcher's own words are all there is
        got = B._reason_class('no game at that kickoff with both names matching', None)
        self.assertEqual(got, 'names_disagree_at_kickoff')

    def test_listing_not_read_is_its_own_class(self):
        got = B._reason_class('no game at that kickoff with both names matching', 'listing_not_read')
        self.assertEqual(got, 'listing_not_read')


class TestTheBuilderKeepsTheTwoApart(unittest.TestCase):
    """The builder has to hand the read state to the classifier, or neither fix reaches the published row."""

    def test_a_failed_listing_is_recorded_and_passed_on(self):
        with open(os.path.join(ROOT, 'scripts', 'build_expected_lineups.py'), encoding='utf-8') as f:
            body = f.read()
        self.assertIn('unread_days.add(day)', body)
        self.assertIn('listing_read=day not in unread_days', body)


if __name__ == '__main__':
    unittest.main()
