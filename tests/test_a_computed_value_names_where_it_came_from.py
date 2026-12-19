"""A value this pipeline computed says where it came from, on the row.

Owner 2026-12-19 (parent 16:37 Cairo): «derived_from: file_clock — ده أحسن حاجة في الرسالة ... خليها عُرف في كل حقل
محسوب». The measured case: five rows in `match_live.json` said `scheduled`/`delayed` at a file stamp 199 minutes after
their kickoff, because the word was only re-tested on a read that had stopped happening - a value derived from the
clock, with nothing on the row saying so.

Two spellings, one rule (docs/state-contract.md §5.7): a marker carries `derived_from`, a row field carries
`<field>_derived_from`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_from_lane as l  # noqa: E402

STAMP = '2026-12-19T14:19:53Z'


class AComputedValueNamesWhereItCameFrom(unittest.TestCase):
    def test_the_contract_carries_the_rule_and_the_two_spellings(self):
        text = open(os.path.join(ROOT, 'docs', 'state-contract.md'), encoding='utf-8').read()
        self.assertIn('derived_from', text)
        self.assertIn('<field>_derived_from', text)
        self.assertIn('file_clock', text)

    def test_a_marker_from_the_file_clock_names_it(self):
        r = {'match_key': 'k', 'kickoff_utc': '2026-12-19T11:00:00Z', 'status': 'scheduled',
             'status_note': 'delayed', 'read_at_utc': '2026-12-19T12:31:15Z', 'minute': None}
        l.stamp_availability({'generated_utc': STAMP, 'rows': [r]}, STAMP)
        marks = [m for m in r['derived_markers'] if m['type'] == 'delayed_window_passed']
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0]['derived_from'], 'file_clock')

    def test_a_marker_from_a_status_change_names_it(self):
        # half-time has no event of its own: the lane reports a status, so the marker has to say it was inferred
        row = {'match_key': 'k', 'kickoff_utc': '2026-12-19T13:00:00Z', 'status': 'live', 'minute': 40,
               'read_at_utc': '2026-12-19T13:45:00Z'}
        lane = {'matches': {'k': {'status': 'HT'}}}
        l.apply_lane({'rows': [row]}, lane, '2026-12-19T13:47:00Z')
        marks = [m for m in (row.get('derived_markers') or []) if m['type'] == 'half_time']
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0]['derived_from'], 'status_change')

    def test_no_derived_marker_is_written_without_its_origin(self):
        """A ratchet: every marker this module appends carries `derived_from`, or it is a value with no story."""
        import re
        src = open(os.path.join(ROOT, 'scripts', 'live_from_lane.py'), encoding='utf-8').read()
        appends = re.findall(r"marks\.append\(\{(.*?)\}\)", src, re.S)
        self.assertGreaterEqual(len(appends), 2)
        for block in appends:
            self.assertIn("'derived_from'", block, block[:120])


if __name__ == '__main__':
    unittest.main()
