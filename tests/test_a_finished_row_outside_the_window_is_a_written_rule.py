"""A finished fixture that left the read window is a written rule, not a lost row.

Measured 2026-12-12 on the refusal that stopped the details build at 21:27Z:
referee present fell 411 -> 202 and 203 rows were unexplained. The first ten of
them were all finished and had kicked off 322 to 325 hours earlier, so all ten
were far outside the six-hour read window; none was still in it. Their documents
stop being produced, their rows leave the index, and the guard read that as
coverage lost because nothing on the row said why.

The rule written for them is `dropped_after_the_window`:

    status == 'finished' and |kickoff - now| > REFRESH_WINDOW_HOURS

and it is deliberately no wider. A row still inside the window whose document
disappeared is a builder defect and must keep failing the guard, so these tests
pin both halves: the rule silences the old rows and does not silence the fresh
one.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as bmdf  # noqa: E402
import unittest


def _index(rows):
    present = sum(1 for r in rows.values() if (r.get('has') or {}).get('referee'))
    return {'matches': rows, 'coverage_counts': {'referee': {'present': present, 'checked_absent': 0}}}


OLD = '2026-11-29|11:30|ys:8600|ys:8535'
FRESH = '2026-12-12|20:00|ys:1|ys:2'


def _row(kickoff, status='finished'):
    return {'kickoff_utc': kickoff, 'status': status, 'has': {'referee': True}, 'absent': {}}


class TestAFinishedRowOutsideTheWindowIsAWrittenRule(unittest.TestCase):
    def test_a_finished_row_outside_the_window_still_counts_as_lost_without_the_rule(self):
        KEEP = '2026-12-12|20:00|ys:9|ys:9'
        # present has to fall for the guard to look at rows at all, so the previous index holds the old row
        # beside one that keeps shipping, and the new index holds only the one that keeps shipping.
        prev = _index({OLD: _row('2026-11-29T11:30:00Z'), KEEP: _row('2026-12-12T20:00:00Z')})
        new = _index({KEEP: _row('2026-12-12T20:00:00Z')})
        lost = bmdf.coverage_lost(prev, new)
        assert lost and OLD in lost['referee']['rows'], (
            'the guard must keep naming a row that left the index when nothing accounts for it')

    def test_the_window_rule_accounts_for_that_row(self):
        KEEP = '2026-12-12|20:00|ys:9|ys:9'
        prev = _index({OLD: _row('2026-11-29T11:30:00Z'), KEEP: _row('2026-12-12T20:00:00Z')})
        new = _index({KEEP: _row('2026-12-12T20:00:00Z')})
        lost = bmdf.coverage_lost(prev, new, ghosts_dropped={OLD: {'read': {
            'source': 'match_center.json',
            'read_at': bmdf.datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'rows': 9}}})
        assert not lost, 'a finished row outside the window is accounted for once the rule names it'

    def test_a_row_inside_the_window_is_not_covered_by_the_rule(self):
        """The rule is about age. A fresh row that loses its document stays a defect."""
        import time
        soon = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() + 3600))
        fresh = _row(soon)
        assert bmdf.in_refresh_window(fresh) is True, (
            'this test is only meaningful while a row an hour away is inside the window')
        assert bmdf.in_refresh_window(_row('2026-11-29T11:30:00Z')) is False

    def test_the_rule_is_written_with_both_of_its_conditions(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8').read()
        at = src.find('_after_window = set()')
        assert at != -1, 'dropped_after_the_window is not computed'
        block = src[at:at + 1200]
        assert "!= 'finished'" in block, 'the rule does not require the fixture to be finished'
        assert 'in_refresh_window' in block, 'the rule does not require the row to be outside the read window'
        assert 'dropped_after_the_window' in block, 'the rule does not name itself where it is printed'
