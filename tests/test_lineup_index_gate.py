"""The lineup file the app reads has a reader in the gate.

Owner 2026-12-09 (parent 09:53): the dated shards lineups_YYYYMMDD.json were published for eighteen days and nothing
read them, while lineups_index.json - the file the app's own Kotlin names - was not in the gate at all. The gate had
been measuring the dead copy instead of the live one, which is worse than no coverage because it reads as coverage.

Three rules, the ones that survive from the shard check: every row names a fixture the centre still carries, every
row that points at a lineup file points at one that exists, and counts.matches equals the rows. All three are zero
or exact on the served file today (2026-12-09T07:52Z, 589 rows), so this cannot fire on a healthy feed.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import validate_feeds as V  # noqa: E402

NOW = '2026-12-09T08:00:00Z'


class TheServedIndex(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(os.path.join(self.d, 'lineups'))
        json.dump({'matches': [{'match_key': '2026-12-09|17:00|ys:1|ys:2'},
                               {'match_key': '2026-12-09|19:00|ys:3|ys:4'}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'lineup_source': 's'}, open(os.path.join(self.d, 'lineups', 'm1.json'), 'w'))

    def tearDown(self):
        shutil.rmtree(self.d)

    def write(self, rows, counts=None):
        doc = {'schema': 1, 'counts': counts if counts is not None else {'matches': len(rows)}, 'matches': rows}
        json.dump(doc, open(os.path.join(self.d, 'lineups_index.json'), 'w'))

    def checks(self):
        res = V.check_lineup_index(self.d, NOW)
        return {e['check']: e['count'] for e in res['errors']}

    def test_a_clean_index_raises_nothing(self):
        self.write({'2026-12-09|17:00|ys:1|ys:2': {'file': 'lineups/m1.json', 'lineup_type': 'standard'},
                    '2026-12-09|19:00|ys:3|ys:4': {'file': None, 'lineup_type': 'not_covered'}})
        self.assertEqual(self.checks(), {})

    def test_a_key_the_centre_dropped_is_named(self):
        self.write({'2026-12-09|17:00|ys:1|ys:2': {'file': None, 'lineup_type': 'not_covered'},
                    '2026-12-08|17:00|old|key': {'file': None, 'lineup_type': 'standard'}})
        self.assertEqual(self.checks(), {'index_dead_key': 1})

    def test_a_row_pointing_at_a_file_that_is_not_there_is_named(self):
        self.write({'2026-12-09|17:00|ys:1|ys:2': {'file': 'lineups/gone.json', 'lineup_type': 'standard'}})
        self.assertEqual(self.checks(), {'index_file_missing': 1})

    def test_counts_that_do_not_equal_the_rows_fail(self):
        self.write({'2026-12-09|17:00|ys:1|ys:2': {'file': None, 'lineup_type': 'not_covered'}},
                   counts={'matches': 2})
        self.assertEqual(self.checks(), {'index_counts': 1})

    def test_a_tree_without_the_file_is_not_judged(self):
        self.assertIsNone(V.check_lineup_index(self.d, NOW))

    def test_a_file_that_does_not_parse_is_an_error_not_a_skip(self):
        open(os.path.join(self.d, 'lineups_index.json'), 'w').write('{not json')
        self.assertEqual(self.checks(), {'parse': 1})

    def test_a_file_with_no_matches_map_is_an_error_not_a_skip(self):
        json.dump({'schema': 1, 'matches': [1, 2]}, open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        self.assertEqual(self.checks(), {'matches_not_a_map': 1})


if __name__ == '__main__':
    unittest.main()
