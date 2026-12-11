"""A stop explains the fields it names, and nothing else.

`stopped.reasons` is built from `stopped.fields` in one line of `stopped_row`, so the two can only disagree on a
document that stopped in an earlier build and kept its block. Measured on the served 10:15:12Z build: 165 reasons
on 73 documents explained a field their stop did not name - `status_365` on 72 of them, `venue` on 56, `first_read`
on 28. The field was taken out of the stop and its sentence stayed, so the file explained a field it did not hold.

The other half - names this build would not stop a row for - was measured at the same time at 3 names in 1
document, all of them build marks the publishes rule already takes out. It stays because a stop naming something
that is not a loss is a stop this build does not mean, and the rule is one line either way.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b


def stopped(*fields, reasons=None):
    return {'match_key': 'k', 'stopped': {'fields': list(fields), 'reason': b.NESTED_STOP_REASON,
                                          'reasons': dict(reasons or {})}}


class AReasonOnlyExplainsANamedField(unittest.TestCase):

    def test_a_reason_for_a_field_the_stop_does_not_name_goes(self):
        d = stopped('referee', reasons={'referee': 'no source', 'venue': 'a page was read and carried none'})
        gone = b.stop_reasons_explain_its_fields(d)
        self.assertEqual(gone, ['venue'])
        self.assertEqual(d['stopped']['reasons'], {'referee': 'no source'})
        # the sentence that explained the field is written, with the token that says what it says - not a
        # marker naming the record it came out of
        self.assertEqual(d['stopped_removed']['venue'],
                         'not_stated_by_sources: a page was read and carried none')

    def test_every_reason_can_go_and_the_stop_keeps_its_fields(self):
        d = stopped('referee', reasons={'status_365': 'x'})
        b.stop_reasons_explain_its_fields(d)
        self.assertEqual(d['stopped']['fields'], ['referee'])
        self.assertNotIn('reasons', d['stopped'])

    def test_a_stop_that_explains_only_its_fields_is_left_alone(self):
        d = stopped('referee', reasons={'referee': 'no source'})
        before = repr(d)
        self.assertEqual(b.stop_reasons_explain_its_fields(d), [])
        self.assertEqual(repr(d), before)

    def test_a_document_with_no_reasons_says_nothing(self):
        for d in (None, {}, {'stopped': 'x'}, stopped('referee')):
            self.assertEqual(b.stop_reasons_explain_its_fields(d), [], repr(d))


class ANameThisBuildWouldNotStopFor(unittest.TestCase):

    def test_a_build_mark_in_a_stop_is_not_a_loss(self):
        d = stopped('first_read.why', 'referee')
        gone = b.stale_stop_names(d)
        self.assertEqual(gone, ['first_read.why'])

    def test_the_name_goes_and_the_rest_of_the_stop_stays(self):
        d = stopped('first_read.why', 'referee')
        self.assertEqual(b.stop_names_only_losses(d), ['first_read.why'])
        self.assertEqual(d['stopped']['fields'], ['referee'])
        self.assertEqual(d['stopped_removed']['first_read.why'], 'not_a_loss_this_build_stops_for')

    def test_a_stop_of_real_losses_is_left_alone(self):
        d = stopped('referee')
        before = repr(d)
        self.assertEqual(b.stop_names_only_losses(d), [])
        self.assertEqual(repr(d), before)


class ItRunsWhereEveryDocumentPasses(unittest.TestCase):
    """Both passes run inside the one funnel, so a rebuilt, carried or stopped document gets them.

    The pass used to sit in the write loop with its own list of carried documents to load. The funnel became a
    function every document passes through (`_document_passes`), which is the same guarantee with one path instead
    of two - so this asserts the call is inside that function and says nothing about which line comes first.
    """

    def funnel_source(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        start = source.index('def _document_passes(')
        end = source.index('\n    for _mk, _doc in docs.items():', start)
        return source[start:end]

    def test_both_passes_run_inside_the_funnel(self):
        body = self.funnel_source()
        self.assertIn('stop_names_only_losses(_doc)', body)
        self.assertIn('stop_reasons_explain_its_fields(_doc)', body)

    def test_a_carried_document_reaches_the_same_funnel(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        carried = source.index('for _mk in carried:')
        self.assertIn('_document_passes(_mk, _doc)', source[carried:carried + 2000])


if __name__ == '__main__':
    unittest.main()
