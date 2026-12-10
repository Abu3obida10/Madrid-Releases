"""What the source said to each page, kept in the round's own line.

Pipeline parent 2026-12-10: pipeline/ys_fetch_log.json recorded `at` and `pages` and nothing else, so a round that
read 9 pages and was refused on the tenth looked exactly like a round that read 9 and stopped. A refusal that leaves
no record is a question nobody can answer afterwards - this is the record.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, 'scripts') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import ys_channel_layer as Y                                            # noqa: E402


class TheRoundLine(unittest.TestCase):
    def test_every_answer_is_counted_in_order(self):
        e = Y.round_entry({'pages': 9, 'added': 2, 'first_error': 'HTTPError: HTTP Error 403'}, 12,
                          [200] * 9 + [403], at='2026-12-10T12:00:00Z')
        self.assertEqual(9, e['pages_ok'])
        self.assertEqual(1, e['pages_refused'])
        self.assertEqual(['403'], e['refused_codes'])
        self.assertEqual([200] * 9 + [403], e['page_statuses'])
        self.assertEqual('HTTPError: HTTP Error 403', e['first_error'])

    def test_a_quiet_round_says_zero_refused(self):
        e = Y.round_entry({'pages': 3, 'added': 0}, 12, [200, 200, 200])
        self.assertEqual(0, e['pages_refused'])
        self.assertEqual([], e['refused_codes'])

    def test_an_error_with_no_code_is_still_recorded(self):
        e = Y.round_entry({'pages': 0, 'added': 0, 'first_error': 'URLError: timed out'}, 12, ['error'])
        self.assertEqual(['error'], e['refused_codes'])
        self.assertEqual(1, e['pages_refused'])

    def test_a_long_round_keeps_the_last_forty_answers(self):
        e = Y.round_entry({'pages': 60, 'added': 0}, 60, [200] * 59 + [429])
        self.assertEqual(40, len(e['page_statuses']))
        self.assertEqual(429, e['page_statuses'][-1])
        self.assertEqual(['429'], e['refused_codes'])

    def test_the_status_list_is_emptied_between_rounds(self):
        Y.PAGE_STATUSES[:] = [200, 403]
        Y.PAGE_STATUSES[:] = []
        self.assertEqual([], Y.PAGE_STATUSES)


if __name__ == '__main__':
    unittest.main()
