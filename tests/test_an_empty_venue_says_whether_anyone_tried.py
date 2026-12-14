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

    # 2026-12-13 (parent): the owner overruled the shape of this guard, not its finding. A single contradicting
    # row no longer stops the build - it is marked on the row and the run carries on - because two fixtures on 27
    # and 29 December took the whole centre off the screen. The finding is still asserted here; the fatality moved
    # to a pattern (see test_an_absence_conflict_is_recorded_not_fatal).
    def test_an_empty_cell_with_no_state_is_marked_on_the_row(self):
        rows = [{'match_key': 'k', 'stadium_ar': None, 'referee_ar': None}]
        n = b.refuse_an_absence_that_contradicts_the_attempt_record(rows)
        self.assertEqual(n, 2)
        self.assertIsNone(rows[0]['absence_conflicts'][0]['absent_says'])

    def test_a_cell_that_says_nobody_read_it_while_a_read_is_recorded_is_marked(self):
        rows = [{'match_key': 'k', 'stadium_ar': 'استاد', 'referee_ar': None,
                 'referee_ar_absent': 'not_probed',
                 'referee_ar_read_attempt': {'at': '2026-12-13T16:00:00Z', 'outcome': 'read'}}]
        n = b.refuse_an_absence_that_contradicts_the_attempt_record(rows)
        self.assertEqual(n, 1)
        conflict = rows[0]['absence_conflicts'][0]
        self.assertEqual(conflict['absent_says'], 'not_probed')
        self.assertEqual(conflict['read_attempt_says']['outcome'], 'read')

    def test_the_filled_rows_pass_the_refusal(self):
        rows = [{'match_key': 'k', 'stadium_ar': None, 'referee_ar': None}]
        b.every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, {})
        self.assertEqual(0, b.refuse_an_absence_that_contradicts_the_attempt_record(rows))

    # 2026-12-14 (parent): "لو القراءة الناجحة رجّعت حكم -> referee_ar ياخد القيمة دي ... لو القراءة الناجحة رجّعت
    # فاضي -> الغياب صح". Both directions are asserted here, and the first one is the case that reached the served
    # centre: 14 rows said `not_read` while the row itself carried a successful read, because the unified record's
    # window had moved past that attempt. The row's own record is the record.
    def test_a_read_the_row_carries_still_says_the_page_was_read(self):
        rows = [{'match_key': 'k', 'stadium_ar': 'استاد', 'referee_ar': None,
                 'referee_ar_absent': 'not_read',
                 'referee_ar_read_attempt': {'at': '2026-12-13T16:00:00Z', 'outcome': 'read',
                                             'lane': '365scores game page'}}]
        counts = b.every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, {})
        self.assertEqual(counts['states_corrected'], 1)
        self.assertEqual(rows[0]['referee_ar_absent'], 'sources_read_none_named_one')
        self.assertEqual(rows[0]['referee_ar_absent_reason'], b.READ_CARRIED_NOTHING)
        self.assertIn('365scores game page', rows[0]['referee_ar_absent_note'])
        self.assertEqual(0, b.refuse_an_absence_that_contradicts_the_attempt_record(rows))

    def test_a_read_that_returned_a_referee_leaves_the_value_and_no_absence(self):
        rows = [{'match_key': 'k', 'stadium_ar': 'استاد', 'referee_ar': 'عبدو عبد المغير',
                 'referee_ar_read_attempt': {'at': '2026-12-13T16:00:00Z', 'outcome': 'read'}}]
        b.every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, {})
        self.assertEqual(rows[0]['referee_ar'], 'عبدو عبد المغير')
        self.assertNotIn('referee_ar_absent', rows[0])
        self.assertEqual(0, b.refuse_an_absence_that_contradicts_the_attempt_record(rows))


if __name__ == '__main__':
    unittest.main()
