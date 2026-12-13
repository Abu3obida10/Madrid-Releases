"""An empty stadium or referee says whether anyone tried, and the attempt is on the row.

Owner 2026-12-13 (parent): "لو venue/referee فاضيين ومفيش read_attempt مسجّل، ده فشل مش null". Measured on the served
centre at 16:37Z: 39 rows with no stadium and no state at all, 58 with no referee and no state, and 367 rows saying
`not_read` - one word covering "the lane stopped reading" and "nobody ever asked".

The two directions are both refusals: an empty cell with no state, and a cell that says nobody read it while a read
is recorded on the row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


class AnEmptyCellSaysWhetherAnyoneTried(unittest.TestCase):
    def test_an_empty_cell_nobody_was_sent_to_read_is_not_probed_not_null(self):
        rows = [{'match_key': 'k', 'stadium_ar': None, 'referee_ar': None}]
        counts = b.every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, {})
        self.assertEqual(counts['stadium'], 1)
        self.assertEqual(counts['referee'], 1)
        self.assertEqual(rows[0]['stadium_ar_absent'], 'not_probed')
        self.assertEqual(rows[0]['referee_ar_absent'], 'not_probed')
        self.assertEqual(rows[0]["stadium_ar_absent_reason"], b.NO_READ_ISSUED)
        self.assertIn("no read was ever issued", rows[0]["stadium_ar_absent_note"])

    def test_a_read_the_record_holds_is_copied_onto_the_row(self):  # the unified shape: a list per fixture
        attempt = {'at': '2026-12-13T16:00:00Z', 'url': 'https://webws.365scores.com/web/game/?gameId=1',
                   'outcome': 'read'}
        rows = [{'match_key': 'k', 'stadium_ar': None, 'referee_ar': None}]
        b.every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, {'k': [attempt]})
        self.assertEqual(rows[0]['stadium_ar_absent'], 'sources_read_none_named_one')
        self.assertEqual(rows[0]['stadium_ar_read_attempt'], attempt)
        self.assertEqual(rows[0]['referee_ar_read_attempt'], attempt)
        self.assertEqual(rows[0]["stadium_ar_absent_reason"], b.READ_CARRIED_NOTHING)
        self.assertIn("carried nothing", rows[0]["stadium_ar_absent_note"])

    def test_a_value_on_the_row_is_left_alone(self):
        rows = [{'match_key': 'k', 'stadium_ar': 'استاد القاهرة الدولي', 'referee_ar': 'محمد عادل'}]
        counts = b.every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, {})
        self.assertEqual((counts['stadium'], counts['referee']), (0, 0))
        self.assertNotIn('stadium_ar_absent', rows[0])

    def test_an_empty_cell_with_no_state_fails_the_build(self):
        rows = [{'match_key': 'k', 'stadium_ar': None, 'referee_ar': None}]
        with self.assertRaises(RuntimeError) as ctx:
            b.refuse_an_absence_that_contradicts_the_attempt_record(rows)
        self.assertIn('no state', str(ctx.exception))

    def test_a_cell_that_says_nobody_read_it_while_a_read_is_recorded_fails_the_build(self):
        rows = [{'match_key': 'k', 'referee_ar': None, 'referee_ar_absent': 'not_probed',
                 'referee_ar_read_attempt': {'at': '2026-12-13T16:00:00Z', 'outcome': 'read'}}]
        with self.assertRaises(RuntimeError) as ctx:
            b.refuse_an_absence_that_contradicts_the_attempt_record(rows)
        self.assertIn('says nobody read it', str(ctx.exception))

    def test_the_filled_rows_pass_the_refusal(self):
        rows = [{'match_key': 'k', 'stadium_ar': None, 'referee_ar': None}]
        b.every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, {})
        self.assertEqual(0, b.refuse_an_absence_that_contradicts_the_attempt_record(rows))


if __name__ == '__main__':
    unittest.main()
