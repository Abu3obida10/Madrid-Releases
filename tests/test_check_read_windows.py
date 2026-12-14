"""A reason for "no commentator" is judged by the read behind it, not by the reason's name.

Owner 2026-12-09 (parent): on the 08 December file all eleven reads sat outside their windows - seven 13.6
hours before kickoff, four 35 hours - so every verdict in it said nothing about the commentator, and one of
them had the channel listing a commentator the page did not, a day and a half before the page could know.
These cases pin the gate: an in-window read passes, an early or late one fails, a page-based reason with no
read fails, and the two reasons that carry no read by design are not gated.
"""
import json
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import check_read_windows as G  # noqa: E402

# The cases below are about the gate's rule, never about today's date. The bootstrap flag expires on the wall clock,
# so a case that read the real clock would start exiting 2 the moment that window closed and would stop testing the
# rule at all. Every run is pinned inside the window, which is where these cases live.
PINNED_NOW = '2026-12-09T00:00:00Z'


def centre(ko='2026-12-08T19:45:00Z'):
    return {'matches': [{'match_key': 'K', 'kickoff_utc': ko}]}


def doc(reason, read_at=None, url='https://www.ysscores.com/ar/match/1/x'):
    r = {'match_key': 'K', 'reason': reason}
    if read_at or url:
        r['provenance'] = {'source': 'ysscores', 'source_url': url, 'read_at_utc': read_at}
    return {'rows': [r]}


class Window(unittest.TestCase):
    def test_in_window_read_passes(self):
        summary, failures = G.audit(doc('page_has_no_broadcast_block', '2026-12-08T19:25:00Z'), centre())
        self.assertEqual(failures, [])
        self.assertEqual(summary['reads_in_window'], 1)
        self.assertEqual(summary['in_window_share'], 1.0)

    def test_read_thirteen_hours_early_fails(self):
        summary, failures = G.audit(doc('page_has_no_broadcast_block', '2026-12-08T06:05:00Z'), centre())
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]['minutes_before_kickoff'], 820)
        self.assertEqual(summary['reads_in_window'], 0)

    def test_read_after_kickoff_fails(self):
        _, failures = G.audit(doc('page_has_no_broadcast_block', '2026-12-08T20:00:00Z'), centre())
        self.assertEqual(len(failures), 1)

    def test_read_ten_minutes_before_kickoff_passes(self):
        _, failures = G.audit(doc('page_has_no_broadcast_block', '2026-12-08T19:35:00Z'), centre())
        self.assertEqual(failures, [])

    def test_read_thirty_one_minutes_before_kickoff_fails(self):
        _, failures = G.audit(doc('page_has_no_broadcast_block', '2026-12-08T19:14:00Z'), centre())
        self.assertEqual(len(failures), 1)


class Reasons(unittest.TestCase):
    def test_page_reason_without_a_read_fails(self):
        _, failures = G.audit({'rows': [{'match_key': 'K', 'reason': 'page_has_no_broadcast_block'}]}, centre())
        self.assertEqual(len(failures), 1)
        self.assertIn('no in-window read behind it', failures[0]['why'])

    def test_not_read_in_window_needs_no_read(self):
        _, failures = G.audit({'rows': [{'match_key': 'K', 'reason': 'not_read_in_window'}]}, centre())
        self.assertEqual(failures, [])

    def test_outside_the_34_needs_no_read(self):
        _, failures = G.audit({'rows': [{'match_key': 'K', 'reason': 'outside_the_34'}]}, centre())
        self.assertEqual(failures, [])

    def test_unknown_reason_fails(self):
        _, failures = G.audit({'rows': [{'match_key': 'K', 'reason': 'no_commentator_this_week'}]}, centre())
        self.assertEqual(len(failures), 1)

    def test_unknown_match_key_fails(self):
        _, failures = G.audit(doc('page_has_no_broadcast_block', '2026-12-08T19:25:00Z'), {'matches': []})
        self.assertEqual(len(failures), 1)
        self.assertIn('no kickoff', failures[0]['why'])


class PerDay(unittest.TestCase):
    def test_by_day_counts(self):
        # two different fixtures: one read inside its window, one read thirteen hours early
        d = {'rows': [
            {'match_key': 'K1', 'reason': 'page_has_no_broadcast_block',
             'provenance': {'read_at_utc': '2026-12-08T19:25:00Z'}},
            {'match_key': 'K2', 'reason': 'page_has_no_broadcast_block',
             'provenance': {'read_at_utc': '2026-12-08T06:05:00Z'}},
        ]}
        summary, failures = G.audit(d, {'matches': [{'match_key': 'K1', 'kickoff_utc': '2026-12-08T19:45:00Z'},
                                                    {'match_key': 'K2', 'kickoff_utc': '2026-12-08T19:45:00Z'}]})
        self.assertEqual(summary['by_day']['2026-12-08'], {'reads': 2, 'in_window': 1})
        self.assertEqual(len(failures), 1)


if __name__ == '__main__':
    unittest.main()


class UnsupportedReasons(unittest.TestCase):
    """A reason with no in-window read behind it is counted, never passed as a success."""

    def test_every_not_read_row_is_counted(self):
        doc = {'rows': [{'match_key': 'K%d' % i, 'reason': 'not_read_in_window'} for i in range(7)]}
        centre = {'matches': [{'match_key': 'K%d' % i, 'kickoff_utc': '2026-12-08T19:45:00Z'} for i in range(7)]}
        summary, failures = G.audit(doc, centre)
        self.assertEqual(failures, [])
        self.assertEqual(summary['reason_rows_without_in_window_read'], 7)
        self.assertEqual(summary['unsupported_by_reason'], {'not_read_in_window': 7})

    def test_out_of_scope_is_not_counted_as_unsupported(self):
        doc = {'rows': [{'match_key': 'K', 'reason': 'outside_the_34'}]}
        summary, _ = G.audit(doc, {'matches': [{'match_key': 'K', 'kickoff_utc': '2026-12-08T19:45:00Z'}]})
        self.assertEqual(summary['reason_rows_without_in_window_read'], 0)
        self.assertEqual(summary['out_of_scope_rows'], 1)

    def test_an_in_window_read_removes_a_row_from_the_count(self):
        doc = {'rows': [{'match_key': 'K', 'reason': 'page_has_no_broadcast_block',
                         'provenance': {'read_at_utc': '2026-12-08T19:25:00Z'}}]}
        summary, failures = G.audit(doc, {'matches': [{'match_key': 'K', 'kickoff_utc': '2026-12-08T19:45:00Z'}]})
        self.assertEqual(failures, [])
        self.assertEqual(summary['reason_rows_without_in_window_read'], 0)


class Regression(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.absent = os.path.join(self.dir, 'absent.json')
        self.centre = os.path.join(self.dir, 'centre.json')
        self.rec = os.path.join(self.dir, 'reads.json')
        self.health = os.path.join(self.dir, 'health.json')
        with open(self.centre, 'w', encoding='utf-8') as f:
            json.dump({'matches': [{'match_key': 'K%d' % i, 'kickoff_utc': '2026-12-08T19:45:00Z'} for i in range(9)]}, f)
        with open(self.health, 'w', encoding='utf-8') as f:
            json.dump({'schema': 1, 'ok': True}, f)

    def rows(self, n, reason='not_read_in_window'):
        with open(self.absent, 'w', encoding='utf-8') as f:
            json.dump({'rows': [{'match_key': 'K%d' % i, 'reason': reason} for i in range(n)]}, f)

    def run_gate(self):
        # --allow-zero-reads: these cases are about the ratchet, not about verifiability, which ZeroReads covers.
        return G.main(['--absent', self.absent, '--centre', self.centre,
                       '--reads-record', self.rec, '--health', self.health, '--allow-zero-reads',
                       '--now', PINNED_NOW])

    def test_first_run_sets_the_reference_and_passes(self):
        self.rows(7)
        self.assertEqual(self.run_gate(), 0)
        rec = json.load(open(self.rec, encoding='utf-8'))
        self.assertEqual(rec['reference'], 7)
        self.assertEqual(rec['last_run']['reason_rows_without_in_window_read'], 7)

    def test_a_rise_fails_the_run(self):
        self.rows(7)
        self.assertEqual(self.run_gate(), 0)
        self.rows(8)
        self.assertEqual(self.run_gate(), 1)

    def test_the_same_count_passes(self):
        self.rows(7)
        self.run_gate()
        self.assertEqual(self.run_gate(), 0)

    def test_a_drop_moves_the_reference_down(self):
        self.rows(7)
        self.run_gate()
        self.rows(5)
        self.assertEqual(self.run_gate(), 0)
        self.assertEqual(json.load(open(self.rec, encoding='utf-8'))['reference'], 5)

    def test_the_numbers_reach_health_json(self):
        self.rows(7)
        self.run_gate()
        h = json.load(open(self.health, encoding='utf-8'))
        self.assertEqual(h['commentator_reads']['reason_rows_without_in_window_read'], 7)
        self.assertEqual(h['commentator_reads']['reference'], 7)
        self.assertTrue(h['ok'])


class ZeroReads(unittest.TestCase):
    """Zero in-window reads beside a reason that needs one is a failure of verification, not a pass.

    Owner 2026-12-09 (parent): the gate printed `71 (reference 71) | in-window reads: 0 of 0` and exited 0 -
    a share with no denominator, calling itself a check. It must say it cannot verify.
    """

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.absent = os.path.join(self.dir, 'absent.json')
        self.centre = os.path.join(self.dir, 'centre.json')
        self.rec = os.path.join(self.dir, 'reads.json')
        self.health = os.path.join(self.dir, 'health.json')
        with open(self.centre, 'w', encoding='utf-8') as f:
            json.dump({'matches': [{'match_key': 'K%d' % i, 'kickoff_utc': '2026-12-08T19:45:00Z'} for i in range(9)]}, f)

    def write(self, rows):
        with open(self.absent, 'w', encoding='utf-8') as f:
            json.dump({'rows': rows}, f)

    def run_gate(self, *extra):
        # --now first, so a case that is about the expiry can pass its own and override the pin
        return G.main(['--absent', self.absent, '--centre', self.centre,
                       '--reads-record', self.rec, '--health', self.health,
                       '--now', PINNED_NOW] + list(extra))

    def test_reasons_with_no_read_anywhere_fails(self):
        self.write([{'match_key': 'K0', 'reason': 'not_read_in_window'},
                    {'match_key': 'K1', 'reason': 'page_has_no_broadcast_block',
                     'provenance': {'read_at_utc': '2026-12-08T06:05:00Z'}}])
        self.assertEqual(self.run_gate(), 1)

    def test_the_flag_lets_a_caller_publish_before_any_window(self):
        self.write([{'match_key': 'K0', 'reason': 'not_read_in_window'}])
        self.assertEqual(self.run_gate('--allow-zero-reads'), 0)

    def test_one_in_window_read_puts_the_ordinary_rules_back(self):
        self.write([{'match_key': 'K0', 'reason': 'page_has_no_broadcast_block',
                     'provenance': {'read_at_utc': '2026-12-08T19:25:00Z'}},
                    {'match_key': 'K1', 'reason': 'not_read_in_window'}])
        self.assertEqual(self.run_gate(), 0)

    def test_the_flag_expires(self):
        # accepted before the first window that can produce a read, and an error (exit 2) after it
        self.write([{'match_key': 'K0', 'reason': 'not_read_in_window'}])
        self.assertEqual(self.run_gate('--allow-zero-reads', '--now', '2026-12-09T01:10:00Z'), 0)
        self.assertEqual(self.run_gate('--allow-zero-reads', '--now', '2026-12-11T00:00:00Z'), 2)

    def test_no_reasons_at_all_is_not_a_zero_read_failure(self):
        self.write([{'match_key': 'K0', 'reason': 'outside_the_34'}])
        self.assertEqual(self.run_gate(), 0)

    def test_a_rise_with_reads_present_still_fails(self):
        self.write([{'match_key': 'K0', 'reason': 'page_has_no_broadcast_block',
                     'provenance': {'read_at_utc': '2026-12-08T19:25:00Z'}},
                    {'match_key': 'K1', 'reason': 'not_read_in_window'}])
        self.assertEqual(self.run_gate(), 0)
        self.write([{'match_key': 'K0', 'reason': 'page_has_no_broadcast_block',
                     'provenance': {'read_at_utc': '2026-12-08T19:25:00Z'}},
                    {'match_key': 'K1', 'reason': 'not_read_in_window'},
                    {'match_key': 'K2', 'reason': 'not_read_in_window'}])
        self.assertEqual(self.run_gate(), 1)


class CentreReadStamp(unittest.TestCase):
    """The read time lives on the centre row, because that is the file the page lane writes.

    Owner 2026-12-09 (parent): the lane reads up to forty pages an hour and recorded one stamp for the whole
    run, so no reader could tell whether a page had been read inside its own window. These three cases pin
    what may be counted: a stamp inside the window, never an inherited one, and never a row with no stamp.
    """

    def centre(self, rows):
        return {'matches': rows}

    def test_a_row_read_inside_its_window_counts(self):
        c = self.centre([{'match_key': 'K', 'kickoff_utc': '2026-12-08T19:45:00Z',
                          'commentator_read_at_utc': '2026-12-08T19:25:00Z'}])
        summary, failures = G.audit({'rows': [{'match_key': 'K', 'reason': 'page_has_no_broadcast_block'}]}, c)
        self.assertEqual(failures, [])
        self.assertEqual(summary['reads_in_window'], 1)
        self.assertEqual(summary['reason_rows_without_in_window_read'], 0)

    def test_an_inherited_old_stamp_does_not_count(self):
        # the row keeps the time of its last real read, thirteen hours before kickoff
        c = self.centre([{'match_key': 'K', 'kickoff_utc': '2026-12-08T19:45:00Z',
                          'commentator_read_at_utc': '2026-12-08T06:05:00Z'}])
        summary, failures = G.audit({'rows': [{'match_key': 'K', 'reason': 'not_read_in_window'}]}, c)
        self.assertEqual(summary['reads_in_window'], 0)
        self.assertEqual(summary['reason_rows_without_in_window_read'], 1)
        self.assertEqual(len(failures), 1)

    def test_a_row_with_no_stamp_does_not_count(self):
        c = self.centre([{'match_key': 'K', 'kickoff_utc': '2026-12-08T19:45:00Z', 'commentator_ar': 'سامي'}])
        summary, _ = G.audit({'rows': [{'match_key': 'K', 'reason': 'not_read_in_window'}]}, c)
        self.assertEqual(summary['reads'], 0)
        self.assertEqual(summary['reason_rows_without_in_window_read'], 1)

    def test_the_centre_stamp_wins_over_an_older_provenance(self):
        c = self.centre([{'match_key': 'K', 'kickoff_utc': '2026-12-08T19:45:00Z',
                          'commentator_read_at_utc': '2026-12-08T19:25:00Z'}])
        d = {'rows': [{'match_key': 'K', 'reason': 'not_read_in_window',
                       'provenance': {'read_at_utc': '2026-12-08T06:05:00Z'}}]}
        summary, failures = G.audit(d, c)
        self.assertEqual(summary['reads'], 1)
        self.assertEqual(summary['reads_in_window'], 1)
        self.assertEqual(failures, [])
