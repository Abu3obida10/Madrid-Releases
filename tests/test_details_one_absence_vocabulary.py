"""There is one vocabulary for a source saying no, and `field_state` reads it.

`CHECKED_ABSENT_REASONS` was a second list beside `SOURCE_ANSWER_TOKENS`, and the two disagreed: it accepted
`goals_missing` and not `goals_published_in_centre`, `scored_match_without_goal_list` or `goals_fewer_than_score`.
Twelve rows on the served index at 2026-12-11T10:28:23Z carried a written source reason in `absent.goals` and were
counted `missing` - the defect counter - for a day. `goals` was the only field in the coverage table with a non-zero
`missing`, and it was not a defect at all.

The history matters more than the fix. On 2026-12-10T11:22Z those rows stopped the publish with
`REFUSED write: coverage lost without a written reason {"goals": ...}`. The repair went into the guard
(`coverage_lost`), which now accepts any row that says why whatever state word it used, and the test beside it names
the tokens. So the rows were let through and the state was never corrected: the alarm was repaired, the cause stayed
in place, and the cause became invisible because the alarm stopped ringing.

These tests assert the property rather than today's rows: every token in `SOURCE_ANSWER_TOKENS` is a checked absence
when the block is absent, every read act is `not_probed`, a loss is a checked absence, and no second list exists.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as b  # noqa: E402

INDEX = os.path.join(ROOT, 'match_details', 'index.json')

# the seven that fell through to `missing`: three on goals, and the four that are waiting to land on a counted field
THE_SEVEN_THAT_FELL_THROUGH = ('goals_published_in_centre', 'scored_match_without_goal_list',
                               'goals_fewer_than_score', 'no_block_for_home_side', 'no_block_for_away_side',
                               'not_applicable', 'not_in_match_stats')


class OneVocabulary(unittest.TestCase):
    def test_every_source_answer_is_a_checked_absence(self):
        self.assertTrue(b.SOURCE_ANSWER_TOKENS)
        for token in sorted(b.SOURCE_ANSWER_TOKENS):
            with self.subTest(token=token):
                self.assertEqual('checked_absent', b.field_state(False, token))
                self.assertEqual('checked_absent', b.field_state(False, token + ': with a sentence after it'))

    def test_the_seven_that_fell_through_are_no_longer_defects(self):
        for token in THE_SEVEN_THAT_FELL_THROUGH:
            with self.subTest(token=token):
                self.assertNotEqual('missing', b.field_state(False, token))

    def test_a_read_act_is_a_read_statement(self):
        # 2026-12-12 (parent): every read act was `not_probed` until today. `not_read_this_cycle` was the one of
        # them whose row WAS read, and the count that merged it with "no page was read for this fixture" read as a
        # statement about which fixtures have a readable page: 211 of 234 referee rows on the served index
        # (12:26:50Z) were the other fact. It has its own word now; the rest keep `not_probed`.
        for token in sorted(b.READ_ACT_TOKENS - {'not_read_this_cycle'}):
            with self.subTest(token=token):
                self.assertEqual('not_probed', b.field_state(False, token))
        self.assertEqual('not_read_this_cycle', b.field_state(False, 'not_read_this_cycle'))

    def test_a_loss_is_a_checked_absence_and_not_a_defect(self):
        for token in sorted(b.LOSS_TOKENS):
            with self.subTest(token=token):
                self.assertEqual('checked_absent', b.field_state(False, token))

    def test_a_token_nobody_taught_the_counter_is_still_missing(self):
        self.assertEqual('missing', b.field_state(False, 'a_token_invented_next_week'))
        self.assertEqual('missing', b.field_state(False, None))
        self.assertEqual('missing', b.field_state(False, ''))

    def test_the_second_list_is_gone(self):
        self.assertFalse(hasattr(b, 'CHECKED_ABSENT_REASONS'),
                         'the second vocabulary is back; field_state reads SOURCE_ANSWER_TOKENS, READ_ACT_TOKENS and '
                         'LOSS_TOKENS and there is one list per fact')

    def test_the_served_file_has_no_goals_row_counted_as_a_defect(self):
        """Recomputed from each row's own `has` and `absent`, not read from the stored state word."""
        with open(INDEX, encoding='utf-8') as f:
            doc = json.load(f)
        rows = doc.get('matches') or {}
        if isinstance(rows, list):
            rows = {r.get('match_key'): r for r in rows if isinstance(r, dict)}
        self.assertTrue(rows, 'the index carries no rows')
        # the state word stored on the row is what the last build wrote, so it is not the thing under test here:
        # this recomputes from `has` and `absent` through the code that will write the next cycle
        missing = [mk for mk, row in rows.items()
                   if b.field_state(bool((row.get('has') or {}).get('goals')),
                                    (row.get('absent') or {}).get('goals')) == 'missing']
        self.assertEqual([], missing, 'rows whose goals block is a written absence counted as a defect')


if __name__ == '__main__':
    unittest.main()
