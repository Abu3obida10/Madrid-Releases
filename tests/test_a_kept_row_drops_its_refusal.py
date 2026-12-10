#!/usr/bin/env python3
"""A row the slot table keeps does not carry the sentence from the pass that refused it.

Pipeline parent 2026-12-10: the Premier League's 20:15 went into the table with its evidence on 2026-12-09, and five
served rows kept `kickoff_conflict {why: impossible_slot}` and the Arabic note that says the announced time is not one
the competition plays. The verdict moved and the sentence stayed. The fix is a rule, not a cleanup of those five rows:
any row whose slot state is kept carries no conflict record and no refusal note.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import kickoff_policy as K  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)
SLOTS = {'الدوري الإنجليزي': [{'utc': {'20:15'}, 'lo': None, 'hi': None, 'days': 'any', 'evidence': {}}]}


def row(key='2026-12-29|20:15|ys:1|ys:2', comp='الدوري الإنجليزي'):
    return {'match_key': key, 'date': key[:10], 'competition_ar': comp, 'kickoff_utc': '2026-12-29T20:15:00Z',
            'status': 'scheduled', 'match_state': 'scheduled',
            'kickoff_conflict': {'why': 'impossible_slot', 'kept_time_utc': '2026-12-29T20:15:00Z',
                                 'reason_ar': 'الوقت المعلن مش من أوقات البطولة المسجّلة عندنا'},
            'kickoff_policy': 'impossible_slot',
            'kickoff_reason_ar': 'الوقت المعلن مش من أوقات البطولة المسجّلة عندنا'}


class AKeptRowDropsItsRefusal(unittest.TestCase):
    def test_a_kept_row_keeps_no_conflict_record(self):
        rec = row()
        K.apply([rec], slots=SLOTS, pins={'corrections': [], 'not_announced': []}, now=NOW)
        self.assertEqual(K.SLOT_KEPT, rec['kickoff_slot_state'])
        self.assertNotIn('kickoff_conflict', rec, 'the verdict changed; the old sentence goes with it')
        self.assertNotIn('kickoff_reason_ar', rec)
        self.assertNotIn('kickoff_policy', rec)

    def test_a_row_the_table_still_refuses_keeps_its_record(self):
        rec = row(key='2026-12-29|18:00|ys:1|ys:2')
        rec['kickoff_utc'] = '2026-12-29T18:00:00Z'
        K.apply([rec], slots=SLOTS, pins={'corrections': [], 'not_announced': []}, now=NOW)
        self.assertEqual(K.SLOT_UNUSUAL, rec['kickoff_slot_state'])
        self.assertIn('kickoff_conflict', rec, 'a row still refused keeps what it was refused for')

    def test_the_rule_is_in_the_kept_branch_not_a_cleanup_list(self):
        src = open(os.path.join(ROOT, 'scripts', 'kickoff_policy.py'), encoding='utf-8').read()
        self.assertIn('_drop_refusal(rec)', src)
        self.assertNotIn('2026-12-29|20:15', src, 'no fixture key may be written into the policy')


if __name__ == '__main__':
    unittest.main()
