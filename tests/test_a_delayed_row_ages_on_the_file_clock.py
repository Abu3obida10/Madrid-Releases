"""A delayed row stops saying `delayed` when the clock passes, even if nothing reads it again.

Owner 2026-12-19 (parent 16:34 Cairo). The served `match_live.json` at 14:20Z carried five rows last read at 12:31Z
with `status: scheduled`, `status_note: delayed` - 199 minutes after their kickoff, past the 180-minute window in
which that word can be true. The window was only tested inside `apply_lane`, on a row being read, and those rows had
stopped being read: the file said 14:20Z and the rows said 12:31Z. `stamp_availability` runs on every path, so the
aging happens there, on the file's own clock, and it is counted.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import live_from_lane as l  # noqa: E402

STAMP = '2026-12-19T14:19:53Z'


def row(key, kickoff, status='scheduled', note='delayed', read_at='2026-12-19T12:31:15Z'):
    return {'match_key': key, 'kickoff_utc': kickoff, 'status': status, 'status_note': note,
            'read_at_utc': read_at, 'minute': None, 'minute_text': None}


def live(*rows):
    return {'generated_utc': STAMP, 'rows': list(rows)}


class ADelayedRowAgesOnTheFileClock(unittest.TestCase):
    def test_a_row_past_the_window_that_was_not_read_again_ages(self):
        r = row('2026-12-19|11:00|ys:1|ys:2', '2026-12-19T11:00:00Z')
        l.stamp_availability(live(r), STAMP)
        self.assertEqual(r['status'], 'unknown')
        self.assertEqual(r['status_note'], 'delayed_window_passed')
        self.assertIn('three hours late', r['status_reason'])
        self.assertIsNone(r['minute'])

    def test_a_row_inside_the_window_keeps_the_source_word(self):
        # read 91 minutes after kickoff, stamped 199 after it: the row is past the window at the stamp
        r = row('2026-12-19|12:30|ys:1|ys:2', '2026-12-19T12:30:00Z', read_at='2026-12-19T14:01:00Z')
        l.stamp_availability(live(r), STAMP)
        self.assertEqual((r['status'], r['status_note']), ('scheduled', 'delayed'))
        self.assertNotIn('status_reason', r)

    def test_the_boundary_is_the_window_and_not_a_round_number(self):
        inside = row('a', '2026-12-19T11:20:00Z')      # 179 minutes before the stamp
        at = row('b', '2026-12-19T11:19:00Z')          # 180 minutes before the stamp
        l.stamp_availability(live(inside, at), STAMP)
        self.assertEqual(inside['status'], 'scheduled')
        self.assertEqual(at['status'], 'unknown')

    def test_the_row_says_the_value_came_from_the_clock_and_not_from_a_source(self):
        r = row('k', '2026-12-19T11:00:00Z')
        l.stamp_availability(live(r), STAMP)
        mark = [m for m in r['derived_markers'] if m['type'] == 'delayed_window_passed'][0]
        self.assertEqual(mark['derived_from'], 'file_clock')
        self.assertEqual(mark['observed_utc'], STAMP)
        self.assertIn('2026-12-19T12:31:15Z', mark['note'])
        self.assertIn('199 minutes', mark['note'])

    def test_the_marker_is_replaced_not_appended(self):
        r = row('k', '2026-12-19T11:00:00Z')
        l.stamp_availability(live(r), STAMP)
        l.stamp_availability(live(r), STAMP)
        self.assertEqual(len([m for m in r['derived_markers'] if m['type'] == 'delayed_window_passed']), 1)

    def test_what_it_moved_is_counted_on_the_file(self):
        doc = live(row('a', '2026-12-19T11:00:00Z'), row('b', '2026-12-19T11:00:00Z'),
                   row('c', '2026-12-19T13:30:00Z', read_at='2026-12-19T14:00:00Z'))
        l.stamp_availability(doc, STAMP)
        self.assertEqual(doc['rows_aged_past_the_delayed_window'], 2)
        self.assertEqual(doc['rows_upcoming'] + doc['rows_not_available'] + doc['rows_finished']
                         + doc['rows_live'], 3)

    def test_a_finished_or_live_row_is_not_touched(self):
        fin = row('f', '2026-12-19T11:00:00Z', status='finished', note=None)
        lv = row('v', '2026-12-19T11:00:00Z', status='live', note=None)
        doc = live(fin, lv)
        l.stamp_availability(doc, STAMP)
        self.assertEqual((fin['status'], fin.get('status_note'), 'status_reason' in fin), ('finished', None, False))
        self.assertEqual((lv['status'], lv.get('status_note'), 'status_reason' in lv), ('live', None, False))
        self.assertNotIn('derived_markers', fin)
        self.assertNotIn('derived_markers', lv)
        self.assertEqual(doc['rows_aged_past_the_delayed_window'], 0)

    def test_a_row_with_no_kickoff_is_not_aged(self):
        r = row('k', None)
        doc = live(r)
        l.stamp_availability(doc, STAMP)
        self.assertEqual((r['status'], r['status_note']), ('scheduled', 'delayed'))
        self.assertEqual(doc['rows_aged_past_the_delayed_window'], 0)

    def test_a_scheduled_row_without_the_delayed_word_is_not_aged(self):
        r = row('k', '2026-12-19T11:00:00Z', note=None)
        l.stamp_availability(live(r), STAMP)
        self.assertEqual(r['status'], 'scheduled')

    def test_an_aged_row_leaves_the_file_on_the_same_window_as_a_scheduled_one(self):
        # the age pass runs before the 210-minute drop, so without this the row would sit in the file for ever as
        # `unknown` and never reach the window that removes a row nobody can read
        import live_scope
        r = row('k', '2026-12-19T11:00:00Z')
        l.stamp_availability(live(r), STAMP)
        self.assertEqual(r['status'], 'unknown')
        doc = live(r)
        dropped = live_scope.drop_rows_that_never_started(doc, '2026-12-19T15:00:00Z', 210)
        self.assertEqual([d['match_key'] for d in dropped], ['k'])
        self.assertEqual(dropped[0]['status_note'], 'delayed_window_passed')
        self.assertEqual(doc['rows'], [])

    def test_an_unknown_row_from_another_reason_is_not_dropped(self):
        import live_scope
        r = row('k', '2026-12-16T10:00:00Z', status='unknown', note='no_old_date_source')
        doc = live(r)
        self.assertEqual(live_scope.drop_rows_that_never_started(doc, STAMP, 210), [])
        self.assertEqual(len(doc['rows']), 1)

    def test_an_aged_row_inside_the_window_stays(self):
        import live_scope
        r = row('k', '2026-12-19T11:00:00Z')
        l.stamp_availability(live(r), STAMP)
        doc = live(r)
        self.assertEqual(live_scope.drop_rows_that_never_started(doc, '2026-12-19T14:10:00Z', 210), [])


if __name__ == '__main__':
    unittest.main()
