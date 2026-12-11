"""A published kickoff time is never called unannounced, and a time with no recorded source says it is preliminary.

Measured 2026-12-11 on 25ae13828: 60 rows published a kickoff_utc while their Arabic label read
`الموعد لم يُعلن بعد`. The card shows the time and the badge next to it denied the time existed. The label is
about the kickoff (docs/publishing-rules.md: `status` / `status_ar` stay the kickoff time), so the words follow
the value.

What the tree could prove about those 60 times: 6 carry a named source on the row or in the centre and are now
single-source (one of them corroborated by two live listings, so confirmed); 54 carry no reading anywhere (no
match_details shard, no kickoff_sources, no centre evidence, no entry in data/fixture_365_ids.json) and now read
`الوقت مبدئي`, which is a statement about the time the user is about to plan around, not about our bookkeeping.
No row among them carries a reading that contradicts its time.

The old words are kept on every row that changed: status_ar_previous holds `الموعد لم يُعلن بعد` and status_note_ar
says what was found.
"""
import json
import os
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
CHANNELS = os.path.join(ROOT, 'match_channels.json')
CENTER = os.path.join(ROOT, 'match_center.json')

OLD_AR = 'الموعد لم يُعلن بعد'
PRELIM_AR = 'الوقت مبدئي'


def rows():
    with open(CHANNELS, encoding='utf-8') as f:
        return json.load(f)['matches']


def centre():
    with open(CENTER, encoding='utf-8') as f:
        return {m.get('match_key'): m for m in json.load(f)['matches']}


def timed(row):
    return row.get('kickoff_utc') is not None


class TheLabelFollowsTheTime(unittest.TestCase):
    def test_no_row_with_a_time_says_the_time_was_not_announced(self):
        offenders = [row.get('match_key') for row in rows()
                     if timed(row) and str(row.get('status_ar') or '').strip() == OLD_AR]
        self.assertEqual([], offenders)

    def test_a_row_with_a_time_and_no_source_says_preliminary(self):
        for row in rows():
            if timed(row) and row.get('status') == 'no-source':
                self.assertEqual(PRELIM_AR, row.get('status_ar'), row.get('match_key'))

    def test_the_preliminary_words_need_a_time(self):
        for row in rows():
            if str(row.get('status_ar') or '').strip() == PRELIM_AR:
                self.assertTrue(timed(row), row.get('match_key'))

    def test_a_row_whose_source_is_named_does_not_say_no_source(self):
        for row in rows():
            if str(row.get('status_ar') or '').strip() == PRELIM_AR:
                self.assertNotEqual('single-source', row.get('status'), row.get('match_key'))
                self.assertNotEqual('confirmed', row.get('status'), row.get('match_key'))

    def test_the_words_it_replaced_are_kept_beside_it(self):
        # one of the sixty carried no label at all (status no-source with status_ar null), so its record says
        # the absence rather than a word it never had
        changed = [row for row in rows() if 'status_ar_previous' in row]
        self.assertEqual(60, len(changed))
        for row in changed:
            self.assertIn(row.get('status_ar_previous'), (OLD_AR, None), row.get('match_key'))
            self.assertTrue(str(row.get('status_note_ar') or '').strip(), row.get('match_key'))
            self.assertTrue(timed(row), row.get('match_key'))

    def test_the_rows_with_a_named_source_carry_their_previous_status(self):
        named = [row for row in rows() if row.get('status_previous') == 'no-source']
        self.assertEqual(6, len(named))
        for row in named:
            self.assertIn(row.get('status'), ('single-source', 'confirmed'), row.get('match_key'))

    def test_the_centre_word_for_a_refused_slot_reaches_the_channel_row(self):
        ce = centre()
        for row in rows():
            policy = row.get('kickoff_policy')
            if policy == 'unusual_slot':
                self.assertEqual('unusual_slot', (ce.get(row.get('match_key')) or {}).get('kickoff_policy'),
                                 row.get('match_key'))
                self.assertTrue(str(row.get('kickoff_policy_note') or '').strip(), row.get('match_key'))


if __name__ == '__main__':
    unittest.main()
