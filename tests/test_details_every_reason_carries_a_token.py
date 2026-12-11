"""Every reason value opens with a token the app can read, and the sentence behind it stays.

Measured over the 1,454 documents served at 2026-12-11T10:28:23Z: 30,761 of 52,448 reason values opened with a
sentence instead of a token - "the sources read this cycle (filgoal page) do not state first_read at all" and its
siblings. The app reads the token before the colon and prints its own sentence for it; a value that opens with a
sentence has no token, so nine in ten absences on screen said "not available" because the app did not know the
word, not because the source had said nothing.

Two values in that corpus were not reasons at all: `the_document_publishes_a_value_at_this_path` (18,471 values) and
`reason_for_a_field_the_stop_does_not_name` (313), both written by the stop passes into `stopped_removed`. The first
says a path publishes a value, which is the one thing a removal record must not say; the second says where a
sentence came from instead of what it said.

The sentence is the evidence and is never rewritten. The prefix is the one word the app needs.
"""
import glob
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as b  # noqa: E402

DOCS = os.path.join(ROOT, 'match_details')
SENTENCE = 'the sources read this cycle (filgoal page) do not state first_read at all'


class EveryReasonCarriesAToken(unittest.TestCase):
    def test_a_sentence_gets_the_prefix_and_keeps_its_words(self):
        d = {'absent': {'first_read.why': SENTENCE}}
        self.assertEqual(1, b.tokenise_reason_values(d))
        self.assertEqual('not_stated_by_sources: ' + SENTENCE, d['absent']['first_read.why'])

    def test_a_value_that_already_opens_with_a_token_is_not_touched(self):
        d = {'absent': {'h2h': 'no_meetings: the two clubs have never met', 'form': 'no_team_page',
                        'referee': 'not_probed'}}
        self.assertEqual(0, b.tokenise_reason_values(d))
        self.assertEqual('no_meetings: the two clubs have never met', d['absent']['h2h'])
        self.assertEqual('no_team_page', d['absent']['form'])

    def test_a_sentence_that_contains_a_colon_still_has_no_token(self):
        # the first colon is what the app splits on, so a sentence that opens with words is a sentence
        d = {'absent': {'x': 'the page says: no referee on this fixture'}}
        b.tokenise_reason_values(d)
        self.assertTrue(d['absent']['x'].startswith('not_stated_by_sources: the page says: no referee'))

    def test_every_absent_map_is_covered_and_the_sentence_map_is_not(self):
        d = {'absent': {'a': SENTENCE}, 'absent_dropped': {'b': SENTENCE},
             'data_as_of_absent': {'c': SENTENCE}, 'absent_reason': {'a': SENTENCE}}
        self.assertEqual(3, b.tokenise_reason_values(d))
        self.assertEqual(SENTENCE, d['absent_reason']['a'],
                         'absent_reason holds the sentence beside a token that already exists; prefixing it would '
                         'give one reason two tokens')

    def test_the_two_internal_markers_are_dropped_and_a_real_value_is_kept(self):
        d = {'stopped_removed': {'teams.home.city_ar': 'the_document_publishes_a_value_at_this_path',
                                 'venue': 'reason_for_a_field_the_stop_does_not_name',
                                 'h2h': 'not_stated_by_sources: the sources do not state it at all'}}
        self.assertEqual(2, b.drop_internal_stop_markers(d))
        self.assertEqual({'h2h': 'not_stated_by_sources: the sources do not state it at all'}, d['stopped_removed'])

    def test_a_map_left_empty_goes(self):
        d = {'stopped_removed': {'venue': 'the_document_publishes_a_value_at_this_path'}}
        b.drop_internal_stop_markers(d)
        self.assertNotIn('stopped_removed', d)

    def test_the_served_documents_come_out_with_no_tokenless_reason_and_no_marker(self):
        """The documents on disk were written before this code, so the passes run over them here.

        Asserting the file as it stands would test the last build instead of this tree - the same mistake the
        coverage tests avoid by recomputing from `has` and `absent`. What is under test is that one pass of the
        funnel leaves no reason without a token and no internal marker, over every published document.
        """
        files = [f for f in glob.glob(os.path.join(DOCS, '*.json')) if not f.endswith('index.json')]
        self.assertTrue(files, 'no documents to read')
        tokenless, markers = [], []
        for path in files:
            with open(path, encoding='utf-8') as f:
                d = json.load(f)
            b.stop_names_a_field_the_document_publishes(d)
            b.stop_names_only_losses(d)
            b.stop_reasons_explain_its_fields(d)
            b.drop_internal_stop_markers(d)
            b.tokenise_reason_values(d)
            for key in b.REASON_MAPS:
                m = d.get(key)
                if not isinstance(m, dict):
                    continue
                for k, v in m.items():
                    if isinstance(v, str) and not b.reason_has_a_token(v):
                        tokenless.append('%s %s.%s' % (os.path.basename(path), key, k))
            for k, v in (d.get('stopped_removed') or {}).items():
                if str(v).strip() in b.INTERNAL_STOP_MARKERS:
                    markers.append('%s %s' % (os.path.basename(path), k))
        self.assertEqual([], tokenless[:5], '%d reason values with no token' % len(tokenless))
        self.assertEqual([], markers[:5], '%d internal marker values published' % len(markers))


if __name__ == '__main__':
    unittest.main()
