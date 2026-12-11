"""A label never stands without its words, and two reads that disagree are not corroboration.

Measured 2026-12-11 on 25ae13828 + 0096c + 0097 + 0098:

- `scripts/fill_channels_from_centre.py` built each added row with `status: 'single-source'` beside
  `status_ar: None`: a corroboration claim with no words, for a time the row took from the centre's own projection,
  which is not a read of any page. Two rows in the served file carried exactly that shape.
- `2026-12-17|18:00|ys:494050|ys:9867` carried `kickoff_state: corroborated` while its two `kickoff_sources` stated
  different days (2026-12-16T20:00:00Z read on 2026-12-08, 2026-12-17T18:00:00Z read on 2026-12-10). Two reads that
  disagree are not corroboration; the state falls to the read that agrees with the published time and the other
  reading is kept in kickoff_conflict, where this file already keeps a reading that did not win.

A field the app renders follows the value it sits on: a claim carries the words for it, and a corroboration is
counted from reads that agree.
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fill_channels_from_centre as F

CHANNELS = os.path.join(ROOT, 'match_channels.json')
CLAIMS = ('single-source', 'confirmed', 'two-source', 'no-source', 'conflict')


def rows():
    with open(CHANNELS, encoding='utf-8') as f:
        return json.load(f)['matches']


def source_values(row):
    return {str(x.get('value_utc')) for x in (row.get('kickoff_sources') or [])
            if isinstance(x, dict) and x.get('value_utc')}


def centre_row(state):
    return {'kickoff_utc': '2027-01-02T15:00:00Z', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
            'home_team_id': 101745, 'away_team_id': 101745, 'kickoff_state': state}


class ALabelCarriesItsWords(unittest.TestCase):
    def test_a_claim_is_never_left_without_words(self):
        offenders = [row.get('match_key') for row in rows()
                     if row.get('status') in CLAIMS and not str(row.get('status_ar') or '').strip()]
        self.assertEqual([], offenders)

    def test_the_fill_says_preliminary_when_it_names_no_read(self):
        for state in (None, '', 'unrecorded', 'not_checked'):
            filled = F.from_centre(centre_row(state))
            self.assertEqual('no-source', filled['status'], state)
            self.assertEqual('الوقت مبدئي', filled['status_ar'], state)
            self.assertTrue(str(filled.get('status_note_ar') or '').strip(), state)

    def test_the_fill_keeps_the_label_the_centre_can_prove(self):
        cases = {'corroborated': ('confirmed', 'الموعد مؤكد من مصدرين'),
                 'recorded': ('single-source', 'الموعد من مصدر واحد'),
                 'single_source': ('single-source', 'الموعد من مصدر واحد')}
        for state, (status, words) in cases.items():
            filled = F.from_centre(centre_row(state))
            self.assertEqual(status, filled['status'], state)
            self.assertEqual(words, filled['status_ar'], state)

    def test_two_reads_that_disagree_are_not_corroboration(self):
        offenders = [row.get('match_key') for row in rows()
                     if row.get('kickoff_state') == 'corroborated' and len(source_values(row)) > 1]
        self.assertEqual([], offenders)

    def test_the_row_that_had_it_keeps_the_state_it_replaced(self):
        row = [r for r in rows() if r.get('match_key') == '2026-12-17|18:00|ys:494050|ys:9867'][0]
        self.assertEqual('single_source', row.get('kickoff_state'))
        self.assertEqual('corroborated', row.get('kickoff_state_previous'))
        self.assertEqual(row.get('kickoff_utc'), (row.get('kickoff_conflict') or {}).get('kept_time_utc'))
        self.assertTrue(str((row.get('kickoff_conflict') or {}).get('why') or '').strip())

    def test_a_row_that_gained_words_keeps_the_label_it_replaced(self):
        gained = [row for row in rows() if row.get('status_previous') == 'single-source'
                  and row.get('status') == 'confirmed']
        self.assertEqual(2, len(gained))
        for row in gained:
            self.assertEqual('الموعد مؤكد من مصدرين', row.get('status_ar'))
            self.assertTrue(str(row.get('status_note_ar') or '').strip(), row.get('match_key'))


if __name__ == '__main__':
    unittest.main()
