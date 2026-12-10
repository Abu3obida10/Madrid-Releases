import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_ys_365_crosswalk as X  # noqa: E402


class PinnedPairs(unittest.TestCase):
    def test_a_pinned_pair_joins_the_pairs_and_says_it_was_pinned(self):
        pairs, conflicts = [], []
        added = X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '9', 'نادي', 'دوري')])
        self.assertEqual(added, [('ys:1', '9')])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]['ys_id'], 'ys:1')
        self.assertEqual(pairs[0]['c365'], '9')
        self.assertTrue(pairs[0]['pinned'])
        self.assertEqual(pairs[0]['votes'], 0)
        self.assertEqual(pairs[0]['evidence']['source'], 'pinned')
        self.assertNotIn('reverification', pairs[0]['evidence'])  # a bare pair claims no check
        self.assertEqual(conflicts, [])

    def test_a_pinned_pair_carries_its_marker_into_the_file(self):
        pairs, conflicts = [], []
        X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '9', 'نادي', 'دوري',
                                                 'read from the fixture the two feeds share',
                                                 X.RECORDED_NOT_REVERIFIED)])
        self.assertEqual(pairs[0]['evidence']['reverification'], X.RECORDED_NOT_REVERIFIED)
        self.assertEqual(pairs[0]['evidence']['because'], 'read from the fixture the two feeds share')

    def test_a_pair_the_votes_already_found_is_not_added_twice(self):
        pairs = [{'ys_id': 'ys:1', 'c365': '9', 'evidence': {'source': 'kickoff'}, 'votes': 2, 'names': ['نادي']}]
        conflicts = []
        added = X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '9', 'نادي', 'دوري')])
        self.assertEqual(added, [])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]['votes'], 2)
        self.assertNotIn('pinned', pairs[0])
        self.assertEqual(conflicts, [])

    def test_a_pinned_pair_that_contradicts_a_vote_is_a_conflict_and_the_vote_stays(self):
        pairs = [{'ys_id': 'ys:1', 'c365': '9', 'evidence': {}, 'votes': 1, 'names': []}]
        conflicts = []
        added = X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '10', 'نادي', 'دوري'),
                                                         ('ys:2', '9', 'تاني', 'دوري')])
        self.assertEqual(added, [])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]['c365'], '9')
        self.assertEqual(len(conflicts), 2)
        self.assertTrue(all('pinned pair contradicts' in c['reason'] for c in conflicts))

    def test_the_pinned_list_holds_the_pairs_the_gap_reports_listed(self):
        # Owner 2026-12-08 (parent 13:04Z): the eight Egyptian Premier League pairs join the eight the gap report
        # listed, so the list is sixteen. What this test guards is unchanged: every pair is unique on both sides and
        # well formed, so a slip in a hand-written pair cannot silently point a match at the wrong club.
        self.assertGreaterEqual(len(X.PINNED), 8)
        self.assertEqual(len({p[0] for p in X.PINNED}), len(X.PINNED))
        self.assertEqual(len({p[1] for p in X.PINNED}), len(X.PINNED))
        for ys_id, c365, name, comp in [p[:4] for p in X.PINNED]:
            self.assertTrue(ys_id.startswith('ys:'))
            self.assertTrue(ys_id.split(':')[1].isdigit())
            self.assertTrue(c365.isdigit())
            self.assertTrue(name.strip())
            self.assertTrue(comp.strip())

    def test_every_pinned_pair_says_where_the_identity_was_read(self):
        # parent 2026-12-11: a pair without a source is a number, not a value. A hand-written pair carries the page
        # or the fixture it was read from, so the next reader can check it instead of trusting it - and says how far
        # that source was checked, so a note carried from an older round is not read as a check made today.
        for entry in X.PINNED:
            self.assertEqual(len(entry), 6, entry)
            self.assertGreater(len(entry[4].strip()), 40, entry)
            self.assertIn(entry[5], (X.REVERIFIED_NOW, X.RECORDED_NOT_REVERIFIED), entry)

    def test_only_the_pairs_read_in_this_round_are_marked_reverified(self):
        # the sixteen older pairs were carried in from the notes that first recorded them: nobody went back to the
        # page for them this round, so they are recorded_not_reverified. If this list grows, it grew because someone
        # re-read the source, not because a pair was re-typed.
        reverified = sorted(e[0] for e in X.PINNED if e[5] == X.REVERIFIED_NOW)
        self.assertEqual(reverified, ['ys:8559'])
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
        cw = json.load(open(os.path.join(root, 'ys_365_crosswalk.json'), encoding='utf-8'))
        pinned = [p for p in cw.get('pairs') or [] if p.get('pinned')]
        self.assertTrue(pinned)
        for pair in pinned:
            want = X.REVERIFIED_NOW if pair['ys_id'] in reverified else X.RECORDED_NOT_REVERIFIED
            self.assertEqual(pair['evidence'].get('reverification'), want, pair['ys_id'])

    def test_bolton_joins_by_id_in_the_file_the_lane_reads(self):
        # the Championship reported «بولتون وانديررز: not in the published table» because 365 spells the club
        # «بولتون وانديررز» and the reference «بولتون واندررز»: no id pair and no name match. The pair was proven from
        # the fixture both feeds carry, and it must land on the id the comparison joins on.
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
        cw = json.load(open(os.path.join(root, 'ys_365_crosswalk.json'), encoding='utf-8'))
        pair = [p for p in cw.get('pairs') or [] if p.get('ys_id') == 'ys:8559']
        self.assertEqual(len(pair), 1)
        self.assertEqual(str(pair[0]['c365']), '118')
        self.assertIn('4745987', pair[0]['evidence']['because'])
        self.assertEqual(pair[0]['evidence']['reverification'], X.REVERIFIED_NOW)
        standings = json.load(open(os.path.join(root, 'competition_standings.json'), encoding='utf-8'))
        rows = [r for t in standings['competitions']['دوري الدرجة الأولى الإنجليزي'].get('tables') or []
                for r in t.get('rows') or []]
        bolton = [r for r in rows if 'بولتون' in (r.get('name_ar') or '')]
        self.assertEqual(len(bolton), 1)
        self.assertEqual(str(pair[0]['c365']), str(bolton[0]['source_competitor_id']))


if __name__ == '__main__':
    unittest.main()
