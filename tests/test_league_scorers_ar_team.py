import sys, os, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_league_scorers_ar as b

TONI = 'إيفان توني'
KEY = b.norm(TONI)


def fresh_row(club=None):
    """A row as this build's fetch produced it: club is what 365scores named, or None."""
    return {'rank': 1, 'player_ar': TONI, 'player_365_id': '65760', 'team_ar': club, 'value': 18}


def previous(club, source=None):
    row = {'rank': 1, 'player_ar': TONI, 'player_365_id': '65760', 'team_ar': club, 'value': 18}
    if source:
        row['team_ar_source'] = source
    return row


class TestClubFollowsItsLane(unittest.TestCase):
    """2026-12-07 (parent): team_ar was assigned only when empty, so a club the player->club cache had
    filled could never be corrected - a transfer or a fixed spelling stayed wrong in the file forever.
    These start from the stale value and prove it moves."""

    def test_a_corrected_cache_entry_reaches_a_row_the_cache_had_filled(self):
        row = fresh_row()
        b.resolve_club(row, previous('الاتحاد', 'teams_cache'), {KEY: 'النصر'})
        self.assertEqual(row['team_ar'], 'النصر')
        self.assertEqual(row['team_ar_source'], 'teams_cache')
        self.assertEqual(row['team_ar_previous'], 'الاتحاد')  # the replaced value stays visible

    def test_a_club_the_fetch_named_this_build_is_never_replaced_by_the_cache(self):
        row = fresh_row('الاتحاد')
        b.resolve_club(row, previous('النصر', 'teams_cache'), {KEY: 'النصر'})
        self.assertEqual(row['team_ar'], 'الاتحاد')
        self.assertEqual(row['team_ar_source'], '365scores')

    def test_a_club_an_earlier_fetch_named_is_carried_not_replaced_by_the_caches_short_form(self):
        # 365scores writes full club names; the cache holds short forms ("مان سيتي"). A fetch that is
        # silent today must not cost the row the full name it already had.
        row = fresh_row()
        b.resolve_club(row, previous('مانشستر سيتي', '365scores'), {KEY: 'مان سيتي'})
        self.assertEqual(row['team_ar'], 'مانشستر سيتي')
        self.assertEqual(row['team_ar_source'], 'carried_forward')

    def test_a_row_no_lane_can_name_keeps_its_place_with_no_club(self):
        row = fresh_row()
        b.resolve_club(row, previous('الاتحاد', 'teams_cache'), {})
        self.assertEqual(row['team_ar'], 'الاتحاد')
        self.assertEqual(row['team_ar_source'], 'teams_cache')

    def test_a_new_row_with_no_club_and_no_history_stays_null(self):
        row = fresh_row()
        b.resolve_club(row, None, {})
        self.assertIsNone(row['team_ar'])
        self.assertIsNone(row.get('team_ar_source'))


class TestSecondPass(unittest.TestCase):
    """The pass over every competition, including the ones this build carried: the cache is asked
    again, so a corrected entry reaches a cached club even in a competition whose fetch failed."""

    def test_a_cached_club_in_a_carried_competition_moves_with_the_cache(self):
        row = previous('الاتحاد', 'teams_cache')
        self.assertTrue(b.refill_club(row, {KEY: 'النصر'}))
        self.assertEqual(row['team_ar'], 'النصر')
        self.assertEqual(row['team_ar_previous'], 'الاتحاد')

    def test_a_club_the_fetch_named_is_left_alone(self):
        row = previous('الاتحاد', '365scores')
        self.assertFalse(b.refill_club(row, {KEY: 'النصر'}))
        self.assertEqual(row['team_ar'], 'الاتحاد')

    def test_a_row_with_no_club_is_filled(self):
        row = fresh_row()
        self.assertTrue(b.refill_club(row, {KEY: 'النصر'}))
        self.assertEqual((row['team_ar'], row['team_ar_source']), ('النصر', 'teams_cache'))


if __name__ == '__main__':
    unittest.main()
