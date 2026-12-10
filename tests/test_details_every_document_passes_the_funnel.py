"""No document is published without passing the funnel, carried or built this cycle.

The funnel runs over `docs` - the documents this cycle built - and a carried row keeps the file the last build wrote,
so every rule in the funnel stops reaching the row the day it is carried. Measured on the served set at
2026-12-10T10:15:12Z: after the rule "a stop may not name a field the document publishes" shipped, 13 documents still
named a field they publish, and all 13 were written on 2026-12-09T22:57:18Z - carried rows that never passed it.

So the same passes run over the carried set here, and a document a pass changed is handed to the write loop. A
document no pass touched is not rewritten: rewriting it would stamp a frozen file as fresh.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as b  # noqa: E402


class ThePassesAreOnePlace(unittest.TestCase):
    def test_the_funnel_and_the_carried_loop_call_the_same_function(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        self.assertEqual(source.count('def _document_passes('), 1)
        self.assertEqual(source.count('_document_passes(_mk, _doc)'), 3)  # the definition and its two callers

    def test_the_carried_loop_runs_before_the_write_loop(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        carried = source.index('for _mk in carried:')
        self.assertLess(source.index('for _mk, _doc in docs.items():'), carried)
        self.assertLess(carried, source.index('for mk, doc in docs.items():'))

    def test_a_carried_document_is_only_rewritten_when_a_pass_changed_it(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        tail = source[source.index('carried_through_funnel = 0'):]
        self.assertIn('if json.dumps(_doc, sort_keys=True, ensure_ascii=False) == _before:', tail)
        self.assertIn('continue', tail)
        self.assertLess(tail.index('== _before'), tail.index('docs[_mk] = _doc'))


class TheRuleItCarries(unittest.TestCase):
    def test_a_carried_document_whose_stop_names_a_published_field_is_changed_by_the_pass(self):
        doc = {'match_key': 'k', 'h2h': {'no_meetings_ar': 'مفيش مواجهات سابقة'},
               'stopped': {'fields': ['h2h.no_meetings_ar'], 'reason': 'x'}}
        before = json.dumps(doc, sort_keys=True, ensure_ascii=False)
        b.stop_names_a_field_the_document_publishes(doc)
        self.assertNotEqual(json.dumps(doc, sort_keys=True, ensure_ascii=False), before)
        self.assertNotIn('stopped', doc)

    def test_a_clean_carried_document_is_not_changed(self):
        doc = {'match_key': 'k', 'h2h': {'no_meetings_ar': 'x'}, 'stopped': {'fields': ['form'], 'reason': 'x'}}
        before = json.dumps(doc, sort_keys=True, ensure_ascii=False)
        b.stop_names_a_field_the_document_publishes(doc)
        self.assertEqual(json.dumps(doc, sort_keys=True, ensure_ascii=False), before)


if __name__ == '__main__':
    unittest.main()
