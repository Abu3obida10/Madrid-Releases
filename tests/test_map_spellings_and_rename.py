"""Every spelling of a verified competition keeps its key, and a key that leaves because the name moved says so.

Owner 2026-12-08 (main): a lane rewrote data/competition_canonical.json and data/competition_alias_table.json at
12:23Z and dropped تشامبيون شيب from both, so the build stopped creating that key for c365:1 and the guard read 268
values as lost and refused the write on every run after it. Two things are measured here: the canonical map's
spellings are a source of keys for a competition with a verified id, and a key that leaves the file because the
published name moved leaves a trace the guard can read instead of freezing the file forever.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_competition_tables as B  # noqa: E402

SECOND_TIER = 'تشامبيون شيب'
SECOND_TIER_NAME = 'دوري الدرجة الأولى الإنجليزي'
FRIENDLY_BUCKET = 'المباريات الودية للأندية'


def row(n, value):
    return {'rank': n, 'player_ar': 'player %d' % n, 'value': value}


class Spellings(unittest.TestCase):
    def test_a_verified_competition_keeps_the_spelling_its_map_entry_lists(self):
        # the real case: both data files dropped this spelling on 2026-12-08 and the key stopped being built
        groups = B.alias_groups()
        tied = [sp for base, sps in groups if base == SECOND_TIER_NAME or SECOND_TIER_NAME in sps
                for sp in ([base] + list(sps))]
        self.assertIn(SECOND_TIER, tied)

    def test_a_bucket_of_unlinked_names_is_not_one_competition(self):
        # the friendly bucket lists fourteen different competitions under one name: key; reading that list as a
        # group gave the first of them another competition's rows before it could be published
        for base, sps in B.alias_groups():
            names = [base] + list(sps)
            if FRIENDLY_BUCKET in names:
                self.assertEqual(names, [FRIENDLY_BUCKET], 'a name-keyed bucket was read as one competition')


class Rename(unittest.TestCase):
    def docs(self):
        rows = [row(1, 9), row(2, 7)]
        on_disk = {'competitions': {'old name': {'status': 'ok', 'canonical_id': 'c365:1',
                                                'scorers': rows, 'assists': rows}}}
        doc = {'competitions': {'new name': {'status': 'ok', 'canonical_id': 'c365:1',
                                             'scorers': list(rows), 'assists': list(rows)}}}
        return doc, on_disk

    def test_the_rename_is_recorded_on_the_entry_that_carries_the_rows(self):
        doc, on_disk = self.docs()
        self.assertEqual(B.record_renames(doc, on_disk), 1)
        traced = doc['competitions']['new name']['folded_keys']
        self.assertEqual(len(traced), 1)
        self.assertEqual(traced[0]['key'], 'old name')
        self.assertEqual(traced[0]['folded_into'], 'new name')
        self.assertEqual((traced[0]['scorers'], traced[0]['assists']), (2, 2))
        self.assertIn('moved to new name', traced[0]['reason'])

    def test_a_row_that_is_not_carried_anywhere_is_not_a_rename(self):
        doc, on_disk = self.docs()
        doc['competitions']['new name']['scorers'] = [row(1, 9), row(2, 6)]
        self.assertEqual(B.record_renames(doc, on_disk), 0)
        self.assertNotIn('folded_keys', doc['competitions']['new name'])

    def test_two_entries_carrying_the_same_rows_are_not_traced(self):
        doc, on_disk = self.docs()
        doc['competitions']['a third name'] = {'status': 'ok', 'canonical_id': 'c365:1',
                                               'scorers': [row(1, 9), row(2, 7)],
                                               'assists': [row(1, 9), row(2, 7)]}
        self.assertEqual(B.record_renames(doc, on_disk), 0)

    def test_the_guard_counts_what_the_trace_says_is_still_carried(self):
        doc, on_disk = self.docs()
        B.record_renames(doc, on_disk)
        saved = B.identical_fold_leaves(doc, on_disk)
        self.assertGreaterEqual(saved, B.nonnull(on_disk['competitions']['old name']))

    def test_the_trace_does_not_excuse_a_key_whose_rows_are_gone(self):
        doc, on_disk = self.docs()
        B.record_renames(doc, on_disk)
        doc['competitions']['new name']['scorers'] = []
        self.assertEqual(B.identical_fold_leaves(doc, on_disk), 0)


if __name__ == '__main__':
    unittest.main()
