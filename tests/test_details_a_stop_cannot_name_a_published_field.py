"""A stop may not name a path the same document publishes a value for.

The stop is built by comparing against the previous document, and a stopped row keeps the block the build that
stopped it wrote. When the field comes back, the document carries the value and the stop still says it has none.

Measured on the served set at 2026-12-10T09:54:14Z: 64 of the 129 stopped documents name at least one path they
publish a value for, 275 names in all - `h2h.no_meetings_ar` on 27 documents, whose block carries the sentence
"مفيش مواجهات سابقة", and `teams.<side>.next_match.date` on 9, whose block carries a date, a competition and a
match url.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as b  # noqa: E402


def doc(fields, h2h=None, next_match=None):
    d = {'match_key': '2026-11-29|16:00|ys:101745|ys:101667',
         'stopped': {'fields': list(fields), 'reason': 'a field the previous build published has no value'}}
    if h2h is not None:
        d['h2h'] = h2h
    if next_match is not None:
        d['teams'] = {'home': {'next_match': next_match}}
    return d


class ANameTheDocumentContradicts(unittest.TestCase):
    def test_a_sentence_the_block_carries_is_not_a_missing_field(self):
        d = doc(['h2h.no_meetings_ar'], h2h={'matches': [], 'no_meetings_ar': 'مفيش مواجهات سابقة'})
        self.assertEqual(b.stop_names_a_field_the_document_publishes(d), ['h2h.no_meetings_ar'])
        self.assertNotIn('stopped', d)
        # nothing is recorded as removed, because nothing was: the path publishes a value. It used to write
        # `the_document_publishes_a_value_at_this_path` here, which read as a reason to anything counting reasons.
        self.assertNotIn('stopped_removed', d)

    def test_a_next_match_the_block_carries_is_not_a_missing_field(self):
        d = doc(['teams.home.next_match.date', 'teams.home.next_match.competition'],
                next_match={'date': '2026-12-20T16:00:00.000Z', 'competition': 'CAF Confed Cup'})
        self.assertEqual(len(b.stop_names_a_field_the_document_publishes(d)), 2)
        self.assertNotIn('stopped', d)

    def test_the_names_that_are_really_missing_stay(self):
        d = doc(['h2h.no_meetings_ar', 'form.home'], h2h={'matches': [], 'no_meetings_ar': 'مفيش مواجهات سابقة'})
        b.stop_names_a_field_the_document_publishes(d)
        self.assertEqual(d['stopped']['fields'], ['form.home'])

    def test_an_empty_value_in_the_document_is_not_a_value(self):
        d = doc(['h2h.no_meetings_ar'], h2h={'matches': [], 'no_meetings_ar': '   '})
        self.assertEqual(b.stop_names_a_field_the_document_publishes(d), [])
        self.assertEqual(d['stopped']['fields'], ['h2h.no_meetings_ar'])

    def test_a_stop_that_names_nothing_missing_is_left_alone(self):
        d = doc(['form.home'], h2h={'matches': []})
        before = repr(d)
        self.assertEqual(b.stop_names_a_field_the_document_publishes(d), [])
        self.assertEqual(repr(d), before)

    def test_a_document_with_no_stop_says_nothing(self):
        for value in (None, {}, {'stopped': 'x'}, {'stopped': {'fields': []}}):
            self.assertEqual(b.stop_names_a_field_the_document_publishes(value), [], repr(value))

    def test_running_twice_changes_nothing_the_second_time(self):
        d = doc(['h2h.no_meetings_ar', 'form.home'], h2h={'matches': [], 'no_meetings_ar': 'مفيش مواجهات سابقة'})
        b.stop_names_a_field_the_document_publishes(d)
        once = repr(d)
        self.assertEqual(b.stop_names_a_field_the_document_publishes(d), [])
        self.assertEqual(repr(d), once)


class ItRunsWhereEveryDocumentPasses(unittest.TestCase):
    def test_the_pass_sits_in_the_funnel_before_the_write(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        # amended when the funnel became one function both the built and the carried documents go through: the call
        # now sits inside `_document_passes`, and what this test pins is that it runs there, before the write.
        passes = source.index('def _document_passes(')
        tail = source[passes:passes + 1200]
        self.assertIn('stop_names_a_field_the_document_publishes(_doc)', tail)
        self.assertLess(passes, source.index('for mk, doc in docs.items():'))


if __name__ == '__main__':
    unittest.main()
