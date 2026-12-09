"""The export says which fixtures changed since the last one - and says "unknown" when it cannot know.

Owner 2026-12-09 05:53 Cairo (parent): on the 05:52 cycle eight fixtures came back into the export under their
restored keys, their sheets unchanged since the day before, and the line printed `changed since previous export: 0`.
The count compared only a sheet timestamp against the previous run's clock, so a fixture that ENTERED the file was
invisible, and a missing state file printed a confident zero. A counter must tell zero from not measured: `unread`
against `refused`, "failed" against "nothing new" in the centre runs, and this.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import export_lineups as E  # noqa: E402

KEY = '2026-12-10|17:45|ys:4622|ys:8638'
OTHER = '2026-12-10|20:00|ys:1|ys:2'


def doc(keys=None, sheet='2026-12-08T13:03:23Z', name='سيليي', generated='2026-12-09T06:00:00Z'):
    keys = keys or [KEY]
    return {'generated_at_utc': generated,
            'matches': {k: {'sides': {'home': {'sheet_changed_at': sheet, 'team_name_ar': name},
                                      'away': {'sheet_changed_at': sheet, 'team_name_ar': 'أولمبياكوس'}}}
                        for k in keys}}


class AKeyThatEntersIsAChange(unittest.TestCase):
    def test_a_fixture_the_previous_export_never_had_counts_even_with_an_old_sheet(self):
        prev = {'generated_at_utc': '2026-12-09T03:22:00Z', 'names': {}, 'keys': []}
        changed, unknown = E.changed_since_previous(doc(), prev)
        self.assertEqual(changed, [KEY])
        self.assertFalse(unknown)

    def test_the_other_way_round_a_clean_run_is_zero_with_no_false_positives(self):
        d = doc()
        changed, unknown = E.changed_since_previous(d, E.state_of(d))
        self.assertEqual(changed, [])
        self.assertFalse(unknown)

    def test_a_new_key_beside_a_known_one_is_the_only_change(self):
        d = doc(keys=[KEY, OTHER])
        prev = E.state_of(doc(keys=[KEY]))
        changed, _ = E.changed_since_previous(d, prev)
        self.assertEqual(changed, [OTHER])


class AMissingStateIsUnknown(unittest.TestCase):
    def test_no_state_file_is_unknown_and_never_zero(self):
        for prev in ({}, None):
            changed, unknown = E.changed_since_previous(doc(), prev)
            self.assertEqual(changed, [])
            self.assertTrue(unknown)

    def test_a_state_without_a_time_is_unknown_too(self):
        changed, unknown = E.changed_since_previous(doc(), {'names': {}, 'keys': [KEY]})
        self.assertEqual(changed, [])
        self.assertTrue(unknown)


class WhatStillCountsAsAChange(unittest.TestCase):
    def test_a_sheet_read_after_the_previous_export(self):
        prev = {'generated_at_utc': '2026-12-09T03:22:00Z', 'names': {}, 'keys': [KEY]}
        changed, _ = E.changed_since_previous(doc(sheet='2026-12-09T05:00:00Z'), prev)
        self.assertEqual(changed, [KEY])

    def test_a_renamed_club(self):
        prev = E.state_of(doc(name='سيليي'))
        changed, _ = E.changed_since_previous(doc(name='نادي سيليي'), prev)
        self.assertEqual(changed, [KEY])


class TheStateItLeaves(unittest.TestCase):
    def test_the_state_carries_the_time_the_names_and_the_keys(self):
        s = E.state_of(doc(keys=[KEY, OTHER]))
        self.assertEqual(s['generated_at_utc'], '2026-12-09T06:00:00Z')
        self.assertEqual(s['keys'], sorted([KEY, OTHER]))
        self.assertEqual(s['names']['%s|home' % KEY], 'سيليي')




class ARowIsTheRowHeStandsIn(unittest.TestCase):
    """Owner 2026-12-09 06:59 Cairo (parent): 116 of 792 players in 54 of 72 sides carried a band the source never
    gave them, because the rows were cut from the formation's counts out of players grouped GK/DF/MF/FW and the
    next group's first man was pulled in to fill the shape. A row is geometry: it comes from the source's own y,
    it is named a row, and a player with no coordinate gets no row at all.

    Rewritten 2026-12-09 14:35 Cairo (parent), owner decision: the row is no longer derived here from `y`. It comes
    from `line`, which the dataset writes and guards, and `row_index` is `line + 1`. These tests used to pin the old
    derivation - they fed a `y` and expected a computed row - so they now feed the line they expect and assert that
    the export follows it. The rule they were written to protect has not changed: a row is still geometry, it is
    still named a row, and a player with no row still gets none. What changed is who decides.
    """

    def side(self, rows):
        return {'starters': [{'player_id': i, 'position': pos, 'y': y, 'line': line}
                             for i, (pos, y, line) in enumerate(rows)]}

    def test_a_midfielder_standing_in_the_back_row_is_not_labelled_a_defender(self):
        # Real Madrid's published sheet: 3 DF, 5 MF, 2 FW in a 4-2-3-1. The old rule cut 4 for the back row and
        # took the first midfielder with it.
        s = E.side_block(self.side([('GK', 0, 0), ('DF', 25, 1), ('DF', 25, 1), ('DF', 25, 1), ('MF', 25, 1),
                                    ('MF', 50, 2), ('MF', 50, 2), ('MF', 75, 3), ('MF', 75, 3), ('FW', 75, 3),
                                    ('FW', 100, 4)]))
        for p in s['starters']:
            self.assertNotIn('row_position', p)
            self.assertNotIn('band_label_ar', p)
        back_row_mid = [p for p in s['starters'] if p['position'] == 'MF' and p['y'] == 25][0]
        self.assertEqual(back_row_mid['row_index'], 2)
        self.assertEqual(back_row_mid['row_label_ar'], 'الصف الثاني')
        self.assertEqual(back_row_mid['position'], 'MF')  # the source's own classification is still there

    def test_two_players_on_the_same_line_share_one_row(self):
        s = E.side_block(self.side([('GK', 0, 0), ('DF', 25, 1), ('DF', 25, 1), ('MF', 50, 2), ('MF', 50, 2),
                                    ('MF', 50, 2), ('MF', 50, 2), ('FW', 75, 3), ('FW', 75, 3), ('FW', 75, 3),
                                    ('FW', 75, 3)]))
        by_y = {}
        for p in s['starters']:
            by_y.setdefault(p['y'], set()).add(p['row_index'])
        for y, idxs in by_y.items():
            self.assertEqual(len(idxs), 1, y)
        self.assertEqual([p['row_index'] for p in s['starters'] if p['y'] == 50], [3, 3, 3, 3])

    def test_a_player_with_no_line_gets_no_row_at_all(self):
        # the coordinate is still there and still unused: y alone no longer produces a row, which is the point
        s = E.side_block(self.side([('GK', 0, 0), ('DF', 25, 1), ('DF', 25, 1), ('MF', 50, None), ('MF', 50, 2),
                                    ('MF', 50, 2), ('MF', 50, 2), ('FW', 75, 3), ('FW', 75, 3), ('FW', 75, 3),
                                    ('FW', 75, 3)]))
        blind = [p for p in s['starters'] if p['line'] is None][0]
        self.assertEqual(blind['y'], 50)
        self.assertIsNone(blind['row_index'])
        self.assertIsNone(blind['row_label_ar'])
        self.assertEqual([p['row_index'] for p in s['starters'] if p['line'] == 1], [2, 2])

    def test_the_whole_eleven_never_claims_a_band(self):
        # 4 DF, 4 MF, 2 FW against a 4-2-3-1: the old rule pulled the first forward into midfield.
        s = E.side_block(self.side([('GK', 0, 0)] + [('DF', 25, 1)] * 4 + [('MF', 50, 2)] * 2
                                   + [('MF', 75, 3)] * 2 + [('FW', 75, 3), ('FW', 100, 4)]))
        self.assertTrue(all('row_position' not in p and 'band_label_ar' not in p for p in s['starters']))
        self.assertEqual(sorted({p['row_index'] for p in s['starters']}), [1, 2, 3, 4, 5])
        self.assertEqual({p['row_label_ar'] for p in s['starters']},
                         {'الصف الأول', 'الصف الثاني', 'الصف الثالث', 'الصف الرابع', 'الصف الخامس'})


class ARowSaysWhichSourcesItRead(unittest.TestCase):
    """Owner 2026-12-09 (parent): `sources_read` on every row, because "the source has no sheet" and "nobody looked"
    used to be the same absent row, and a rule written to protect a sheet from a source nobody read also protected a
    sheet the source had stopped carrying."""

    def fixture(self, state='none', ss=None, checked='2026-12-09T04:05:09+00:00'):
        f = {'match_key': KEY, 'state': state, 'checked_at': checked,
             'home': {'starters': [], 'source': None}, 'away': {'starters': [], 'source': None}}
        if ss is not None:
            f['ss_state'] = ss
        return f

    def sides(self, f):
        return {s: (f.get(s) or {}) for s in ('home', 'away')}

    def test_a_365_only_cycle_names_365_and_never_a_sofascore_verdict(self):
        f = self.fixture()
        read = E.sources_read(f, self.sides(f))
        self.assertEqual(read, ['365scores'])
        self.assertEqual(E.sources_no_sheet(f, self.sides(f), read), ['365scores'])

    def test_a_cycle_that_read_sofascore_and_found_nothing_says_so(self):
        f = self.fixture(ss='none')
        read = E.sources_read(f, self.sides(f))
        self.assertIn('sofascore', read)
        self.assertIn('sofascore', E.sources_no_sheet(f, self.sides(f), read))

    def test_a_carried_sheet_is_not_a_read_of_this_cycle(self):
        f = self.fixture(state='both', ss=E.SS_CARRIED)
        f['home'] = {'starters': [{'player_id': 1}], 'source': 'sofascore'}
        read = E.sources_read(f, self.sides(f))
        self.assertNotIn('sofascore', read)
        self.assertNotIn('sofascore', E.sources_no_sheet(f, self.sides(f), read))

    def test_a_retired_sheet_travels_as_a_retirement_and_not_as_a_read(self):
        f = self.fixture(ss=E.SS_RETIRED)
        f['ss_retired'] = {'sofascore': {'why': 'carried_expired', 'age_s': 19620}}
        read = E.sources_read(f, self.sides(f))
        self.assertNotIn('sofascore', read)
        self.assertEqual(E.sheets_retired(f),
                         [{'why': 'carried_expired', 'age_s': 19620, 'source': 'sofascore'}])


if __name__ == '__main__':
    # 2026-12-09 14:35 Cairo: this guard used to sit above ARowIsTheRowHeStandsIn and
    # ARowSaysWhichSourcesItRead, so every test below it was dead - eight of this file's sixteen never ran, and
    # the four row tests could not see the change that moved the row onto `line`. It belongs at the end.
    unittest.main()
