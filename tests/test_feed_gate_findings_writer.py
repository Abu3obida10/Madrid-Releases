#!/usr/bin/env python3
"""A closed finding records which writer logged it and which closed it, and the log says when a gap had no run.

Owner 2026-12-09 (parent 15:26): `resolved_at` later than `last_seen` is two stories in one number - a finding that
stayed broken and was fixed late, and a finding nobody checked for an hour because no run happened. Sixteen minutes
of runs on 2026-12-09 wrote findings with no resolution pass behind them, so the second story is not hypothetical.
The writer on each side of the entry separates them, and the printed line says which one it is.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


def runs(*ats):
    return [{'at': a} for a in ats]


class TheWriterIsOnTheEntry(unittest.TestCase):
    def test_a_new_entry_records_the_writer_that_logged_it(self):
        log = V.merge_findings([], [{'file': 'a.json', 'check': 'x', 'count': 1}], '2026-12-09T13:00:00Z', 'abc1234')
        self.assertEqual(log[0]['logged_by'], 'abc1234')
        self.assertNotIn('resolved_at', log[0])

    def test_a_closed_entry_records_the_writer_that_closed_it(self):
        log = V.merge_findings([], [{'file': 'a.json', 'check': 'x', 'count': 1}], '2026-12-09T13:00:00Z', 'abc1234')
        log = V.merge_findings(log, [], '2026-12-09T13:05:00Z', 'def5678')
        self.assertEqual(log[0]['resolved_at'], '2026-12-09T13:05:00Z')
        self.assertEqual(log[0]['logged_by'], 'abc1234')
        self.assertEqual(log[0]['closed_by'], 'def5678')

    def test_an_entry_from_before_the_field_keeps_working_and_is_not_a_zero(self):
        # The 44 entries already in the served history have neither field. Null means "written before the field",
        # and the line says that in words rather than printing an empty sha that reads like a build nobody named.
        old = {'file': 'a.json', 'check': 'x', 'count': 1, 'first_seen': '2026-12-09T12:00:00Z',
               'last_seen': '2026-12-09T12:30:00Z', 'resolved_at': '2026-12-09T12:35:00Z'}
        log = V.merge_findings([old], [], '2026-12-09T13:00:00Z', 'def5678')
        self.assertIsNone(log[0].get('logged_by'))
        self.assertIsNone(log[0].get('closed_by'))
        line = V.findings_gap_lines(log, runs('2026-12-09T12:00:00Z', '2026-12-09T12:30:00Z',
                                              '2026-12-09T13:00:00Z'))[0]
        self.assertIn('writer not recorded (entry predates the field)', line)
        self.assertNotIn('unknown', line)


class TheGapLine(unittest.TestCase):
    def _line(self, entry, rs):
        lines = V.findings_gap_lines([entry], rs)
        self.assertEqual(len(lines), 1)
        return lines[0]

    def test_a_gap_with_no_run_in_it_says_the_close_is_when_it_was_noticed(self):
        entry = {'file': 'a.json', 'check': 'x', 'count': 1, 'first_seen': '2026-12-09T12:40:00Z',
                 'last_seen': '2026-12-09T13:07:00Z', 'resolved_at': '2026-12-09T13:23:00Z',
                 'logged_by': 'aaaaaaa', 'closed_by': 'bbbbbbb'}
        line = self._line(entry, runs('2026-12-09T12:40:00Z', '2026-12-09T12:42:00Z', '2026-12-09T13:23:00Z'))
        self.assertIn('no run in the gap', line)
        self.assertIn('not checked for 16 min', line)
        self.assertIn('aaaaaaa', line)
        self.assertIn('bbbbbbb', line)

    def test_a_close_right_after_the_last_sighting_is_a_checked_close(self):
        entry = {'file': 'a.json', 'check': 'x', 'count': 1, 'first_seen': '2026-12-09T13:20:00Z',
                 'last_seen': '2026-12-09T13:22:55Z', 'resolved_at': '2026-12-09T13:24:47Z',
                 'logged_by': 'aaaaaaa', 'closed_by': 'bbbbbbb'}
        line = self._line(entry, runs('2026-12-09T13:20:00Z', '2026-12-09T13:22:55Z', '2026-12-09T13:24:47Z'))
        self.assertIn('checked up to the close', line)
        self.assertNotIn('no run in the gap', line)

    def test_the_cadence_is_not_dragged_up_by_the_gap_it_measures(self):
        # Eight normal runs two minutes apart, then a 30-minute hole. A median over the steps is pulled up by the
        # hole and the hole then reads as normal; a low quartile still describes the runs that ran normally.
        rs = runs('2026-12-09T13:00:00Z', '2026-12-09T13:02:00Z', '2026-12-09T13:04:00Z', '2026-12-09T13:06:00Z',
                  '2026-12-09T13:08:00Z', '2026-12-09T13:10:00Z', '2026-12-09T13:40:00Z')
        entry = {'file': 'a.json', 'check': 'x', 'count': 1, 'first_seen': '2026-12-09T13:09:00Z',
                 'last_seen': '2026-12-09T13:10:00Z', 'resolved_at': '2026-12-09T13:40:00Z'}
        self.assertIn('no run in the gap', self._line(entry, rs))

    def test_an_open_finding_prints_no_line(self):
        entry = {'file': 'a.json', 'check': 'x', 'count': 1, 'first_seen': '2026-12-09T13:00:00Z',
                 'last_seen': '2026-12-09T13:02:00Z'}
        self.assertEqual(V.findings_gap_lines([entry], runs('2026-12-09T13:00:00Z')), [])

    def test_every_closed_entry_gets_a_line_however_small_the_gap(self):
        closed = [{'file': 'a.json', 'check': 'x%d' % i, 'count': 1, 'first_seen': '2026-12-09T13:00:00Z',
                   'last_seen': '2026-12-09T13:02:00Z', 'resolved_at': '2026-12-09T13:02:30Z'} for i in range(3)]
        self.assertEqual(len(V.findings_gap_lines(closed, runs('2026-12-09T13:00:00Z', '2026-12-09T13:02:00Z'))), 3)


if __name__ == '__main__':
    unittest.main()
