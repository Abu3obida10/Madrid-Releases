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
        self.assertEqual(pairs[0]['evidence']['because'],
                         X.NOT_REVERIFIED + 'read from the fixture the two feeds share')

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
            self.assertIn(len(entry), (6, 7), entry)
            self.assertGreater(len(entry[4].strip()), 40, entry)
            self.assertIn(entry[5], (X.REVERIFIED_NOW, X.RECORDED_NOT_REVERIFIED), entry)
            if len(entry) == 7:
                # the read time travels with the pair that was read, so the file's stamp is derived from it
                self.assertEqual(entry[5], X.REVERIFIED_NOW, entry)
                self.assertRegex(entry[6], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z$', entry)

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

    def test_a_pair_carried_from_an_older_note_claims_no_check(self):
        # the note says a page was read on 2026-12-06; nobody went back this round, so the pair may not carry a
        # field saying the page was checked and agreed. The field is absent, not rewritten to a softer claim.
        pairs, conflicts = [], []
        X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '9', 'نادي', 'دوري',
                                                 'the PINNED header of 2026-12-06: checked by hand',
                                                 X.RECORDED_NOT_REVERIFIED)])
        self.assertNotIn('checked', pairs[0]['evidence'])
        self.assertNotIn('read_at', pairs[0]['evidence'])
        self.assertEqual(pairs[0]['evidence']['reverification'], X.RECORDED_NOT_REVERIFIED)

    def test_a_pair_read_this_round_says_so_and_says_when(self):
        pairs, conflicts = [], []
        X.merge_pinned(pairs, conflicts, pinned=[('ys:2', '10', 'نادي', 'دوري', 'read from the fixture',
                                                 X.REVERIFIED_NOW, '2026-12-10T23:05Z')])
        ev = pairs[0]['evidence']
        self.assertIn('checked', ev)
        self.assertIn('this round', ev['checked'])
        self.assertEqual(ev['read_at'], '2026-12-10T23:05Z')

    def test_a_pair_called_reverified_without_a_read_time_is_refused(self):
        # the moment is what makes the claim checkable and what the file's stamp is derived from: without it the
        # pair is a number with a label on it.
        with self.assertRaises(ValueError):
            X.merge_pinned([], [], pinned=[('ys:3', '11', 'نادي', 'دوري', 'read from the fixture',
                                            X.REVERIFIED_NOW)])

    def test_a_carried_note_says_it_was_not_reverified(self):
        # two voices in one row: the status says not verified and the note says checked. The note keeps every word
        # it was recorded with and gains its status in front of it, so no field in the row claims a check on its own.
        pairs, conflicts = [], []
        X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '9', 'نادي', 'دوري',
                                                 'the PINNED header of 2026-12-06: checked by hand',
                                                 X.RECORDED_NOT_REVERIFIED),
                                                 ('ys:2', '10', 'تاني', 'دوري', 'read from the fixture',
                                                  X.REVERIFIED_NOW, '2026-12-10T23:05Z')])
        old, new = pairs[0]['evidence'], pairs[1]['evidence']
        self.assertTrue(old['because'].startswith(X.NOT_REVERIFIED), old['because'])
        self.assertIn('checked by hand', old['because'], 'the note itself is carried, not replaced')
        self.assertNotIn(X.NOT_REVERIFIED.strip(), new['because'])

    def test_no_pinned_row_in_the_file_speaks_with_two_voices(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
        cw = json.load(open(os.path.join(root, 'ys_365_crosswalk.json'), encoding='utf-8'))
        pinned = [p for p in cw.get('pairs') or [] if p.get('pinned')]
        self.assertTrue(pinned)
        for pair in pinned:
            ev = pair['evidence']
            if ev.get('reverification') == X.REVERIFIED_NOW:
                self.assertNotIn(X.NOT_REVERIFIED.strip(), ev['because'], pair['ys_id'])
            else:
                self.assertTrue(ev['because'].startswith(X.NOT_REVERIFIED), pair['ys_id'])

    def test_the_file_carries_no_check_it_did_not_make(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
        cw = json.load(open(os.path.join(root, 'ys_365_crosswalk.json'), encoding='utf-8'))
        pinned = [p for p in cw.get('pairs') or [] if p.get('pinned')]
        self.assertTrue(pinned)
        for pair in pinned:
            ev = pair['evidence']
            if ev.get('reverification') == X.REVERIFIED_NOW:
                self.assertIn('checked', ev, pair['ys_id'])
                self.assertTrue(ev.get('read_at'), pair['ys_id'])
            else:
                self.assertNotIn('checked', ev, pair['ys_id'])
                self.assertNotIn('read_at', ev, pair['ys_id'])

    def test_the_stamp_is_not_older_than_the_content_it_carries(self):
        # the file said generated_at 2026-12-07 while carrying a pair read on 2026-12-11: a patch had added the
        # read and left the stamp behind, so the served file claimed to be older than its own evidence. Both
        # stamps are derived now, and a patch that moves one without the other fails here instead of shipping.
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
        cw = json.load(open(os.path.join(root, 'ys_365_crosswalk.json'), encoding='utf-8'))
        newest = X.content_as_of(cw)
        self.assertTrue(newest, 'the file carries at least one read time')
        self.assertEqual(cw.get('content_as_of'), newest,
                         'content_as_of is the newest read the file itself carries, not a value typed beside it')
        self.assertGreaterEqual(cw['generated_at'], cw['content_as_of'],
                                'a file written after its newest read, never before it')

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
