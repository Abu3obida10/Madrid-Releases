"""The content guard names a crosswalk pair by its ys id, and refuses a row list it cannot name.

`ys_365_crosswalk.json` holds its pairs under `pairs`, and a pair carries `ys_id`, `c365`, `evidence`, `votes` and
`names` - none of the fields the guard used to name a row. So the file was compared by POSITION: dropping one pair
would have been reported as `row#95`, a number that names a different pair as soon as any row leaves the list, and
one nobody can act on. Measured 2026-12-16 while adding `--merge-existing` to the builder that writes it.

The rule is general, not a patch for one file: a row list the guard cannot name is refused rather than compared,
because an unnamed list is a file nobody has registered here.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

import guard_content_not_lost as G


def pair(ys_id, c365):
    return {'ys_id': ys_id, 'c365': c365, 'evidence': {'match_key': 'k', 'kickoff_utc': '2026-12-16T10:00:00Z'},
            'votes': 1, 'names': ['اسم']}


def doc(pairs, rejected=None):
    return json.dumps({'schema': 1, 'generated_at': '2026-12-16T12:00:00Z', 'pairs': pairs,
                       'conflicts': [], 'rejected': rejected or []})


class T(unittest.TestCase):
    def test_a_pair_is_named_by_its_ys_id(self):
        self.assertEqual(G.row_identity(pair('ys:10003', '28'), 0), 'ys_id=ys:10003')

    def test_a_lost_pair_is_named_not_counted(self):
        base = doc([pair('ys:1', '10'), pair('ys:2', '20'), pair('ys:3', '30')])
        local = doc([pair('ys:1', '10'), pair('ys:2', '20')])
        res = G.compare('ys_365_crosswalk.json', base, local)
        self.assertEqual(res['kind'], 'rows:pairs')
        self.assertEqual(res['missing'], ['ys_id=ys:3'])
        self.assertEqual(res['counts']['missing_rows'], 1)
        self.assertNotIn('unnamed', res, 'the file is nameable now, so it is compared')

    def test_a_pair_that_changed_its_competitor_is_not_a_lost_row(self):
        """The row is still there - it is the same ys id. A changed value is the builder's conflict to report, and
        the guard would be wrong to call it a removal: the pair did not leave, it changed."""
        base = doc([pair('ys:1', '10'), pair('ys:2', '20')])
        local = doc([pair('ys:1', '11'), pair('ys:2', '20')])
        res = G.compare('ys_365_crosswalk.json', base, local)
        self.assertEqual(res['missing'], [])

    def test_a_row_list_the_guard_cannot_name_is_refused_not_compared(self):
        base = json.dumps({'things': [{'foo': 1, 'bar': 2}, {'foo': 3, 'bar': 4}, {'foo': 7, 'bar': 8}]})
        local = json.dumps({'things': [{'foo': 1, 'bar': 2}, {'foo': 5, 'bar': 6}]})
        res = G.compare('mystery.json', base, local)
        self.assertIn('unnamed', res, 'a list of rows nobody can name is refused')
        self.assertEqual(res['unnamed']['key'], 'things')
        # 2026-12-17 (parent 08:19 EET): the count is the LOCAL list only. It used to be the union of base and local,
        # which made the line read `284 of 239 row(s)` - a number larger than the list it describes. The question is
        # how many rows of THIS build cannot be named, and this build carries two. The row that left is still named
        # `row#2`, a position rather than a row, and the base's three rows are in `base_rows` beside it.
        self.assertEqual(res['unnamed']['count'], 2, 'the rows of this build that cannot be named')
        self.assertEqual(res['unnamed']['fields'], ['bar', 'foo'], 'and the fields it does carry are printed')

    def test_a_named_row_list_with_no_loss_is_untouched(self):
        """A file that carries a list nobody registered is not stopped for that alone: only a LOSS it cannot name."""
        base = json.dumps({'source_degraded': [{'source': 'a', 'why': 'x'}, {'source': 'b', 'why': 'y'}]})
        local = json.dumps({'source_degraded': [{'source': 'a', 'why': 'x'}, {'source': 'b', 'why': 'z'}]})
        res = G.compare('live_ticks.json', base, local)
        self.assertEqual(res['missing'], [])

    def test_a_named_row_list_is_unaffected(self):
        base = json.dumps({'rows': [{'match_key': 'a'}, {'match_key': 'b'}]})
        local = json.dumps({'rows': [{'match_key': 'a'}]})
        res = G.compare('match_live.json', base, local)
        self.assertEqual(res['missing'], ['match_key=b'])
        self.assertNotIn('unnamed', res)

    def test_the_identity_list_carries_ys_id(self):
        self.assertIn('ys_id', G.IDENTITY)

    def test_the_three_lists_the_sample_found_are_nameable_now(self):
        """The three files measured on 2026-12-16 as answering to `row#N`: live_ticks, meta and input_freshness."""
        self.assertEqual(G.row_identity({'source': 'ys_url', 'why': 'x', 'fails': 2}, 0), 'source=ys_url')
        self.assertEqual(G.row_identity({'version': 389, 'sha256': 'abc', 'bytes': 1}, 0), 'version=389')
        # 69 of meta.json's 70 `superseded` rows carry no version at all - only their own hash names them
        self.assertEqual(G.row_identity({'sha256': 'def', 'bytes': 1, 'why': 'x'}, 0), 'sha256=def')
        self.assertEqual(G.row_identity({'file': 'pipeline/match_center.json', 'age_h': 0.3}, 0),
                         'file=pipeline/match_center.json')

    def test_a_source_row_that_leaves_is_named_and_not_refused(self):
        base = json.dumps({'source_degraded': [{'source': 'a', 'why': 'x'}, {'source': 'b', 'why': 'y'},
                                               {'source': 'c', 'why': 'z'}]})
        local = json.dumps({'source_degraded': [{'source': 'a', 'why': 'x'}, {'source': 'b', 'why': 'y'}]})
        res = G.compare('live_ticks.json', base, local)
        self.assertEqual(res['missing'], ['source=c'])
        self.assertNotIn('unnamed', res)

    def test_a_field_already_naming_a_row_keeps_winning(self):
        """Added at the end on purpose: a row that already had a name does not change its name today."""
        self.assertEqual(G.row_identity({'match_key': 'k', 'source': 's'}, 0), 'match_key=k')
        self.assertEqual(G.row_identity({'id': 7, 'version': 3}, 0), 'id=7')

    def test_every_added_field_carries_the_date_it_was_added(self):
        for field in ('ys_id', 'source', 'version', 'file', 'sha256'):
            self.assertEqual(G.IDENTITY_ADDED.get(field), '2026-12-16', field)


if __name__ == '__main__':
    unittest.main()


class TheSatelliteDirectoryIsNamedByWhereTheRowSits(unittest.TestCase):
    """2026-12-19: the composite registered for `pipeline/kingofsat_channels.json` was keyed with its directory.

    `row_identity` looks the map up by `os.path.basename(path)`, so that one entry never matched - every other key
    in IDENTITY_BY_FILE is a basename - and the guard refused the frequencies lane on 7874 of 7874 rows that carry
    none of IDENTITY (run 50430755429, 02:27:27Z, five push attempts). The registration was right and dead at the
    same time, which is the shape a test has to hold: not "the map has an entry", but "the entry is found".
    """

    ROW = {'position': '26.0E', 'satellite': 'Badr 8 21', 'frequency_mhz': 4100.0, 'polarity': 'L',
           'symbol_rate_ksps': 20000, 'fec': '2/3', 'standard': 'DVB-S2', 'channel': 'Télé Sahel',
           'country': 'Niger', 'packages': 'ORTN', 'encryption': 'Clear'}

    def test_the_entry_is_found_through_the_path_the_lane_passes(self):
        got = G.row_identity(self.ROW, 0, 'pipeline/kingofsat_channels.json')
        self.assertEqual('channel=Télé Sahel|satellite=Badr 8 21|position=26.0E|frequency_mhz=4100.0', got)

    def test_the_entry_is_found_through_a_bare_basename(self):
        got = G.row_identity(self.ROW, 0, 'kingofsat_channels.json')
        self.assertEqual('channel=Télé Sahel|satellite=Badr 8 21|position=26.0E|frequency_mhz=4100.0', got)

    def test_every_key_in_the_map_is_a_basename(self):
        # the lookup is by basename, so a key with a directory in it is an entry nothing can reach
        for key in G.IDENTITY_BY_FILE:
            self.assertEqual(os.path.basename(key), key, 'key %r is not a basename: row_identity cannot find it' % key)

    def test_a_row_missing_part_of_the_composite_is_not_named_by_a_partial_key(self):
        # a partial key would name two different rows the same; the guard refuses an unnamed row instead
        row = dict(self.ROW)
        row.pop('frequency_mhz')
        self.assertTrue(G.row_identity(row, 7, 'pipeline/kingofsat_channels.json').startswith('row#7'))
