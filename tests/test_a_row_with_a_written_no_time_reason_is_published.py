#!/usr/bin/env python3
"""A fixture whose date is known and whose time is not is published, with the reason on it.

Owner 2026-12-15 (parent 02:00 Cairo): «2026-12-20|16:00|ys:102049|ys:101745 — الرجاء الرياضي × الأهلي المصري، كان
not_started وبقى مش موجود». The row oscillated between `2027-01-08|17:00`, `2027-01-08|NA` and held, one cycle
apart, because two passes disagreed: the one that builds `usable` publishes a row carrying a written not-announced
contract on purpose ("A row with a written reason is not a row to hide" - Raja v Al Ahly is named there among the
five fixtures holding had deleted), and `drop_rows_without_a_kickoff` then dropped every row whose kickoff_utc was
null, exemption and all.

These pin the exception and the rule it is an exception to: a row with no time and no written reason is still not
published, and a row with a real kickoff is untouched.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_center as centre  # noqa: E402


def row(**over):
    rec = {'match_key': '2027-01-08|NA|ys:102049|ys:101745', 'date': '2027-01-08',
           'status': 'not_started', 'home_ar': 'الرجاء الرياضي', 'away_ar': 'الأهلي المصري',
           'kickoff_utc': None}
    rec.update(over)
    return rec


class TheException(unittest.TestCase):
    def test_a_row_with_a_written_reason_is_published(self):
        rows = [row(kickoff_time_unknown=True, kickoff_state='not_announced',
                    kickoff_reason_ar='كاف نزّل نافذة 8 إلى 10 يناير من غير يوم ولا وقت')]
        dropped = centre.drop_rows_without_a_kickoff(rows)
        self.assertEqual(dropped, [])
        self.assertEqual(len(rows), 1)

    def test_each_of_the_three_marks_counts_as_the_written_reason(self):
        for mark in ({'kickoff_time_unknown': True}, {'kickoff_state': 'not_announced'},
                     {'kickoff_reason_ar': 'الوقت مش معلن'}):
            rows = [row(**mark)]
            self.assertEqual(centre.drop_rows_without_a_kickoff(rows), [], mark)
            self.assertEqual(len(rows), 1, mark)

    def test_a_row_with_no_time_and_no_reason_is_still_dropped(self):
        rows = [row()]
        dropped = centre.drop_rows_without_a_kickoff(rows)
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0]['match_key'], '2027-01-08|NA|ys:102049|ys:101745')
        self.assertEqual(rows, [])

    def test_a_row_with_a_kickoff_is_untouched(self):
        rows = [row(kickoff_utc='2027-01-08T17:00:00Z', match_key='2027-01-08|17:00|ys:102049|ys:101745')]
        self.assertEqual(centre.drop_rows_without_a_kickoff(rows), [])
        self.assertEqual(len(rows), 1)

    def test_the_predicate_is_the_one_both_passes_read(self):
        self.assertTrue(centre.carries_a_written_no_time_reason(row(kickoff_time_unknown=True)))
        self.assertFalse(centre.carries_a_written_no_time_reason(row()))


if __name__ == '__main__':
    unittest.main()
