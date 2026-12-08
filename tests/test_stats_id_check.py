"""A numeric id can belong to another provider's id space, so the page decides who a row belongs to.

Four fixtures on 2026-12-07 carried a 365scores gameId in fotmob_match_id and each served another match's
numbers: 4818346 (page St.Truiden v RAAL La Louviere), 4818347 (Sporting Charleroi v Royal Antwerp),
4818353 (Royal Antwerp v KV Mechelen), 4906201 (Pescara v Mantova). The shape check cannot catch them -
both id spaces print seven digits - so it is a filter only, and the gate that decides is the page's own
team ids against the ids the fixture is keyed by. Seven other rows share exactly one team id with their
page: those pages are the right fixture, the key carries an older id for one team, and they keep shipping.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_stats as b  # noqa: E402

PAGE = ('<meta property="og:title" content="Al-Sadd vs Al Quwa Al Jawiya">'
        '<script type="application/ld+json" data-next-head="">{"@context":"https://schema.org",'
        '"@type":"SportsEvent","@id":"https://www.fotmob.com/match/6050109","sport":"Football/Soccer",'
        '"homeTeam":{"@context":"https://schema.org","@type":"SportsTeam","name":"Al-Sadd",'
        '"sport":"Football/Soccer","logo":"https://images.fotmob.com/image_resources/logo/teamlogo/101895.png"},'
        '"awayTeam":{"@context":"https://schema.org","@type":"SportsTeam","name":"Al Quwa Al Jawiya",'
        '"sport":"Football/Soccer","logo":"https://images.fotmob.com/image_resources/logo/teamlogo/101656.png"},'
        '"name":"Al-Sadd vs Al Quwa Al Jawiya","startDate":"2026-12-07T18:15:00.000Z"}</script>'
        # a page carries other teams' logos elsewhere: ten of them on 4881765. They must not reach the comparison.
        + ''.join('<img src="https://images.fotmob.com/image_resources/logo/teamlogo/%s.png">' % i
                  for i in ('158317', '158318', '161839', '238635', '282356', '282358', '282502', '582838',
                            '6093', '674304')))


class ShapeTest(unittest.TestCase):
    def test_a_seven_digit_id_passes_the_shape_filter(self):
        self.assertTrue(b.id_shape_ok('4818353'),
                        'the 365scores ids are seven digits: narrowing the range would reject real FotMob ids too')

    def test_garbage_fails_it(self):
        for bad in ('', None, 'abc', '12', '4818353a', '-4818353', '1234567890123'):
            self.assertFalse(b.id_shape_ok(bad), bad)

    def test_a_ten_digit_id_is_a_real_fotmob_id(self):
        # 1000022888 is Maniema Union v Singida Black Stars, 1000024121 is Al-Shahaniya v Al-Gharafa: an 8-digit
        # ceiling would have withdrawn both, and four more like them, on the first build.
        self.assertTrue(b.id_shape_ok('1000022888'))
        self.assertTrue(b.id_shape_ok('1000024121'))


class PageIdsTest(unittest.TestCase):
    def test_the_two_team_ids_come_from_the_pages_own_match_block(self):
        self.assertEqual(b.page_team_ids(PAGE), {'101895', '101656'})
        pi = b.page_identity(PAGE)
        self.assertEqual((pi['home_name'], pi['away_name'], pi['date']),
                         ('Al-Sadd', 'Al Quwa Al Jawiya', '2026-12-07'))

    def test_ten_other_team_logos_on_the_page_change_nothing(self):
        # 4881765 carried ten team logos; a set built from them could never equal a fixture's two ids, and it
        # withdrew a row that was fine. Only the SportsEvent block decides.
        self.assertEqual(b.page_team_ids(PAGE), {'101895', '101656'})
        self.assertIn('teamlogo/158318.png', PAGE)

    def test_a_page_without_the_block_says_nothing_and_withdraws_nothing(self):
        self.assertEqual(b.page_team_ids(''), set())
        self.assertEqual(b.page_team_ids(None), set())
        self.assertEqual(b.page_team_ids('<html><img src=".../teamlogo/1.png"></html>'), set())
        self.assertEqual(b.page_identity(''), {})

    def test_the_reason_names_both_fixtures_and_both_dates(self):
        pi = b.page_identity(PAGE)
        why = b.page_vs_fixture_reason('6050109', pi, {'match_key': '2026-12-07|18:15|ys:101895|ys:101656',
                                                       'home_name_ar': 'السد', 'away_name_ar': 'القوة الجوية'})
        self.assertIn('Al-Sadd v Al Quwa Al Jawiya on 2026-12-07', why)
        self.assertIn('السد v القوة الجوية', why)
        self.assertIn('6050109', why)


class FixtureIdsTest(unittest.TestCase):
    def test_the_key_carries_both_team_ids(self):
        self.assertEqual(b.fixture_team_ids({'match_key': '2026-12-07|18:15|ys:101895|ys:101656'}),
                         {'101895', '101656'})

    def test_a_key_without_ids_carries_none(self):
        self.assertEqual(b.fixture_team_ids({'match_key': '2026-11-30|15:30|h3aa82c0e|h94b11d17'}), set())


class VerdictTest(unittest.TestCase):
    def test_same_pair_is_verified(self):
        self.assertEqual(b.id_verdict({'1', '2'}, {'2', '1'}), 'verified')

    def test_one_side_is_partial_not_wrong(self):
        self.assertEqual(b.id_verdict({'1', '3'}, {'1', '2'}), 'partial',
                         'the U17 rows: the page is the right fixture, one team id disagrees upstream')

    def test_no_side_is_another_match(self):
        self.assertEqual(b.id_verdict({'8', '9'}, {'1', '2'}), 'unverified')

    def test_nothing_to_compare_is_unknown(self):
        self.assertEqual(b.id_verdict(set(), {'1', '2'}), 'unknown')
        self.assertEqual(b.id_verdict({'1', '2'}, set()), 'unknown')


class ApplyIdentityTest(unittest.TestCase):
    IDENT = {
        'unverified': {'k1': {'reason': 'the page is another match'}},
        'stale_team_id': {'k2': {'reason': 'one side is a stale id'}},
        'unchecked': {'k3': 'http 404'},
        'no_fixture_ids': {'k4': {'reason': 'the key carries no team ids'}},
        'verified': ['k5'],
    }

    def rows(self):
        return {
            'k1': {'match_key': 'k1', 'fotmob_match_id': '4906201', 'state': 'finished',
                   'stats': [{'key': 'possession', 'status': 'verified'}]},
            'k2': {'match_key': 'k2', 'fotmob_match_id': '6831634', 'state': 'finished', 'stats': [{'key': 'possession'}]},
            'k3': {'match_key': 'k3', 'fotmob_match_id': '6050109', 'state': 'finished', 'stats': [{'key': 'possession'}]},
            'k4': {'match_key': 'k4', 'fotmob_match_id': '6831641', 'state': 'finished', 'stats': [{'key': 'possession'}]},
            'k5': {'match_key': 'k5', 'fotmob_match_id': '6050109', 'state': 'finished', 'stats': [{'key': 'possession'}]},
            'k6': {'match_key': 'k6', 'state': 'no_fotmob_id'},
        }

    def test_a_row_whose_page_is_another_match_loses_its_numbers(self):
        kept = self.rows()
        n = b.apply_identity(kept, self.IDENT)
        self.assertEqual(kept['k1']['state'], 'id_unverified')
        self.assertEqual(kept['k1']['id_check'], 'unverified')
        self.assertNotIn('stats', kept['k1'], 'another match\'s numbers must not stay on the row')
        self.assertTrue(kept['k1']['id_unverified_reason'])
        self.assertEqual(n['unverified'], 1)

    def test_a_partial_row_keeps_shipping_flagged(self):
        kept = self.rows()
        b.apply_identity(kept, self.IDENT)
        self.assertIn('stats', kept['k2'])
        self.assertEqual(kept['k2']['id_check'], 'stale_team_id',
                         'this state must never read as a doubt about the numbers')

    def test_unchecked_and_idless_rows_are_counted_not_dropped(self):
        kept = self.rows()
        n = b.apply_identity(kept, self.IDENT)
        self.assertEqual(kept['k3']['id_check'], 'unchecked')
        self.assertEqual(kept['k4']['id_check'], 'no_fixture_ids')
        self.assertIn('stats', kept['k3'])
        self.assertEqual((n['unchecked'], n['no_fixture_ids'], n['stale_team_id']), (1, 1, 1))

    def test_only_a_compared_row_is_called_verified(self):
        kept = self.rows()
        n = b.apply_identity(kept, self.IDENT)
        self.assertEqual(kept['k5']['id_check'], 'verified')
        self.assertNotIn('id_check', kept['k6'])
        self.assertEqual(n['verified'], 1)

    def test_a_row_with_an_id_but_no_check_is_not_called_verified(self):
        kept = {'kx': {'match_key': 'kx', 'fotmob_match_id': '6050109', 'state': 'ys_only'}}
        n = b.apply_identity(kept, self.IDENT)
        self.assertNotIn('id_check', kept['kx'], 'no mark and checked-and-fine are different claims')
        self.assertEqual(n['not_checked'], 1)

    def test_a_row_already_marked_unverified_stays_counted(self):
        kept = {'k9': {'match_key': 'k9', 'state': 'id_unverified'}}
        self.assertEqual(b.apply_identity(kept, {})['unverified'], 1)

    def test_no_identity_file_only_the_live_marks_apply(self):
        kept = self.rows()
        b.apply_identity(kept, {})
        self.assertIn('stats', kept['k1'])
        self.assertEqual(kept['k1']['state'], 'finished')


class WithdrawCeilingTest(unittest.TestCase):
    def test_a_handful_is_allowed(self):
        for n in (0, 1, 4, 10):
            self.assertTrue(b.withdraw_ceiling_ok(n), n)

    def test_past_the_ceiling_the_build_refuses(self):
        self.assertFalse(b.withdraw_ceiling_ok(11))
        self.assertFalse(b.withdraw_ceiling_ok(200))

    def test_an_unusable_shape_is_never_a_withdrawal(self):
        # the shape filter can only say "nothing to compare": the page decides, and only the page withdraws.
        self.assertTrue(b.id_unusable_shape('abc'))
        self.assertTrue(b.id_unusable_shape('1234567890123'))
        self.assertFalse(b.id_unusable_shape('1000022888'))
        self.assertFalse(b.id_unusable_shape('4818353'))
        self.assertFalse(b.id_unusable_shape(''))

    def test_the_shape_ceiling_covers_ten_digit_ids(self):
        self.assertEqual((b.ID_MIN_DIGITS, b.ID_MAX_DIGITS), (4, 12))

    def test_the_ceiling_is_ten_and_the_file_it_guards_is_small(self):
        self.assertEqual(b.WITHDRAW_CEILING, 10)
        self.assertLessEqual(len(self.doc_unverified()), b.WITHDRAW_CEILING)

    def doc_unverified(self):
        import json as _j
        return _j.load(open(os.path.join(ROOT, 'data', 'fotmob_identity.json'), encoding='utf-8'))['unverified']


class GuardTest(unittest.TestCase):
    def test_withdrawing_a_row_with_numbers_is_accounted_not_lost(self):
        self.assertTrue(b.guard_allows(314, 314, 314, 310, 4, 385, 385, 0))

    def test_losing_numbers_with_no_withdrawal_still_refuses(self):
        self.assertFalse(b.guard_allows(314, 314, 314, 310, 0, 385, 385, 0))

    def test_losing_rows_with_no_withdrawal_still_refuses(self):
        self.assertFalse(b.guard_allows(314, 314, 314, 314, 0, 385, 381, 0))


class IdentityFileTest(unittest.TestCase):
    def setUp(self):
        self.doc = json.load(open(os.path.join(ROOT, 'data', 'fotmob_identity.json'), encoding='utf-8'))

    def test_the_buckets_add_up_to_what_was_checked(self):
        c = self.doc['counts']
        self.assertEqual(c['verified'] + c['stale_team_id'] + c['unverified'] + c['unchecked'] + c['no_fixture_ids'],
                         c['checked'])

    def test_every_unverified_entry_says_which_page_it_landed_on(self):
        for k, v in self.doc['unverified'].items():
            self.assertTrue(v.get('reason'), k)
            self.assertTrue(v.get('fotmob_match_id'), k)
            self.assertTrue(v.get('page_team_ids'), k)
            self.assertTrue(v.get('fixture_team_ids'), k)
            self.assertEqual(set(v['page_team_ids']) & set(v['fixture_team_ids']), set(),
                             '%s: a shared team id would make this partial, not another match' % k)

    def test_the_five_known_bad_ids_are_all_unverified(self):
        # four were measured by the scan; 4881765 was found by the live check on its first build (the page is
        # Dorchester Town v Wimborne Town on 2025-10-18) and is recorded here so the list is one list.
        got = {v['fotmob_match_id'] for v in self.doc['unverified'].values()}
        self.assertEqual(got, {'4818346', '4818347', '4818353', '4906201', '4881765'})

    def test_a_stale_entry_shares_exactly_one_team_id(self):
        for k, v in self.doc['stale_team_id'].items():
            self.assertEqual(len(set(v['page_team_ids']) & set(v['fixture_team_ids'])), 1, k)


if __name__ == '__main__':
    unittest.main()
