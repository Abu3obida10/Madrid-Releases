"""A row that carries eleven starters must not say there is no sheet, and its state must match what it carries.

Owner 2026-12-16 (parent 18:49 Cairo): "state وreason_ar يتولّدوا من محتوى الصف، مش يتكتبوا جنبه... أي صف فيه جانب
بـ١١ لاعب وجملته بتقول مفيش تشكيلة، وأي صف state بيخالف محتواه. من غير الحارس ده أنا بصلّح ٦ صفوف النهاردة و٦ تانيين
بكرة."

Measured on the published file of 2026-12-16T16:44:45Z: five rows from 2026-12-15 said `state: none` with
«التشكيلة لسه ما نزلتش» and carried eleven starters on one side, one `not_mapped` row borrowed that sentence although
its fixture simply never matched a page, and `counts.both_sides` read 98 for 99 fixtures carrying both sides because
one of them said `confirmed`.

Two things are pinned here: the guard names those rows, and the counters both writers publish are counted from the
sides the row carries - `confirmed` is a row with both sides at eleven, whatever word it uses.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_expected_lineups as B  # noqa: E402
import guard_a_row_says_what_it_carries as G  # noqa: E402
import build_predicted_lineups_history as H  # noqa: E402
import merge_lineups_export as M  # noqa: E402

NO_XI = B.NO_XI_AR


def side(n, status='predicted'):
    # no coordinates, and the flag says so: the helper is honest about what it builds, so a test that cares about the
    # positions flag sets it itself instead of tripping over the restatement
    return {'status': status, 'has_field_positions': False, 'field_positions_n': 0,
            'starters': [{'name_ar': 'لاعب %d' % i} for i in range(n)]} if n else None


def row(key, state, home=0, away=0, reason=NO_XI, status='predicted'):
    return {'match_key': key, 'state': state, 'reason_ar': reason,
            'home': side(home, status), 'away': side(away, status)}


class TheGuardNamesTheRow(unittest.TestCase):

    def test_a_row_that_carries_one_side_and_says_none_is_named(self):
        doc = {'fixtures': [row('2026-12-15|18:00|ys:189639|ys:9864', 'none', home=0, away=11)]}
        bad = G.check(doc)
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0][0], '2026-12-15|18:00|ys:189639|ys:9864')
        self.assertTrue(any('one_side' in w for w in bad[0][1]))

    def test_a_not_mapped_row_may_not_borrow_the_wait_sentence(self):
        # owner 18:55 Cairo: "not_mapped مش صف غياب - ده صف مطابقة فاشلة"
        doc = {'fixtures': [row('2026-12-17|20:00|ys:10264|ys:10039', 'not_mapped', reason=NO_XI)]}
        self.assertEqual(len(G.check(doc)), 1)

    def test_an_unmatched_row_says_it_is_unmatched(self):
        doc = {'fixtures': [row('k', 'not_mapped', 0, 0, reason=B.NOT_MAPPED_AR)]}
        self.assertEqual(G.check(doc), [])

    def test_a_confirmed_row_with_both_sides_agrees_with_itself(self):
        doc = {'fixtures': [row('2026-12-09|19:00|ys:8370|ys:8315', 'confirmed', 11, 11, reason='')]}
        self.assertEqual(G.check(doc), [])

    def test_a_row_with_no_sides_and_the_late_sentence_is_fine(self):
        doc = {'fixtures': [row('k', 'none', 0, 0)]}
        self.assertEqual(G.check(doc), [])

    def test_the_six_rows_of_the_published_file_are_all_found(self):
        # the published file of 16:44:45Z: five rows saying `none` while carrying eleven on one side, and one
        # `not_mapped` row carrying the wait sentence (owner 18:55: that row says it is unmatched).
        doc = {'fixtures': [row('a', 'none', 0, 11), row('b', 'none', 0, 11), row('c', 'none', 11, 0),
                            row('d', 'none', 0, 11), row('e', 'none', 0, 11),
                            row('f', 'not_mapped', 0, 0, reason=NO_XI),
                            row('g', 'none', 0, 0), row('h', 'confirmed', 11, 11, reason='')]}
        self.assertEqual(len(G.check(doc)), 6)


class TheBuilderRestatesTheRow(unittest.TestCase):

    def test_a_row_that_carries_eleven_on_one_side_is_restated_to_one_side(self):
        f = row('k', 'none', 0, 11)
        fixed = B.restate_states([f])
        self.assertEqual(f['state'], 'one_side')
        self.assertEqual(f['reason_ar'], B.ONE_SIDE_AR)
        self.assertEqual(len(fixed), 1)

    def test_a_row_with_no_sides_is_left_as_a_wait(self):
        f = row('k', 'none', 0, 0)
        B.restate_states([f])
        self.assertEqual(f['state'], 'none')
        self.assertEqual(f['reason_ar'], B.NO_XI_AR)

    def test_a_row_the_source_announced_keeps_its_word_when_it_agrees(self):
        f = row('k', 'confirmed', 11, 11, reason='')
        self.assertEqual(B.restate_states([f]), [])
        self.assertEqual(f['state'], 'confirmed')

    def test_an_unmatched_row_is_restated_to_its_own_sentence(self):
        f = row('k', 'not_mapped', 0, 0, reason=NO_XI)
        B.restate_states([f])
        self.assertEqual(f['reason_ar'], B.NOT_MAPPED_AR)

    def test_a_read_error_row_is_not_turned_into_none(self):
        f = row('k', 'read_error', 0, 0, reason='تعذر قراءة صفحة المصدر')
        B.restate_states([f])
        self.assertEqual(f['state'], 'read_error')


class TheCountersCountTheSides(unittest.TestCase):

    def test_a_confirmed_row_counts_as_both_sides_in_both_writers(self):
        doc = {'fixtures': [row('k1', 'confirmed', 11, 11, reason=''), row('k2', 'both', 11, 11, reason=None),
                            row('k3', 'one_side', 0, 11), row('k4', 'none', 0, 0)]}
        self.assertEqual(B.sides_shape(doc['fixtures'][0]), 'both')
        self.assertEqual(M.shape_of(doc['fixtures'][0]), 'both')
        counted = M.recount_predicted(dict(doc))['counts']
        self.assertEqual(counted['both_sides'], 2)
        self.assertEqual(counted['one_side'], 1)
        self.assertEqual(counted['none'], 1)

    def test_the_two_writers_agree_on_every_shape(self):
        for f in (row('a', 'both', 11, 11, reason=None), row('b', 'one_side', 11, 0),
                  row('c', 'none', 0, 0), row('d', 'confirmed', 11, 11, reason=''), row('e', 'none', 3, 0)):
            self.assertEqual(B.sides_shape(f), M.shape_of(f), f['match_key'])


class TheFieldPositionsFlagIsCounted(unittest.TestCase):
    """Owner 2026-12-16 (parent 19:04 Cairo): "ده مش صف ناقص، ده حقل بيعلن إن فيه إحداثيات ومفيش."

    Measured on the published file of 16:44:45Z: 25 sides said `has_field_positions: true` with x/y null on every
    starter - 22 of them with no coordinate at all, and five fixtures with both sides that way, which the match screen
    draws as an empty pitch. The flag is now the count of players that carry x and y.
    """

    def test_a_side_from_the_history_has_no_field_positions(self):
        xi = [{'name_ar': 'لاعب %d' % i, 'x': None, 'y': None} for i in range(11)]
        self.assertEqual(H.field_positions(xi), (0, False))

    def test_a_side_with_every_coordinate_says_so(self):
        xi = [{'name_ar': 'لاعب %d' % i, 'x': 50, 'y': i} for i in range(11)]
        self.assertEqual(H.field_positions(xi), (11, True))

    def test_a_side_missing_one_coordinate_does_not_claim_positions(self):
        xi = [{'x': 50, 'y': i} for i in range(10)] + [{'x': None, 'y': None}]
        self.assertEqual(H.field_positions(xi), (10, False))

    def test_a_boolean_is_not_a_coordinate(self):
        xi = [{'x': True, 'y': True} for _ in range(11)]
        self.assertEqual(H.field_positions(xi), (0, False))

    def test_a_carried_row_keeps_no_false_flag(self):
        # owner 19:45 Cairo: a carried side is copied out of the published file whole, so a flag written by the old
        # code travels with it. The 17:24 run refused on 17 such rows and the published file stood still.
        f = row('k', 'both', 11, 11, reason=None)
        for sd in ('home', 'away'):
            f[sd]['has_field_positions'] = True
            for p in f[sd]['starters']:
                p['x'] = None
                p['y'] = None
        fixed = B.restate_states([f])
        self.assertEqual(f['home']['has_field_positions'], False)
        self.assertEqual(f['home']['field_positions_n'], 0)
        self.assertEqual(len([x for x in fixed if 'field positions' in x[1]]), 2)
        self.assertEqual(G.check({'fixtures': [f]}), [])

    def test_a_side_that_really_carries_positions_keeps_its_flag_and_is_not_named(self):
        f = row('k', 'both', 11, 11, reason=None)
        for sd in ('home', 'away'):
            f[sd]['has_field_positions'] = True
            for i, p in enumerate(f[sd]['starters']):
                p['x'] = 50
                p['y'] = i
        fixed = B.restate_states([f])
        self.assertEqual(f['home']['has_field_positions'], True)
        self.assertEqual(f['home']['field_positions_n'], 11)
        self.assertEqual([x for x in fixed if 'field positions' in x[1]], [])

    def test_nine_of_eleven_is_not_field_positions(self):
        # owner 20:52 Cairo: 9 of 11 is a side a screen cannot draw as a pitch, and `true` told it to try.
        f = row('2026-12-23|18:00|ys:205189|ys:517894', 'both', 11, 11, reason=None)
        f['away']['has_field_positions'] = True
        for i, p in enumerate(f['away']['starters']):
            p['x'] = 50 if i < 9 else None
            p['y'] = i if i < 9 else None
        M.restate_positions({'fixtures': [f]})
        self.assertFalse(f['away']['has_field_positions'])
        self.assertEqual(f['away']['field_positions_n'], 9)

    def test_eleven_of_eleven_keeps_the_flag(self):
        f = row('k', 'both', 11, 11, reason=None)
        for i, p in enumerate(f['home']['starters']):
            p['x'], p['y'] = 50, i
        M.restate_positions({'fixtures': [f]})
        self.assertTrue(f['home']['has_field_positions'])
        self.assertEqual(f['home']['field_positions_n'], 11)

    def test_none_of_eleven_is_false_with_zero(self):
        f = row('k', 'both', 11, 11, reason=None)
        f['home']['has_field_positions'] = True
        M.restate_positions({'fixtures': [f]})
        self.assertFalse(f['home']['has_field_positions'])
        self.assertEqual(f['home']['field_positions_n'], 0)

    def test_a_side_the_merge_copies_carries_its_own_count(self):
        # the merge_predicted path: the flag comes from the players it just built, not from the row it came from
        import merge_predicted_lineups as P
        src = {'predicted_from_history': True, 'formation': '4-4-2', 'team_name_ar': 'فريق', 'team_id': 1,
               'has_field_positions': True,
               'starters': [{'name_ar': 'لاعب %d' % i, 'x': (50 if i < 9 else None), 'y': (i if i < 9 else None)}
                            for i in range(11)]}
        block = P.predicted_side(src, 'home')
        self.assertFalse(block['has_field_positions'])
        self.assertEqual(block['field_positions_n'], 9)

    def test_the_guard_refuses_a_side_that_claims_positions_it_does_not_carry(self):
        f = row('2026-12-20|19:00|ys:101628|ys:102106', 'both', 11, 11, reason=None)
        for sd in ('home', 'away'):
            f[sd]['has_field_positions'] = True
            for p in f[sd]['starters']:
                p['x'] = None
                p['y'] = None
        bad = G.check({'fixtures': [f]})
        self.assertEqual(len(bad), 1)
        self.assertEqual(len(bad[0][1]), 2)          # both sides named, one line each

    def test_a_side_that_really_carries_positions_passes(self):
        f = row('k', 'both', 11, 11, reason=None)
        for sd in ('home', 'away'):
            f[sd]['has_field_positions'] = True
            for i, p in enumerate(f[sd]['starters']):
                p['x'] = 50
                p['y'] = i
        self.assertEqual(G.check({'fixtures': [f]}), [])


if __name__ == '__main__':
    unittest.main()
