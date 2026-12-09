import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import channels_side_order as S

# The two fixtures this rule was written for, copied from the served files on 2026-12-07: the channels rows
# carry the return leg's side order against the first leg's date and kickoff. Two independent sources per leg
# put the centre's side at home (ysscores 95647530 and filgoal 379301 for the 16:00 fixture; ysscores 91488347
# and 365scores game 4886730 for the 19:00 one).
CHANNEL_ROWS = [
    {'date': '2026-11-29', 'kickoff_utc': '2026-11-29T16:00:00Z', 'competition': 'CAF Confederation Cup',
     'home': 'بلاك بولز', 'away': 'الصفاقسي', 'home_name_ar': 'بلاك بولز', 'away_name_ar': 'الصفاقسي',
     'home_slug': 'black-bulls', 'away_slug': 'cs-sfaxien', 'fotmob_home_id': None, 'fotmob_away_id': None,
     'match_key': '2026-11-29|16:00|ys:1379116|ys:102106',
     'canon': '2026-11-29T16:00:00|ys:1379116|ys:102106', 'status': 'confirmed',
     'legacy_keys': ['2026-11-29|16:00|black-bulls|cs-sfaxien', '2026-11-29|16:00|hdfc1025c|hc101c7bb']},
    {'date': '2026-11-29', 'kickoff_utc': '2026-11-29T19:00:00Z', 'competition': 'CAF Confederation Cup',
     'home': 'ريال باماكو', 'away': 'اتحاد العاصمة', 'home_name_ar': 'ريال باماكو',
     'away_name_ar': 'اتحاد العاصمة', 'home_slug': 'real-bamako', 'away_slug': 'usma',
     'fotmob_home_id': None, 'fotmob_away_id': None,
     'match_key': '2026-11-29|19:00|ys:1426272|ys:101628',
     'canon': '2026-11-29T19:00:00|ys:1426272|ys:101628', 'status': 'confirmed',
     'legacy_keys': ['2026-11-29|19:00|real-bamako|usma']},
]

CENTRE_ROWS = [
    {'match_key': '2026-11-29|16:00|ys:102106|ys:1379116', 'date': '2026-11-29',
     'home_team_id': 102106, 'away_team_id': 1379116, 'home_ar': 'الصفاقسي', 'away_ar': 'بلاك بولز',
     'status': 'finished'},
    {'match_key': '2026-11-29|19:00|ys:101628|ys:1426272', 'date': '2026-11-29',
     'home_team_id': 101628, 'away_team_id': 1426272, 'home_ar': 'اتحاد العاصمة', 'away_ar': 'ريال باماكو',
     'status': 'finished'},
    # a second leg on another date, same clubs: it must not be used to order the first leg
    {'match_key': '2027-01-15|17:00|ys:1379116|ys:102106', 'date': '2027-01-15',
     'home_team_id': 1379116, 'away_team_id': 102106, 'home_ar': 'بلاك بولز', 'away_ar': 'الصفاقسي',
     'status': 'not_started'},
]


def feed(rows):
    return {'matches': copy.deepcopy(rows)}


class T(unittest.TestCase):
    def setUp(self):
        self.channels = feed(CHANNEL_ROWS)
        self.report = S.run(self.channels, CENTRE_ROWS, {'102049', '101667'})

    def test_both_legs_come_out_matching_the_centre(self):
        rows = self.channels['matches']
        self.assertEqual(self.report['counts'].get('swapped'), 2)
        for row, centre in zip(rows, CENTRE_ROWS[:2]):
            self.assertEqual(row['match_key'], centre['match_key'])
            self.assertEqual(row['home'], centre['home_ar'])
            self.assertEqual(row['away'], centre['away_ar'])
            self.assertEqual(row['home_name_ar'], centre['home_ar'])
            self.assertEqual(row['away_name_ar'], centre['away_ar'])
            self.assertEqual(row['sides_from_centre'], centre['match_key'])

    def test_the_key_and_canon_both_carry_the_centre_order(self):
        row = self.channels['matches'][0]
        self.assertEqual(row['match_key'], '2026-11-29|16:00|ys:102106|ys:1379116')
        self.assertEqual(row['canon'], '2026-11-29T16:00:00|ys:102106|ys:1379116')
        self.assertEqual(row['home_slug'], 'cs-sfaxien')
        self.assertEqual(row['away_slug'], 'black-bulls')

    def test_the_old_key_survives_in_legacy_keys(self):
        row = self.channels['matches'][0]
        self.assertIn('2026-11-29|16:00|ys:1379116|ys:102106', row['legacy_keys'])
        self.assertIn('2026-11-29|16:00|black-bulls|cs-sfaxien', row['legacy_keys'])

    def test_a_second_leg_on_another_date_is_not_used(self):
        # the 2027-01-15 centre row has the reversed pair; the 2026-11-29 row must take the same-date one
        row = self.channels['matches'][0]
        self.assertNotEqual(row['sides_from_centre'], '2027-01-15|17:00|ys:1379116|ys:102106')

    def test_a_row_that_already_agrees_is_left_alone(self):
        channels = feed([dict(CHANNEL_ROWS[0], match_key='2026-11-29|16:00|ys:102106|ys:1379116',
                              canon='2026-11-29T16:00:00|ys:102106|ys:1379116',
                              home='الصفاقسي', away='بلاك بولز')])
        before = copy.deepcopy(channels)
        report = S.run(channels, CENTRE_ROWS, set())
        self.assertEqual(report['counts'].get('already_agrees'), 1)
        # the row's sides are what this test is about, and they are compared field by field. The whole-dict
        # comparison that stood here would also have forbidden the state fill, which is a different rule and
        # a deliberate one (2026-12-07), so it is named here instead of being smuggled in.
        row = channels['matches'][0]
        for field in ('home', 'away', 'home_name_ar', 'away_name_ar', 'home_slug', 'away_slug',
                      'match_key', 'canon', 'home_team_id', 'away_team_id'):
            self.assertEqual(row.get(field), before['matches'][0].get(field), field)
        self.assertNotIn('sides_from_key', row)
        self.assertNotIn('sides_from_centre', row)

    def test_no_centre_row_keeps_the_listing_order_and_marks_the_row(self):
        channels = feed([{'date': '2026-12-08', 'kickoff_utc': '2026-12-08T16:00:00Z',
                          'home': 'أ', 'away': 'ب', 'match_key': '2026-12-08|16:00|ys:900001|ys:900002',
                          'canon': '2026-12-08T16:00:00|ys:900001|ys:900002'}])
        report = S.run(channels, CENTRE_ROWS, set())
        row = channels['matches'][0]
        self.assertEqual(report['counts'].get('marked_unchecked'), 1)
        self.assertEqual(row['match_key'], '2026-12-08|16:00|ys:900001|ys:900002')
        self.assertTrue(row['sides_unchecked'])
        self.assertIn('no centre row', row['sides_note'])

    def test_a_row_with_no_id_pair_is_not_touched(self):
        fm = {'date': '2026-12-06', 'kickoff_utc': '2026-12-06T16:00:00Z', 'home': 'ويلييتي سبورت',
              'away': 'بترو أتلتيكو', 'fotmob_home_id': '1799393', 'fotmob_away_id': '101668',
              'match_key': '2026-12-06|16:00|fm:1799393|fm:101668',
              'canon': '2026-12-06T16:00:00|fm:1799393|fm:101668',
              'legacy_keys': ['2026-12-06|16:00|x4303bb|xad3bd7']}
        channels = feed([fm])
        before = copy.deepcopy(channels)
        report = S.run(channels, CENTRE_ROWS, {'102049'})
        self.assertEqual(report['counts'].get('no_id_pair'), 1)
        # the row is what this test is about. The document gained the published match_state_rule on 2026-12-07,
        # which is a contract key rather than a row, so the comparison is on the rows.
        self.assertEqual(channels['matches'], before['matches'],
                         'the fm row is a test fixture for the key builder; leave it exactly as it is')

    def test_a_row_that_entered_with_no_state_takes_the_centre_status(self):
        # Owner 2026-12-07 (parent), option (a): the fill lives in the cycle, so a fixture that enters null has a
        # state on the next pass instead of carrying the null for the life of the file.
        channels = feed([dict(CHANNEL_ROWS[0], match_state=None, match_key='2026-11-29|16:00|ys:102106|ys:1379116',
                              canon='2026-11-29T16:00:00|ys:102106|ys:1379116',
                              home='الصفاقسي', away='بلاك بولز')])
        report = S.run(channels, CENTRE_ROWS, set())
        row = channels['matches'][0]
        self.assertEqual(report['state_counts'].get('state_filled'), 1)
        self.assertEqual(row['match_state'], 'finished')
        self.assertEqual(row['match_state_source'], 'match_center.status')
        self.assertIn('entered null', row['match_state_note'])

    def test_a_centre_row_with_no_status_leaves_the_state_null_and_names_itself(self):
        centre = [{'match_key': '2026-11-29|16:00|ys:102106|ys:1379116', 'date': '2026-11-29',
                   'home_team_id': 102106, 'away_team_id': 1379116, 'status': None}]
        channels = feed([dict(CHANNEL_ROWS[0], match_state=None, match_key='2026-11-29|16:00|ys:102106|ys:1379116',
                              canon='2026-11-29T16:00:00|ys:102106|ys:1379116',
                              home='الصفاقسي', away='بلاك بولز')])
        report = S.run(channels, centre, set())
        row = channels['matches'][0]
        self.assertEqual(report['state_counts'].get('no_centre_status'), 1)
        self.assertIsNone(row.get('match_state'))
        self.assertIn('carries no status', row['match_state_note'])

    def _row(self, **kw):
        base = dict(CHANNEL_ROWS[0], match_key='2026-11-29|16:00|ys:102106|ys:1379116',
                    canon='2026-11-29T16:00:00|ys:102106|ys:1379116', home='الصفاقسي', away='بلاك بولز')
        base.update(kw)
        return base

    def test_a_state_advances_along_the_ladder(self):
        """Owner 2026-12-07 (parent): "never overwritten" froze the first reading, so a row that entered not_started
        still said not_started after the centre had finished the match - 52 rows, 49 of them already played. The
        ladder is one way: scheduled < not_started < live < finished."""
        for before in ('scheduled', 'not_started', 'live'):
            channels = feed([self._row(match_state=before)])
            report = S.run(channels, CENTRE_ROWS, set())
            row = channels['matches'][0]
            self.assertEqual(row['match_state'], 'finished', before)
            self.assertEqual(row['match_state_previous'], before, before)
            self.assertEqual(row['match_state_source'], 'match_center.status')
            self.assertEqual(report['state_counts'].get('state_advanced'), 1, before)
        channels = feed([self._row(match_state='finished')])
        report = S.run(channels, CENTRE_ROWS, set())
        self.assertEqual(channels['matches'][0]['match_state'], 'finished')
        self.assertEqual(report['state_counts'].get('state_present'), 1)

    def test_a_state_never_goes_backwards(self):
        """A source that reports an older state after a newer one is wrong, not news: the older reading is refused
        and the row says which row said what."""
        channels = feed([self._row(match_state='live')])
        centre = [dict(CENTRE_ROWS[0], status='not_started')]
        report = S.run(channels, centre, set())
        row = channels['matches'][0]
        self.assertEqual(row['match_state'], 'live')
        self.assertNotIn('match_state_previous', row)
        self.assertEqual(report['state_counts'].get('state_behind_refused'), 1)
        self.assertIn('older state', row['match_state_note'])

        channels = feed([self._row(match_state='finished')])
        report = S.run(channels, [dict(CENTRE_ROWS[0], status='live')], set())
        row = channels['matches'][0]
        self.assertEqual(row['match_state'], 'finished')
        self.assertEqual(report['state_counts'].get('state_behind_refused'), 1)
        self.assertIn('finished is final', row['match_state_note'])

    def test_postponed_beats_a_match_that_has_not_finished(self):
        """A match that has not started, or is being played, can really be postponed, so postponed beats those."""
        for before in ('scheduled', 'not_started', 'live'):
            channels = feed([self._row(match_state=before)])
            report = S.run(channels, [dict(CENTRE_ROWS[0], status='postponed')], set())
            row = channels['matches'][0]
            self.assertEqual(row['match_state'], 'postponed', before)
            self.assertEqual(row['match_state_previous'], before, before)
            self.assertEqual(report['state_counts'].get('state_advanced'), 1, before)

    def test_postponed_does_not_beat_finished(self):
        """Owner 2026-12-07 (parent): a match with a result is never turned back into "postponed". That erases the
        result the user already saw, and a centre row saying so is a centre defect rather than a fact."""
        channels = feed([self._row(match_state='finished')])
        report = S.run(channels, [dict(CENTRE_ROWS[0], status='postponed')], set())
        row = channels['matches'][0]
        self.assertEqual(row['match_state'], 'finished')
        self.assertNotIn('match_state_previous', row)
        self.assertEqual(report['state_counts'].get('state_behind_refused'), 1)
        self.assertIn('finished is final', row['match_state_note'])

    def test_a_postponed_match_that_was_played_advances_to_finished(self):
        """The one way out of postponed: the fixture is played later and the centre reports it finished."""
        channels = feed([self._row(match_state='postponed')])
        report = S.run(channels, CENTRE_ROWS, set())
        row = channels['matches'][0]
        self.assertEqual(row['match_state'], 'finished')
        self.assertEqual(row['match_state_previous'], 'postponed')
        self.assertEqual(report['state_counts'].get('state_advanced'), 1)

    def test_a_row_with_no_id_pair_takes_the_state_from_the_centre_row(self):
        """Owner 2026-12-07 (parent): the two blank-id sides kept match_state null with no note at all, because a row
        with no id pair was left untouched. The state is not a side: it comes from the centre row matched on the key,
        and the sides stay exactly as the listing gave them."""
        row = {'date': '2026-11-30', 'kickoff_gmt': '15:30',
               'match_key': '2026-11-30|15:30|h3aa82c0e|h94b11d17',
               'canon': '2026-11-30T15:30:00|h3aa82c0e|h94b11d17',
               'home': 'سيراميكا كليوباترا', 'away': 'المصري', 'home_name_ar': 'سيراميكا كليوباترا',
               'away_name_ar': 'المصري', 'match_state': None, 'match_state_note': None}
        centre = [{'match_key': '2026-11-30|15:30|h3aa82c0e|h94b11d17', 'date': '2026-11-30',
                   'home_ar': 'سيراميكا كليوباترا', 'away_ar': 'المصري', 'status': 'finished'}]
        channels = feed([row])
        report = S.run(channels, centre, set())
        got = channels['matches'][0]
        self.assertEqual(report['counts'].get('no_id_pair'), 1)
        self.assertEqual(got['match_state'], 'finished')
        self.assertEqual(got['match_state_source'], 'match_center.status')
        self.assertEqual(got['home'], 'سيراميكا كليوباترا')
        self.assertEqual(got['away'], 'المصري')
        self.assertEqual(got['match_key'], '2026-11-30|15:30|h3aa82c0e|h94b11d17')

    def test_the_state_rule_is_published_with_the_file(self):
        channels = feed([dict(CHANNEL_ROWS[0])])
        S.run(channels, CENTRE_ROWS, set())
        self.assertIn('match_state', channels['match_state_rule'])
        self.assertIn('never inferred from the clock', channels['match_state_rule'])
        self.assertIn('never goes backwards', channels['match_state_rule'])
        self.assertIn('finished is final', channels['match_state_rule'])

    def test_a_lying_canon_tag_is_derived_from_the_id_space(self):
        row = {'date': '2026-12-05', 'home': 'بريميرو دي أجوستو', 'away': 'الرجاء البيضاوي',
               'match_key': '2026-12-05|16:00|ys:101667|ys:102049',
               'canon': '2026-12-05T16:00:00|ys:101667|fm:102049'}
        channels = feed([row])
        report = S.run(channels, [], {'102049'})
        self.assertEqual(channels['matches'][0]['canon'], '2026-12-05T16:00:00|ys:101667|ys:102049')
        self.assertEqual(channels['matches'][0]['canon_previous'], '2026-12-05T16:00:00|ys:101667|fm:102049')
        self.assertEqual(report['counts'].get('canon_tag_fixed'), 1)

    def test_an_fm_tag_on_a_number_the_feed_does_not_know_stays(self):
        canon, changed = S.canon_tag('2026-12-06T16:00:00|fm:1799393|fm:101668', {'102049'})
        self.assertFalse(changed)
        self.assertEqual(canon, '2026-12-06T16:00:00|fm:1799393|fm:101668')

    def test_id_universe_reads_both_tables(self):
        ids = S.ys_id_universe({'teams': [{'cid': 'ys:102049'}, {'cid': 'fm:101668'}, {'cid': 'n:اياكس'}]},
                               {'teams': [{'ys_team_id': 101667}, {'ys_team_id': None}]})
        self.assertEqual(ids, {'102049', '101667'})

    def test_a_stale_published_rule_is_replaced(self):
        """Owner 2026-12-07 (parent): the rule was written with setdefault, so once the file carried the first version
        the contract could never change again - the served file still said "never overwritten" after the ladder
        shipped. The rule the file carries has to be the rule the code enforces."""
        channels = feed([dict(CHANNEL_ROWS[0])])
        channels['match_state_rule'] = 'a row that already carries a state is never overwritten'
        S.run(channels, CENTRE_ROWS, set())
        self.assertEqual(channels['match_state_rule'], S.MATCH_STATE_RULE)
        self.assertIn('finished is final', channels['match_state_rule'])
        self.assertNotIn('A row that already carries a state is never overwritten', channels['match_state_rule'])
        self.assertIn('never goes backwards', channels['match_state_rule'])


if __name__ == '__main__':
    unittest.main()


class CanonTagFallback(unittest.TestCase):
    """scripts/build_canon.py: the tag comes from the id space, not from the field the number arrived in."""

    def test_a_known_ys_number_is_tagged_ys_even_when_it_came_from_a_fotmob_field(self):
        import build_canon as B
        self.assertEqual(B.tag_fallback('102049', {}, {'ys:102049': {}}), 'ys:102049')

    def test_a_real_fotmob_hit_still_wins(self):
        import build_canon as B
        self.assertEqual(B.tag_fallback('1799393', {'1799393': 'ys:999'}, {'ys:102049': {}}), 'ys:999')

    def test_an_unknown_number_keeps_its_fm_tag(self):
        import build_canon as B
        self.assertEqual(B.tag_fallback('1799393', {}, {'ys:102049': {}}), 'fm:1799393')


class KeyShapeFollowsTheCentre(unittest.TestCase):
    """One formula, one owner: the centre shapes the key and the channels adopt it.

    Owner 2026-12-07 (parent): the centre keyed the postponed Orlando Pirates fixture `postponed|ys:7866|ys:207873`
    while the channels still served `2026-12-08|NA|had607ef5|h7070a0d7` for the same canon, so a key join between
    the two files lost the row. `docs/key-space.md` calls the dated form with NA in the time field the fallback the
    app cannot read, so the centre's shape is the one that wins, and the key it replaced is kept in legacy_keys.
    """

    def test_the_channels_take_the_centre_key_when_the_pair_agrees(self):
        channels = {'matches': [{'date': '2026-12-08', 'match_key': '2026-12-08|NA|had607ef5|h7070a0d7',
                                 'canon': '|ys:7866|ys:207873', 'status': 'postponed', 'kickoff_utc': None,
                                 'legacy_keys': ['2026-12-05|NA|had607ef5|h7070a0d7']}]}
        centre = [{'match_key': 'postponed|ys:7866|ys:207873', 'date': '2026-12-08',
                   'home_team_id': 7866, 'away_team_id': 207873, 'status': 'postponed'}]
        report = S.run(channels, centre, set())
        row = channels['matches'][0]
        self.assertEqual(row['match_key'], 'postponed|ys:7866|ys:207873')
        self.assertIn('2026-12-08|NA|had607ef5|h7070a0d7', row['legacy_keys'])
        self.assertIn('2026-12-05|NA|had607ef5|h7070a0d7', row['legacy_keys'])
        # the canon `|ys:7866|ys:207873` derives the postponed shape on its own: the key is the row's, not a copy
        self.assertEqual(report['counts'].get('key_derived'), 1)
        self.assertNotIn('key_aligned_from_centre', row)

    def test_a_key_is_derived_from_the_canon_and_a_centre_that_lacks_the_kickoff_does_not_erase_it(self):
        """Owner 2026-12-09 (parent): five rows shipped `|NA|` because the key was copied from the centre.

        The channels row knew the kickoff (canon `2027-01-08T17:00:00`); the centre had none for that fixture,
        so its key said NA. Copying it threw the kickoff away. The row keeps its own key and the disagreement
        is written down instead.
        """
        channels = {'matches': [{'date': '2027-01-08', 'status': 'not_started',
                                 'match_key': '2027-01-08|17:00|ys:102049|ys:101745',
                                 'canon': '2027-01-08T17:00:00|ys:102049|ys:101745',
                                 'legacy_keys': ['2027-01-08|17:00|ys:102049|ys:101745']}]}
        centre = [{'match_key': '2027-01-08|NA|ys:102049|ys:101745', 'date': '2027-01-08',
                   'home_team_id': 102049, 'away_team_id': 101745, 'kickoff_utc': None,
                   'status': 'not_started'}]
        report = S.run(channels, centre, set())
        row = channels['matches'][0]
        self.assertEqual(row['match_key'], '2027-01-08|17:00|ys:102049|ys:101745')
        self.assertEqual(row['key_conflict_from_centre'], '2027-01-08|NA|ys:102049|ys:101745')
        self.assertNotIn('key_aligned_from_centre', row)
        self.assertEqual(report['counts'].get('key_conflict'), 1)

    def test_a_canon_that_names_no_key_leaves_the_centre_key_alone_and_says_so(self):
        channels = {'matches': [{'date': '2027-01-08', 'status': 'not_started',
                                 'match_key': '2027-01-08|17:00|ys:102049|ys:101745', 'canon': None}]}
        centre = [{'match_key': '2027-01-08|NA|ys:102049|ys:101745', 'date': '2027-01-08',
                   'home_team_id': 102049, 'away_team_id': 101745, 'status': 'not_started'}]
        report = S.run(channels, centre, set())
        row = channels['matches'][0]
        self.assertEqual(row['match_key'], '2027-01-08|17:00|ys:102049|ys:101745')
        self.assertEqual(row['key_unchecked_from_centre'], '2027-01-08|NA|ys:102049|ys:101745')
        self.assertNotIn('key_aligned_from_centre', row)
        self.assertEqual(report['counts'].get('key_unchecked'), 1)

    def test_a_centre_key_naming_another_pair_is_not_adopted(self):
        channels = {'matches': [{'date': '2026-12-08', 'match_key': '2026-12-08|NA|had607ef5|h7070a0d7',
                                 'canon': '|ys:7866|ys:207873', 'status': 'postponed'}]}
        centre = [{'match_key': 'postponed|ys:1|ys:2', 'date': '2026-12-08',
                   'home_team_id': 7866, 'away_team_id': 207873, 'status': 'postponed'}]
        S.run(channels, centre, set())
        self.assertEqual(channels['matches'][0]['match_key'], '2026-12-08|NA|had607ef5|h7070a0d7')
