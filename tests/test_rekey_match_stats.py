"""rekey_match_stats.py has to find the centre row when the key is the thing that moved.

Owner 2026-12-09 (parent 09:42). The tool looked the centre row up by the stats row's own match_key, then by the
app key computed from the centre - and both of those are the value the tool exists to change. So on the one row it
was written for (غزل المحلة × الأهلي, stats keyed 2026-12-10|20:00, centre on 2026-12-10|18:00) it printed "no
match_center row" and left the row exactly as it was: an instrument that assumes the thing it came to repair is
still intact passes the easy cases and silently skips the broken one.

The ids never disagree, so the pair is the join, the same rule build_match_stats.rekey_to_centre_by_ids uses.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import rekey_match_stats  # noqa: E402


def _centre_row(key, kickoff):
    return {'match_key': key, 'kickoff_utc': kickoff, 'date': kickoff[:10],
            'home_team_id': '101752', 'away_team_id': '101745',
            'home_ar': 'غزل المحلة', 'away_ar': 'الأهلي المصري'}


class RekeyFindsTheCentreRowWhenTheKeyMoved(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        json.dump({'matches': [_centre_row('2026-12-10|18:00|ys:101752|ys:101745', '2026-12-10T18:00:00Z')]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'), ensure_ascii=False)
        # the stats row still carries the reading the centre refused, and the name spelling differs - both of the
        # old lookups miss it, which is the whole point
        json.dump({'matches': [{'match_key': '2026-12-10|20:00|ys:101752|ys:101745',
                                'kickoff_utc': '2026-12-10T20:00:00Z',
                                'home_name_ar': 'غزل المحلة', 'away_name_ar': 'الأهلي'}]},
                  open(os.path.join(self.d, 'match_stats.json'), 'w'), ensure_ascii=False)

    def test_the_row_moves_onto_the_centre_key(self):
        rc = rekey_match_stats.main(['--root', self.d, '--write'])
        self.assertEqual(rc, 0)
        doc = json.load(open(os.path.join(self.d, 'match_stats.json')))
        self.assertEqual([m['match_key'] for m in doc['matches']],
                         ['2026-12-10|18:00|ys:101752|ys:101745'])

    def test_the_old_key_still_resolves(self):
        rekey_match_stats.main(['--root', self.d, '--write'])
        doc = json.load(open(os.path.join(self.d, 'match_stats.json')))
        self.assertEqual((doc.get('key_map') or {}).get('2026-12-10|20:00|ys:101752|ys:101745'),
                         '2026-12-10|18:00|ys:101752|ys:101745')

    def test_a_dry_run_writes_nothing(self):
        before = open(os.path.join(self.d, 'match_stats.json')).read()
        rekey_match_stats.main(['--root', self.d])
        self.assertEqual(open(os.path.join(self.d, 'match_stats.json')).read(), before)


class EveryWriterMovesTheStamp(unittest.TestCase):
    """Owner 2026-12-09 (parent 10:13): a writer that touches match_stats.json moves its updated_at.

    This one rewrote rows and left the stamp at 05:06:09Z while the content changed at 09:43 - four and a half
    hours of a file that says it has not been touched while it has. A reader that trusts the stamp reads stale data.
    """

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        json.dump({'matches': [_centre_row('2026-12-10|18:00|ys:101752|ys:101745', '2026-12-10T18:00:00Z')]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'), ensure_ascii=False)
        json.dump({'updated_at': '2026-12-09T05:06:09Z',
                   'matches': [{'match_key': '2026-12-10|20:00|ys:101752|ys:101745',
                                'kickoff_utc': '2026-12-10T20:00:00Z'}]},
                  open(os.path.join(self.d, 'match_stats.json'), 'w'), ensure_ascii=False)

    def test_the_stamp_moves_to_this_write(self):
        os.environ['REKEY_NOW'] = '2026-12-09T10:30:00Z'
        try:
            rekey_match_stats.main(['--root', self.d, '--write'])
        finally:
            os.environ.pop('REKEY_NOW', None)
        doc = json.load(open(os.path.join(self.d, 'match_stats.json')))
        self.assertEqual(doc.get('updated_at'), '2026-12-09T10:30:00Z')

    def test_a_dry_run_leaves_the_stamp_alone(self):
        rekey_match_stats.main(['--root', self.d])
        doc = json.load(open(os.path.join(self.d, 'match_stats.json')))
        self.assertEqual(doc.get('updated_at'), '2026-12-09T05:06:09Z')


if __name__ == '__main__':
    unittest.main()
