"""A canon's time is the kickoff the row publishes, spelled the one way every lane spells it.

Owner 2026-12-08 (parent): match_channels wrote `2026-11-29T16:35:00` and match_center wrote the same value with
a Z, so a canon comparison across the two files had to normalise first, and a comparison that forgot silently
missed. The form is settled where the canon is written, in scripts/match_identity.py, and every writer goes
through it: build_canon.py for match_channels, live_identity.row_canon for match_live, build_match_center for the
centre. This pins the form, the repo files, and the two writers a test can reach.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_identity  # noqa: E402
import match_identity as M  # noqa: E402

FILES = (('match_channels.json', 'matches'), ('match_center.json', 'matches'), ('match_live.json', 'rows'))


class TheForm(unittest.TestCase):
    def test_a_naive_time_is_utc_and_gets_its_z(self):
        self.assertEqual(M.canon_time('2026-11-29T16:35:00'), '2026-11-29T16:35:00Z')

    def test_a_z_time_is_already_the_form(self):
        self.assertEqual(M.canon_time('2026-11-29T16:35:00Z'), '2026-11-29T16:35:00Z')

    def test_seconds_that_were_dropped_come_back(self):
        self.assertEqual(M.canon_time('2026-12-05T16:00Z'), '2026-12-05T16:00:00Z')

    def test_an_offset_is_converted_and_keeps_the_instant(self):
        self.assertEqual(M.canon_time('2026-12-05T18:35:00+02:00'), '2026-12-05T16:35:00Z')

    def test_no_time_is_not_a_time(self):
        for value in ('', None, 'NA', 'postponed'):
            self.assertEqual(M.canon_time(value), '', value)

    def test_the_key_is_the_time_then_the_two_sides(self):
        self.assertEqual(M.canon_key('2026-12-07T18:15:00', 'ys:1', 'ys:2'),
                         '2026-12-07T18:15:00Z|ys:1|ys:2')


class TheFiles(unittest.TestCase):
    def test_every_canon_states_the_kickoff_its_own_row_publishes(self):
        checked = 0
        for name, key in FILES:
            doc = json.load(open(os.path.join(ROOT, name), encoding='utf-8'))
            for row in doc.get(key) or []:
                canon = row.get('canon')
                kickoff = row.get('kickoff_utc') or ''
                if not canon or not kickoff:
                    continue
                self.assertEqual(canon.split('|')[0], kickoff,
                                 '%s %s: canon says %r, kickoff_utc says %r'
                                 % (name, row.get('match_key'), canon.split('|')[0], kickoff))
                checked += 1
        self.assertGreater(checked, 1200, 'the files shrank or the walk read nothing')

    def test_the_rows_that_state_a_time_with_no_kickoff_are_the_known_fourteen(self):
        # A separate defect, pinned so it cannot grow unseen and not fixed by this rule: fourteen rows in each
        # file carry a canon (and a match_key) that name a time while kickoff_utc is empty, and the centre spells
        # the same hole `NA`. Whether the canon's time or the empty kickoff_utc is the wrong one needs the source,
        # so the count is stated here rather than the data being bent to satisfy a check.
        counts = {}
        for name, key in FILES:
            doc = json.load(open(os.path.join(ROOT, name), encoding='utf-8'))
            counts[name] = sum(1 for row in doc.get(key) or []
                               if row.get('canon') and not row.get('kickoff_utc')
                               and (row.get('canon') or '').split('|')[0])
        self.assertEqual(counts, {'match_channels.json': 14, 'match_center.json': 14, 'match_live.json': 0})


class TheLiveWriter(unittest.TestCase):
    def test_a_live_row_spells_the_kickoff_the_way_the_files_do(self):
        self.assertEqual(live_identity.row_canon({'kickoff_utc': '2026-12-05T16:00:00Z'}, 'ys:1', 'ys:2'),
                         '2026-12-05T16:00:00Z|ys:1|ys:2')

    def test_a_row_with_no_kickoff_gets_no_canon(self):
        self.assertIsNone(live_identity.row_canon({'kickoff_utc': ''}, 'ys:1', 'ys:2'))
        self.assertIsNone(live_identity.row_canon({'kickoff_utc': '2026-12-05T16:00:00Z'}, None, 'ys:2'))


if __name__ == '__main__':
    unittest.main()
