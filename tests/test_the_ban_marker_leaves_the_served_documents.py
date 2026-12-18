#!/usr/bin/env python3
"""A served match document loses the old ban's placeholder, and keeps the fact it was carrying as a state.

Owner 2026-12-18 (parent 08:55 EET). `publish_guard.BANNED_HOSTS` is empty, so nothing is forbidden, and a document
that still says `not_permitted_source` is describing a decision that was cancelled. The feed strips it at the write,
but a carried document never passes the build again: measured on origin/main at 06:46Z, **124 of 1,375** documents
carried it in **1,664** `stats.rows[].sources[]` entries, every one of them with the placeholder in BOTH `source` and
`url`.

What a reader needs to know is not "forbidden" but "the source named no page": `source_url_state:
absent_no_page_named`, the same word `match_h2h.json` uses, so both files speak one vocabulary. A document with no
marker is not rewritten, so the served bytes of the other 1,251 documents stay exactly as they are.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import clear_the_ban_marker_from_the_served_details as C  # noqa: E402
import guard_no_marker_for_a_rule_that_is_gone as G  # noqa: E402
import publish_guard  # noqa: E402


def _doc():
    return {'match_key': '2026-12-02|12:15|ys:165255|ys:4397',
            'stats': {'rows': [{'name': 'x',
                                'sources': [{'source': publish_guard.NOT_PERMITTED_SOURCE,
                                             'url': publish_guard.NOT_PERMITTED_SOURCE}],
                                'value_source_banned_host': 'example.test'}]}}


class TheMarkerBecomesAState(unittest.TestCase):
    def test_the_placeholder_becomes_absent_no_page_named(self):
        doc = _doc()
        counts = C.clear(doc)
        self.assertEqual(counts['entries'], 1)
        self.assertEqual(counts['residue'], 1)
        entry = doc['stats']['rows'][0]['sources'][0]
        self.assertEqual(entry['url'], '')
        self.assertEqual(entry['source'], '')
        self.assertEqual(entry['source_url_state'], 'absent_no_page_named')
        self.assertEqual(entry['source_state'], 'not_named')
        self.assertNotIn('value_source_banned_host', doc['stats']['rows'][0])
        self.assertNotIn('not_permitted_source', json.dumps(doc, ensure_ascii=False))

    def test_a_clean_document_is_not_touched(self):
        doc = {'stats': {'rows': [{'sources': [{'source': 'fotmob', 'url': 'https://x.test/1'}]}]}}
        self.assertEqual(C.clear(doc), {'entries': 0, 'residue': 0, 'drops': 0, 'colour': 0, 'photo': 0,
                                          'restore_failed': 0, 'unrecorded': 0, 'already_failed': 0},
                         'a clean document answers with zeros on every count, the drop records included')

    def test_the_guard_that_watches_it_fails_before_and_passes_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'doc.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(_doc(), fh, ensure_ascii=False)
            self.assertNotEqual(G.main([path]), 0, 'the guard passed a document that carries the placeholder')
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
            C.clear(doc)
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False)
            self.assertEqual(G.main([path]), 0)




class TheLaneAndTheGuardAreWired(unittest.TestCase):
    """A pass nobody runs, and a guard nobody calls, are the two ways this comes back.

    Owner 2026-12-18 (parent 09:10 EET): the first version of this fix landed at 06:55Z and both workflow lines were
    gone from main by 07:12Z - two commits rewrote those files from a base that did not carry them. The marker came
    back into 124 documents on the 07:04Z details cycle, which ran the workflow as it was. So the wiring is asserted
    here: a rewrite that drops the line fails the suite instead of quietly re-opening the hole.
    """

    def test_the_details_lane_runs_the_pass(self):
        path = os.path.join(ROOT, '.github', 'workflows', 'refresh-match-details.yml')
        with open(path, encoding='utf-8') as fh:
            body = '\n'.join(ln for ln in fh.read().splitlines() if not ln.strip().startswith('#'))
        self.assertIn('scripts/clear_the_ban_marker_from_the_served_details.py --write', body)

    def test_the_guards_lane_checks_the_centre_the_stats_and_the_documents(self):
        path = os.path.join(ROOT, '.github', 'workflows', 'guards.yml')
        with open(path, encoding='utf-8') as fh:
            body = '\n'.join(ln for ln in fh.read().splitlines() if not ln.strip().startswith('#'))
        self.assertIn('guard_no_marker_for_a_rule_that_is_gone.py match_center.json match_stats.json', body)
        self.assertIn('guard_no_marker_for_a_rule_that_is_gone.py match_details/*.json', body)


if __name__ == '__main__':
    unittest.main()
