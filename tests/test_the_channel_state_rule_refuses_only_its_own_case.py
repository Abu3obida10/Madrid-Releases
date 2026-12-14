"""The channel_state rule refuses the contradiction it names, and nothing else.

Owner 2026-12-14 (parent): "موافق على تضييق قاعدة channel_state - بس بشرط إثبات إنها لسه بتمسك الحالة اللي اتعملت
عشانها." Two cases are asserted here: the case the rule exists for still stops, and a state that is still true of a
replaced channel line passes. If the first ever stops failing, the guard was loosened rather than narrowed.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import derived_fields as d  # noqa: E402


def _docs(old_channel, old_state, new_channel, new_state):
    prev = {'matches': [{'match_key': 'k', 'channel_ar': old_channel, 'channel_state': old_state}]}
    cur = {'matches': [{'match_key': 'k', 'channel_ar': new_channel, 'channel_state': new_state}]}
    return prev, cur


class TheRuleStillCatchesWhatItWasBuiltFor(unittest.TestCase):
    def test_a_state_that_calls_the_channel_none_beside_a_line_that_appeared_still_stops(self):
        prev, cur = _docs(None, 'not_read', 'بي إن سبورت HD', 'not_read')
        rows = d.stuck(prev, cur, channels={})
        self.assertIn(('k', 'channel_state'), [(r[0], r[1]) for r in rows])

    def test_every_no_channel_word_is_caught(self):
        for word in ('not_read', 'no_source_page', 'not_announced_yet', 'source_has_no_broadcaster'):
            prev, cur = _docs(None, word, 'بي إن سبورت HD', word)
            rows = d.stuck(prev, cur, channels={})
            self.assertTrue([r for r in rows if r[1] == 'channel_state'], 'word %r escaped' % word)

    def test_a_state_that_is_still_true_of_a_replaced_channel_line_passes(self):
        prev, cur = _docs('بي إن سبورت HD', 'announced', 'ثمانية 1', 'announced')
        rows = d.stuck(prev, cur, channels={})
        self.assertEqual([], [r for r in rows if r[1] == 'channel_state'])

    def test_a_state_that_never_said_none_beside_a_line_that_appeared_passes(self):
        prev, cur = _docs(None, 'announced', 'بي إن سبورت HD', 'announced')
        rows = d.stuck(prev, cur, channels={})
        self.assertEqual([], [r for r in rows if r[1] == 'channel_state'])


    def test_the_kind_is_judged_against_the_url_not_against_the_old_row(self):
        prev = {'matches': [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://www.ysscores.com/ar/match/1/a', 'source_kind': 'match_page'}}]}
        cur = {'matches': [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://www.ysscores.com/ar/match/2/b', 'source_kind': 'match_page'}}]}
        self.assertEqual([], [r for r in d.stuck(prev, cur, channels={}, kind_of=lambda u: 'match_page')
                              if r[1].endswith('source_kind')])

    def test_a_kind_the_url_does_not_imply_still_stops(self):
        prev = {'matches': [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://www.ysscores.com/ar/match/1/a', 'source_kind': 'list_page'}}]}
        cur = {'matches': [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://www.ysscores.com/ar/match/2/b', 'source_kind': 'list_page'}}]}
        rows = [r for r in d.stuck(prev, cur, channels={}, kind_of=lambda u: 'match_page')
                if r[1].endswith('source_kind')]
        self.assertEqual(1, len(rows))

    def test_with_no_kind_function_the_rule_still_uses_the_strict_comparison(self):
        prev = {'matches': [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://a/1', 'source_kind': 'match_page'}}]}
        cur = {'matches': [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://a/2', 'source_kind': 'match_page'}}]}
        rows = [r for r in d.stuck(prev, cur, channels={}) if r[1].endswith('source_kind')]
        self.assertEqual(1, len(rows))


if __name__ == '__main__':
    unittest.main()
