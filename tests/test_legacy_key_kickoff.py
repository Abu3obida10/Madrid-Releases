"""A legacy key names the same kickoff as the row that carries it, or it is not a legacy key.

Owner 2026-12-07: a key carrying another match's date and time passes every shape check and joins a reader to
the wrong row. It is the same defect class as a display name in an id field, so the rule is mechanical: same
date, same time, or the key leaves legacy_keys and its value is kept in rejected_legacy_keys.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
CENTER = os.path.join(ROOT, 'match_center.json')


def row(key, legacy):
    return {'match_key': key, 'legacy_keys': list(legacy)}


class SplitLegacyKeys(unittest.TestCase):
    def test_a_key_with_the_same_kickoff_stays(self):
        r = row('2026-12-06|13:00|al-ahly|zamalek', ['2026-12-06|13:00|ys:1|ys:2'])
        kept, rejected = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (1, 0))
        self.assertEqual(r['legacy_keys'], ['2026-12-06|13:00|ys:1|ys:2'])
        self.assertNotIn('rejected_legacy_keys', r)

    def test_a_key_with_another_date_leaves_the_row_and_is_recorded(self):
        bad = '2027-01-08|17:00|raja-club-athletic|al-ahly-egypt'
        r = row('2026-12-20|16:00|ys:101745|ys:102049',
                ['2026-12-20|16:00|ys:101745|ys:102049', bad])
        kept, rejected = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (1, 1))
        self.assertNotIn(bad, r['legacy_keys'])
        self.assertEqual([j['key'] for j in r['rejected_legacy_keys']], [bad])
        self.assertIn('2027-01-08', r['rejected_legacy_keys'][0]['why'])

    def test_a_key_with_the_same_date_and_another_time_leaves_the_row(self):
        bad = '2026-12-05|16:35|ys:10260|ys:8669'
        r = row('2026-12-05|15:00|ys:10260|ys:8669', [bad])
        kept, rejected = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (0, 1))
        self.assertNotIn('legacy_keys', r)
        self.assertEqual(r['rejected_legacy_keys'][0]['key'], bad)

    def test_a_key_with_no_time_leaves_the_row(self):
        r = row('2026-12-06|13:00|a|b', ['2026-12-06'])
        kept, rejected = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (0, 1))

    def test_a_second_run_is_stable(self):
        r = row('2026-12-06|13:00|a|b', ['2026-12-07|13:00|c|d'])
        B.split_legacy_keys([r])
        once = json.dumps(r, sort_keys=True)
        B.split_legacy_keys([r])
        self.assertEqual(once, json.dumps(r, sort_keys=True))


class ServedFile(unittest.TestCase):
    """The published centre: no row may carry a legacy key that disagrees with its own kickoff."""

    def setUp(self):
        with open(CENTER, encoding='utf-8') as f:
            self.rows = json.load(f)['matches']

    def test_no_legacy_key_names_another_kickoff(self):
        bad = []
        for r in self.rows:
            own = str(r.get('match_key') or '').split('|')
            if len(own) < 2:
                continue
            for k in r.get('legacy_keys') or []:
                part = str(k).split('|')
                if len(part) < 2 or part[0] != own[0] or part[1] != own[1]:
                    bad.append((r['match_key'], k))
        self.assertEqual(bad, [], '%d legacy keys name another kickoff: %r' % (len(bad), bad[:5]))

    def test_a_rejected_key_is_recorded_with_its_value(self):
        for r in self.rows:
            for j in r.get('rejected_legacy_keys') or []:
                self.assertTrue(j.get('key'), r.get('match_key'))
                self.assertTrue(j.get('why'), r.get('match_key'))
                self.assertNotIn(j['key'], r.get('legacy_keys') or [], r.get('match_key'))


if __name__ == '__main__':
    unittest.main()
