"""A field two sources agree on is served even when the match id is unproved, and nothing else is.

2026-12-10: every field, not only the core ones, and the unconfirmed field is not written into `stats` at all -
not null and not zero. `stats_fields_present` lists the keys the row really serves.

The row is the one `label_ys_ids` leaves behind when a fixture's id is a number no run has proved: every number it
was read with sits in `stats_unverified`, and the details screen draws nothing at all. 207 of those fields on the
served file carry the same value from FotMob and from YSscores - the id is unknown, the number is not. Those are
served; a single-source field, a disagreeing field and a field with a missing side are not, and a withheld field is
absent rather than null or 0, because the screen prints a 0 as a measurement.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_stats as bms  # noqa: E402

KEY = '2026-11-30|15:30|h3aa82c0e|h94b11d17'


def _field(key, status='verified', home=5, away=7, sources=None, core=True):
    if sources is None:
        sources = [{'source': 'FotMob', 'url': 'https://www.fotmob.com/match/1', 'read_at_utc': 'R',
                    'home': home, 'away': away},
                   {'source': 'YSscores', 'url': 'https://www.ysscores.com/x', 'read_at_utc': 'R',
                    'home': home, 'away': away}]
    return {'key': key, 'label_ar': key, 'core': core, 'status': status, 'home': home, 'away': away,
            'sources': sources}


def _row(fields, **kw):
    row = {'match_key': KEY, 'state': 'finished', 'stats_unverified': fields,
           'stats_state': 'unverified_id', 'stats_unverified_reason': 'the id is not proved',
           'fotmob_id_source': 'ys_number_unverified'}
    row.update(kw)
    return row


def _run(row):
    rows = [row]
    out = bms.serve_agreed_stats(rows, quiet=True)
    return rows[0], out


class ServeAgreed(unittest.TestCase):
    def test_two_sources_agreeing_is_served_and_the_single_source_field_is_not(self):
        row, out = _run(_row([_field('shots'), _field('corners', status='single-source',
                                                      sources=[{'source': 'FotMob', 'home': 3, 'away': 4}])]))
        self.assertEqual([f['key'] for f in row['stats']], ['shots'])
        self.assertEqual(row['stats_source'], 'two_sources')
        self.assertEqual(row['stats_fields_present'], ['shots'])
        self.assertEqual([f['key'] for f in row['stats_unverified']], ['corners'])
        self.assertEqual(out['rows'], 1)
        self.assertEqual(out['fields'], 1)
        self.assertEqual(out['withheld'], 1)

    def test_a_withheld_field_is_absent_and_never_a_null_or_a_zero(self):
        row, _ = _run(_row([_field('shots'), _field('corners', status='single-source',
                                                     sources=[{'source': 'FotMob', 'home': 3, 'away': 4}])]))
        served = {f['key']: f for f in row['stats']}
        self.assertNotIn('corners', served)
        for f in row['stats']:
            self.assertIsNotNone(f['home'])
            self.assertIsNotNone(f['away'])
        # the key list is the screen's answer to "what exists", so a key it does not serve cannot appear in it
        self.assertNotIn('corners', row['stats_fields_present'])

    def test_the_label_alone_is_not_agreement_a_verified_field_with_one_source_stays_withheld(self):
        one = _field('possession', sources=[{'source': 'FotMob', 'home': 33, 'away': 67}])
        self.assertEqual(one['status'], 'verified')
        row, out = _run(_row([one]))
        self.assertNotIn('stats', row)
        self.assertEqual(out['rows'], 0)
        self.assertNotIn('stats_fields_present', row)

    def test_two_sources_that_disagree_are_not_agreement(self):
        two = _field('shots', sources=[{'source': 'FotMob', 'home': 6, 'away': 29},
                                       {'source': 'YSscores', 'home': 6, 'away': 28}])
        row, _ = _run(_row([two]))
        self.assertNotIn('stats', row)

    def test_the_same_source_twice_is_one_reading(self):
        twice = _field('shots', sources=[{'source': 'FotMob', 'home': 6, 'away': 29},
                                         {'source': 'FotMob', 'home': 6, 'away': 29}])
        row, _ = _run(_row([twice]))
        self.assertNotIn('stats', row)

    def test_the_same_percentage_printed_two_ways_is_agreement(self):
        # measured on the served file: FotMob writes 61 and YSscores "61%" for the same possession, and the field's
        # own status already read that as agreement - a string comparison would have dropped all 31 of them
        pct = _field('possession', home=61, away=39,
                     sources=[{'source': 'FotMob', 'home': 61, 'away': 39},
                              {'source': 'YSscores', 'home': '61%', 'away': '39%'}])
        row, _ = _run(_row([pct]))
        self.assertEqual([f['key'] for f in row['stats']], ['possession'])
        self.assertEqual((row['stats'][0]['home'], row['stats'][0]['away']), (61, 39))

    def test_a_field_with_a_missing_side_stays_withheld(self):
        hole = _field('xg', sources=[{'source': 'FotMob', 'home': 1.2, 'away': None},
                                     {'source': 'YSscores', 'home': 1.2, 'away': None}])
        row, _ = _run(_row([hole]))
        self.assertNotIn('stats', row)

    def test_when_every_field_is_agreed_the_sentence_about_withholding_goes_with_it(self):
        row, _ = _run(_row([_field('shots'), _field('corners')]))
        self.assertEqual(len(row['stats']), 2)
        for gone in ('stats_unverified', 'stats_state', 'stats_unverified_reason'):
            self.assertNotIn(gone, row)

    def test_a_row_that_already_serves_stats_is_left_alone_and_still_lists_its_fields(self):
        served = [_field('shots')]
        row, out = _run(_row([_field('corners')], stats=served))
        self.assertEqual(row['stats'], served)
        self.assertNotIn('stats_source', row)
        self.assertEqual(row['stats_fields_present'], ['shots'])
        self.assertEqual(out['rows'], 0)

    def test_a_row_with_no_stats_carries_no_field_list_rather_than_an_empty_one(self):
        row, _ = _run({'match_key': KEY, 'state': 'not_read', 'stats': []})
        self.assertNotIn('stats_fields_present', row)

    def test_the_screens_two_companion_fields_are_built_for_a_promoted_xg(self):
        row, _ = _run(_row([_field('xg', home=1.2, away=0.8)]))
        self.assertEqual(row['stats'][0]['xg_num'], {'home': 1.2, 'away': 0.8})

    def test_the_list_follows_the_order_the_row_serves(self):
        row, _ = _run(_row([_field('shots'), _field('corners'), _field('possession')]))
        self.assertEqual(row['stats_fields_present'], ['shots', 'corners', 'possession'])


if __name__ == '__main__':
    unittest.main()
