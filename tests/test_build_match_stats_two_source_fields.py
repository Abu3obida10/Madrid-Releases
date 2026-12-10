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


# ==============================================================================================================
# folded in from test_stats_conflicts_withheld.py (2026-12-10): a field the two sources disagree on is withheld.
# A stat field the two sources disagree on is not served as a value, and both readings are kept.
#
# 2026-12-10 (owner): `conflict` is the one status that means the number is not established - two sources carried
# different numbers for the same field. The served file carried 60 of them with one source's number in `home`/`away`
# and `disagreement: true` beside it, and nothing downstream reads that flag, so the screen drew a number the file
# itself calls disputed. The field now leaves `stats`, and it leaves `stats_fields_present` too, because that list is
# what the screen opens - a key left in it is a field drawn empty. Both readings and the pages they came from move to
# `stats_conflicts`, which the app does not read.
#
# `single-source` is not a disagreement: one source stating a number is the normal state of most statistics, and a
# zero it states is a value rather than a hole. Those stay served, marked.
# ==============================================================================================================

CW_KEY = '2026-12-09|20:00|ys:9825|ys:8633'


def cw_field(key, status, home, away, sources=None, core=True):
    if sources is None:
        if status == 'verified':
            sources = [{'source': 'FotMob', 'url': 'https://www.fotmob.com/match/1', 'read_at_utc': 'R',
                        'home': home, 'away': away},
                       {'source': 'YSscores', 'url': 'https://www.ysscores.com/x', 'read_at_utc': 'R',
                        'home': home, 'away': away}]
        elif status == 'conflict':
            sources = [{'source': 'FotMob', 'url': 'https://www.fotmob.com/match/1', 'read_at_utc': 'R',
                        'home': home, 'away': away},
                       {'source': 'YSscores', 'url': 'https://www.ysscores.com/x', 'read_at_utc': 'R',
                        'home': away, 'away': home}]
        else:
            sources = [{'source': 'FotMob', 'url': 'https://www.fotmob.com/match/1', 'read_at_utc': 'R',
                        'home': home, 'away': away}]
    row = {'key': key, 'label_ar': key, 'core': core, 'status': status, 'home': home, 'away': away,
           'sources': sources}
    if status == 'conflict':
        row['disagreement'] = True
    return row


def cw_row(fields, **kw):
    row = {'match_key': CW_KEY, 'state': 'finished', 'stats': fields}
    row.update(kw)
    return row


class AFieldTheSourcesDisagreeOn(unittest.TestCase):
    def test_it_leaves_the_served_list_and_the_list_of_served_keys(self):
        row = cw_row([cw_field('possession', 'verified', 60, 40),
                    cw_field('shots', 'conflict', 26, 6)])
        bms.withhold_disagreements([row], quiet=True)
        self.assertEqual([f['key'] for f in row['stats']], ['possession'])
        self.assertEqual(row['stats_fields_present'], ['possession'])

    def test_both_readings_and_both_pages_are_kept_beside_it(self):
        row = cw_row([cw_field('shots', 'conflict', 26, 6)])
        bms.withhold_disagreements([row], quiet=True)
        held = row['stats_conflicts']
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0]['key'], 'shots')
        self.assertEqual([s['source'] for s in held[0]['sources']], ['FotMob', 'YSscores'])
        self.assertEqual([(s['home'], s['away']) for s in held[0]['sources']], [(26, 6), (6, 26)])
        self.assertTrue(held[0]['rule'])

    def test_a_row_whose_every_field_is_disputed_serves_no_stats_at_all(self):
        row = cw_row([cw_field('shots', 'conflict', 26, 6), cw_field('possession', 'conflict', 60, 40)])
        out = bms.withhold_disagreements([row], quiet=True)
        self.assertNotIn('stats', row)
        self.assertNotIn('stats_fields_present', row)
        self.assertEqual(len(row['stats_conflicts']), 2)
        self.assertEqual(out['rows_emptied'], 1)

    def test_a_row_with_nothing_disputed_is_not_touched(self):
        row = cw_row([cw_field('possession', 'verified', 60, 40)])
        out = bms.withhold_disagreements([row], quiet=True)
        self.assertNotIn('stats_conflicts', row)
        self.assertEqual(row['stats_fields_present'], ['possession'])
        self.assertEqual(out['fields'], 0)


class ASingleSourceField(unittest.TestCase):
    def test_it_stays_served_and_stays_marked(self):
        row = cw_row([cw_field('possession', 'verified', 60, 40),
                    cw_field('offsides', 'single-source', 3, 1)])
        bms.withhold_disagreements([row], quiet=True)
        served = {f['key']: f for f in row['stats']}
        self.assertIn('offsides', served)
        self.assertEqual(served['offsides']['status'], 'single-source')
        self.assertEqual(row['stats_fields_present'], ['possession', 'offsides'])
        self.assertNotIn('stats_conflicts', row)

    def test_a_zero_the_source_states_is_a_value_and_stays(self):
        row = cw_row([cw_field('red_cards', 'single-source', 0, 0)])
        bms.withhold_disagreements([row], quiet=True)
        self.assertEqual(row['stats_fields_present'], ['red_cards'])
        self.assertEqual((row['stats'][0]['home'], row['stats'][0]['away']), (0, 0))


class ThePublishedNote(unittest.TestCase):
    def test_the_clause_it_replaces_is_the_one_the_file_carries(self):
        # the correction in main() is a string replace, and a replace whose old text has drifted never fires and
        # says nothing - the file keeps claiming a rule it no longer keeps
        self.assertIn(bms.CONFLICT_NOTE_OLD, bms.TWO_SOURCE_SENTENCE)
        corrected = bms.TWO_SOURCE_SENTENCE.replace(bms.CONFLICT_NOTE_OLD, bms.CONFLICT_NOTE_NEW)
        self.assertIn('stats_conflicts', corrected)
        self.assertNotIn(bms.CONFLICT_NOTE_OLD, corrected)


if __name__ == '__main__':
    unittest.main()


# ==============================================================================================================
# folded in from test_stats_withheld_unproved_id.py (2026-12-10): a row holding numbers it cannot serve.
# A row that holds numbers it cannot serve is counted apart from a row that has nothing.
#
# 2026-12-10 (owner): 14 rows carried 112 fields under `stats_unverified`, served none of them, and the gate counted
# them inside `empty_stats_section` beside 54 rows nothing was ever read for - one number for two facts. Every one of
# those 112 fields is `single-source`, no field has a second source printing the same number, and the row's id is not
# proved by a page. The row now says so on itself, and the gate counts it under its own name.
#
# The rule the two states share, written down because it was working and nobody had written it: on a row whose id a
# page proved, a single-source field is served and marked; on a row whose id is not proved, only fields two independent
# sources agree on are served. The id decides whether a number belongs to this fixture.
#
# A block that is present and empty (`stats: []`) is the one case where the screen opens a card with nothing in it, so
# it is a defect of its own and not a state.
# ==============================================================================================================
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as g  # noqa: E402

def wu_field(key='possession', status='single-source', home=56, away=44):
    return {'key': key, 'label_ar': key, 'core': True, 'status': status, 'home': home, 'away': away,
            'sources': [{'source': 'YSscores', 'url': 'https://www.ysscores.com/x', 'read_at_utc': 'R',
                         'home': home, 'away': away}]}


def _withheld_row(key='2026-12-08|12:15|ys:150413|ys:1017726', n=6):
    return {'match_key': key, 'state': 'ys_only', 'stats': None,
            'stats_unverified': [wu_field('k%d' % i) for i in range(n)],
            'stats_state': 'unverified_id', 'stats_unverified_reason': 'the id is not proved'}


def _empty_row(key='2026-12-06|15:30|ys:1146|ys:1141'):
    return {'match_key': key, 'state': 'no_fotmob_id', 'stats': None}


def _blank_row(key='2026-12-04|15:00|ys:101599|ys:105952'):
    return {'match_key': key, 'state': 'no_fotmob_id', 'stats': []}


def wu_res():
    return {"errors": [], "warnings": [], "metrics": {}, "sets": {}}


class TheRowSaysItHoldsNumbers(unittest.TestCase):
    def test_it_carries_its_own_count_and_the_rule(self):
        row = _withheld_row(n=6)
        out = bms.mark_withheld_unproved_id([row], quiet=True)
        self.assertEqual(out, {'rows': 1, 'fields': 6})
        said = row['stats_withheld_unproved_id']
        self.assertEqual(said['fields'], 6)
        self.assertEqual(said['sources'], ['YSscores'])
        self.assertIn('not proved', said['rule'])

    def test_a_row_that_serves_stats_is_not_touched(self):
        row = {'match_key': 'k', 'state': 'finished', 'stats': [wu_field(status='verified')]}
        self.assertEqual(bms.mark_withheld_unproved_id([row], quiet=True), {'rows': 0, 'fields': 0})
        self.assertNotIn('stats_withheld_unproved_id', row)

    def test_a_row_with_nothing_at_all_is_not_touched(self):
        row = _empty_row()
        bms.mark_withheld_unproved_id([row], quiet=True)
        self.assertNotIn('stats_withheld_unproved_id', row)


class TheGateCountsThemApart(unittest.TestCase):
    def _run(self, rows):
        r = wu_res()
        g.check_match_stats(r, [(x['match_key'], x) for x in rows], {})
        return r

    def test_a_withheld_row_leaves_the_empty_count_and_gets_its_own(self):
        r = self._run([_withheld_row(), _empty_row()])
        self.assertEqual(r['metrics']['empty_stats_section']['count'], 1)
        self.assertEqual(r['metrics']['stats_withheld_unproved_id']['count'], 1)
        self.assertEqual(r['metrics']['stats_withheld_unproved_id']['rows'], [_withheld_row()['match_key']])

    def test_the_withheld_row_keeps_its_field_count_in_the_metric(self):
        r = self._run([_withheld_row(n=9)])
        self.assertEqual(r['metrics']['stats_withheld_unproved_id']['count'], 1)
        self.assertEqual(r['sets']['metric:stats_withheld_unproved_id'], [_withheld_row()['match_key']])

    def test_a_present_and_empty_block_is_its_own_error(self):
        r = self._run([_blank_row(), _empty_row()])
        # the conflict ceiling reports on any small population, so the assertion names the check it is about
        checks = {e['check']: e['count'] for e in r['errors']}
        self.assertEqual(checks.get('empty_stats_block_present'), 1)
        # an absent block is not that defect
        self.assertEqual(r['metrics']['empty_stats_section']['count'], 1)


if __name__ == '__main__':
    unittest.main()
