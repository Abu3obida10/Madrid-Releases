"""A row whose key says NA must not carry a kickoff_utc, and the applier only clears what an op names.

The nine 2027-01-10 La Liga fixtures carried one minute for the whole round on both sides - the page printed a
single clock on all nine and match_channels carried a single clock on all nine - so neither number is a kickoff.
Publishing "time not announced" is the honest state, and the row has to actually stop publishing a time: the
applier can only overwrite a field, so the correction names the two it drops in `clear`. This pins both halves -
the applier's `clear` works, and the shipped patch uses it on every correction, because a correction that forgets
it produces a row that says the time is unknown while still naming one.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, 'scripts'))

import apply_match_channels_patch as A  # noqa: E402

PATCH_FILE = os.path.join(REPO, 'data', 'match_channels_patch_20270110_laliga.json')

FEED = {'matches': [{'match_key': '2027-01-10|14:00|ys:1|ys:2', 'date': '2027-01-10',
                     'kickoff_utc': '2027-01-10T14:00:00Z', 'kickoff_gmt': '14:00',
                     'canon': '2027-01-10T14:00:00Z|ys:1|ys:2'}]}
CORRECTION = {'retired_key': '2027-01-10|14:00|ys:1|ys:2',
              'new_key': '2027-01-10|NA|ys:1|ys:2',
              'clear': ['kickoff_utc', 'kickoff_gmt'],
              'row': {'date': '2027-01-10', 'match_key': '2027-01-10|NA|ys:1|ys:2',
                      'kickoff_time_unknown': True,
                      'kickoff_reason_ar': 'الوقت مش معلن'}}


class AnUnannouncedTimeCarriesNoClock(unittest.TestCase):

    def test_the_retired_time_does_not_survive_the_na_key(self):
        feed = json.loads(json.dumps(FEED))
        A.apply_patch(feed, {'corrections': [json.loads(json.dumps(CORRECTION))]})
        row = feed['matches'][0]
        self.assertEqual(row['match_key'], '2027-01-10|NA|ys:1|ys:2')
        self.assertTrue(row['kickoff_time_unknown'])
        # the field is cleared to None, which is the shape a row with no announced time already publishes
        self.assertIsNone(row['kickoff_utc'])
        self.assertIsNone(row['kickoff_gmt'])

    def test_the_shipped_patch_clears_the_time_on_every_correction(self):
        with open(PATCH_FILE, encoding='utf-8') as f:
            patch = json.load(f)
        self.assertTrue(patch['corrections'])
        for c in patch['corrections']:
            self.assertEqual(sorted(c.get('clear') or []), ['kickoff_gmt', 'kickoff_utc'],
                             '%s keeps a clock it should drop' % c['retired_key'])
            self.assertIsNone(c['row'].get('kickoff_utc'))
            self.assertTrue(c['row']['kickoff_time_unknown'])


if __name__ == '__main__':
    unittest.main()
