#!/usr/bin/env python3
"""The rules the deep match file must keep: names that agree are not conflicts, names that do not
agree are both kept, and a missing field always says why it is missing."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402


class SameName(unittest.TestCase):
    def test_a_rule_built_spelling_is_the_same_name(self):
        self.assertTrue(b.same_name('توتنهام هوتسبر', 'توتنام هوتسبر'))
        self.assertTrue(b.same_name('استاد القاهرة الدولي', 'استاد القاهرة الدولى'))

    def test_two_people_are_not_the_same_name(self):
        self.assertFalse(b.same_name('أندرو كيتشن', 'محمد السعدي'))
        self.assertFalse(b.same_name('سامي قمصان', 'فيليبي نانزا'))


class SameCompetition(unittest.TestCase):
    def test_a_longer_title_of_one_competition_agrees(self):
        self.assertTrue(b.same_competition('الدوري السعودي', 'الدوري السعودي للمحترفين'))
        self.assertTrue(b.same_competition('الدوري الإنجليزي | الدرجة الأولى', 'دوري الدرجة الأولى الإنجليزي'))

    def test_a_different_competition_does_not(self):
        self.assertFalse(b.same_competition('كأس الرابطة المصرية', 'الدوري المصري'))
        self.assertFalse(b.same_competition('الدوري الإسباني', 'دوري أبطال أوروبا'))


class RoundFromHeader(unittest.TestCase):
    def test_splits_competition_and_round(self):
        comp, rnd = b.round_from_filgoal('الدوري الإنجليزي الممتاز - الأسبوع 14')
        self.assertEqual(comp, 'الدوري الإنجليزي الممتاز')
        self.assertEqual(rnd, 'الأسبوع 14')

    def test_a_header_without_a_round_keeps_the_competition_only(self):
        comp, rnd = b.round_from_filgoal('كأس مصر')
        self.assertEqual(comp, 'كأس مصر')
        self.assertIsNone(rnd)


class VenueProvenance(unittest.TestCase):
    def test_every_part_of_a_venue_carries_its_own_source(self):
        rec = {}
        lu = {}
        vr = {'stadium': 'BMO Stadium', 'stadium_ar': 'ملعب بمو', 'stadium_ar_source': 'generated',
              'city': 'Los Angeles, California', 'country': 'United States', 'capacity': 22937,
              'source_url': 'https://www.fotmob.com/match/1', 'read_at_utc': '2026-12-06T21:36:56Z'}
        fg = {'venue_ar': 'ملعب بمو', 'venue_country_ar': 'أمريكا',
              'source_url': 'https://www.filgoal.com/matches/2', 'read_at_utc': '2026-12-07T00:48:00Z'}
        v = b.build_venue(rec, lu, vr, fg)
        self.assertEqual(v['city'], 'Los Angeles, California')
        self.assertEqual(v['provenance']['city']['source'], b.S_FOTMOB_MATCH)
        # a source-stated Arabic name replaces the generated one and says where it came from
        self.assertEqual(v['name_ar'], 'ملعب بمو')
        self.assertEqual(v['provenance']['name_ar']['source'], b.S_FILGOAL)

    def test_a_venue_the_centre_carried_says_the_page_is_not_recorded(self):
        v = b.build_venue({'stadium_ar': 'استاد القاهرة الدولي'}, {}, {}, {})
        self.assertEqual(v['provenance']['name_ar']['source'], b.S_CENTRE)
        self.assertIn('not recorded', v['provenance']['name_ar']['note'])
        self.assertIsNone(v['city'])


class RefereeShapes(unittest.TestCase):
    def test_the_staged_venue_read_is_flat(self):
        r = b.referee_facts({}, {'referee': 'Andrew Kitchen', 'referee_ar': 'أندرو كيتشن',
                                 'referee_ar_source': 'generated', 'source_url': 'u', 'read_at_utc': 't'})
        self.assertEqual(r['name_latin'], 'Andrew Kitchen')
        self.assertEqual(r['name_ar'], 'أندرو كيتشن')

    def test_the_lineup_page_is_an_object(self):
        r = b.referee_facts({'referee': {'name': 'Víctor Rivas', 'name_ar': 'فيكتور ريفاس',
                                         'name_ar_source': 'generated', 'country': 'USA'},
                             'source_url': 'u', 'read_at_utc': 't'}, {})
        self.assertEqual(r['name_latin'], 'Víctor Rivas')
        self.assertEqual(r['country'], 'USA')

    def test_no_referee_anywhere_is_none_not_an_empty_block(self):
        self.assertIsNone(b.referee_facts({}, {}))


class CoachPreference(unittest.TestCase):
    def test_a_source_stated_name_beats_a_built_one_and_both_stay(self):
        c = b.build_coach('سامي قمصان', {'source_url': 'fg', 'read_at_utc': 't1'},
                          {'name_latin': 'Samy Elsoudany', 'name_ar': 'سامي إيلسوداني',
                           'name_ar_source': 'generated'}, {'source_url': 'tb', 'read_at_utc': 't2'})
        self.assertEqual(c['name_ar'], 'سامي قمصان')
        self.assertEqual(c['name_ar_source'], 'source')
        self.assertEqual(c['name_ar_alternate']['value'], 'سامي إيلسوداني')
        self.assertEqual(c['name_latin'], 'Samy Elsoudany')


class NamingRule(unittest.TestCase):
    """Parent 2026-12-07: for a person, the Arabic only when a source states it. A rule-built
    spelling is an invented value, and a wrong Arabic name is worse than a correct Latin one."""

    def test_a_rule_built_referee_name_is_not_written_as_the_name(self):
        vr = {'referee': 'Michael Oliver', 'referee_ar': 'ميتشايل أوليفير',
              'referee_ar_source': 'generated', 'source_url': 'u', 'read_at_utc': 't'}
        r = b.build_referee({}, {}, vr, {}, {}, '', None)
        self.assertNotIn('name_ar', r)
        self.assertEqual(r['name_ar_absent'], 'not_published')
        self.assertEqual(r['name_ar_generated'], 'ميتشايل أوليفير')
        self.assertEqual(r['name_latin'], 'Michael Oliver')

    def test_a_source_stated_referee_name_is_kept(self):
        fg = {'aux': {'referee': 'أندرو كيتشن'}, 'source_url': 'fg', 'read_at_utc': 't'}
        r = b.build_referee({}, {}, {}, fg, {}, '', None)
        self.assertEqual(r['name_ar'], 'أندرو كيتشن')
        self.assertEqual(r['name_ar_source'], 'source')

    def test_a_rule_built_coach_name_is_not_written_as_the_name(self):
        c = b.build_coach(None, {}, {'name_latin': 'Freyr Alexandersson',
                                     'name_ar': 'فراير أليكسانديرسون',
                                     'name_ar_source': 'generated'},
                          {'source_url': 'tb', 'read_at_utc': 't'})
        self.assertNotIn('name_ar', c)
        self.assertEqual(c['name_ar_absent'], 'not_published')
        self.assertEqual(c['name_latin'], 'Freyr Alexandersson')

    def test_a_venue_keeps_its_rule_built_arabic(self):
        vr = {'stadium': 'BMO Stadium', 'stadium_ar': 'ملعب بمو', 'stadium_ar_source': 'generated',
              'source_url': 'u', 'read_at_utc': 't'}
        v = b.build_venue({}, {}, vr, {})
        self.assertEqual(v['name_ar'], 'ملعب بمو')
        self.assertEqual(v['name_ar_source'], 'generated')


class GoalsAndStats(unittest.TestCase):
    def test_a_goal_keeps_its_photo_and_its_source(self):
        g = b.goals_block([{'type': 'goal', 'minute': 15, 'team': 'home', 'player_ar': 'محمود صلاح',
                            'player_photo': 'p.png', 'source_urls': ['u']}], None)
        self.assertEqual(g[0]['player_photo'], 'p.png')
        self.assertEqual(g[0]['source_urls'], ['u'])

    def test_the_centre_scorers_are_used_when_the_events_file_has_none(self):
        g = b.goals_block(None, {'home': [{'player': 'طاهر', 'minute': 46, 'photo': 'p.png',
                                           'type': 'goal'}], 'away': []})
        self.assertEqual(g[0]['player_ar'], 'طاهر')
        self.assertEqual(g[0]['team'], 'home')

    def test_no_goals_is_none_not_an_empty_list(self):
        self.assertIsNone(b.goals_block(None, {'home': [], 'away': []}))


if __name__ == '__main__':
    unittest.main()

class RefereeArabicTable(unittest.TestCase):
    """The curated table is the only place a referee's Arabic can come from besides a page read on
    the fixture itself. A reviewed or source-stated value is used; a conflict fills nothing."""

    def setUp(self):
        self._saved = b._REF_AR

    def tearDown(self):
        b._REF_AR = self._saved

    def _fotmob(self):
        return {'referee': {'name': 'Michael Oliver', 'name_ar': 'ميتشايل أوليفير',
                            'name_ar_source': 'generated'},
                'source_url': 'https://www.fotmob.com/match/1', 'read_at_utc': '2026-12-07T00:00:00Z'}

    def test_a_source_stated_table_entry_replaces_the_rule_built_spelling(self):
        b._REF_AR = {'michael oliver': {'name_latin': 'Michael Oliver', 'name_ar': 'مايكل أوليفر',
                                        'name_ar_source': 'source', 'source': 'filgoal match page',
                                        'source_url': 'https://www.filgoal.com/matches/1',
                                        'read_at_utc': '2026-12-07T01:00:00Z', 'state': 'ok'}}
        r = b.build_referee({}, self._fotmob(), {}, {}, {}, None, None)
        self.assertEqual(r['name_ar'], 'مايكل أوليفر')
        self.assertEqual(r['name_ar_source'], 'source')
        self.assertEqual(r['name_ar_via'], 'data/referee_names_ar.json')
        self.assertEqual(r['name_ar_generated'], 'ميتشايل أوليفير')
        self.assertEqual(r['provenance']['name_ar']['source_url'], 'https://www.filgoal.com/matches/1')
        self.assertEqual(r['provenance']['name_ar']['read_at_utc'], '2026-12-07T01:00:00Z')

    def test_a_conflicting_table_entry_fills_nothing_and_says_why(self):
        b._REF_AR = {'michael oliver': {'name_latin': 'Michael Oliver', 'state': 'conflict',
                                        'name_ar_absent': 'not_published',
                                        'candidates': [{'name_ar': 'مايكل أوليفر'},
                                                       {'name_ar': 'ميتشايل أوليفير'}]}}
        r = b.build_referee({}, self._fotmob(), {}, {}, {}, None, None)
        self.assertNotIn('name_ar', r)
        self.assertEqual(r['name_ar_absent'], 'not_published')
        self.assertIn('name_ar_generated', r)

    def test_a_table_entry_never_overrides_a_page_that_stated_it(self):
        b._REF_AR = {'michael oliver': {'name_latin': 'Michael Oliver', 'name_ar': 'مايكل أوليفر',
                                        'name_ar_source': 'source', 'source': 'filgoal match page',
                                        'source_url': 'https://www.filgoal.com/matches/1',
                                        'read_at_utc': '2026-12-07T01:00:00Z', 'state': 'ok'}}
        fg = {'aux': {'referee': 'ميكل أوليفر'}, 'source_url': 'https://www.filgoal.com/matches/2',
              'read_at_utc': '2026-12-07T02:00:00Z'}
        r = b.build_referee({}, self._fotmob(), {}, fg, {}, None, None)
        self.assertEqual(r['name_ar'], 'ميكل أوليفر')
        self.assertEqual(r['provenance']['name_ar']['source_url'], 'https://www.filgoal.com/matches/2')
        self.assertNotIn('name_ar_via', r)

class PickThroughALegacyKey(unittest.TestCase):
    """A join must read the row's own key, and a legacy key only when it names the same fixture.

    Owner 2026-12-07 (rekey): the sources this screen joins are keyed by the old key until their own lanes catch up,
    so the row's legacy_keys are the way in. One of those keys named a different fixture (a duplicate the centre
    merged), and taking it first gave the row another match's live page - which is how a referee disappeared.
    """

    def test_the_rows_own_key_wins(self):
        rec = {'match_key': 'a', 'legacy_keys': ['b']}
        self.assertEqual(b.pick({'a': {'v': 1}, 'b': {'v': 2}}, rec), {'v': 1})

    def test_a_legacy_key_is_read_when_the_rows_key_is_absent(self):
        rec = {'match_key': 'a', 'legacy_keys': ['b']}
        self.assertEqual(b.pick({'b': {'v': 2}}, rec), {'v': 2})

    def test_a_legacy_key_for_another_kickoff_does_not_shadow_the_right_one(self):
        rec = {'match_key': '2026-12-20|16:00|ys:101745|ys:102049',
               'legacy_keys': ['2027-01-08|17:00|raja|ahly', '2026-12-20|16:00|al-ahly|raja']}
        m = {'2027-01-08|17:00|raja|ahly': {'ys_match_id': 'wrong'},
             '2026-12-20|16:00|al-ahly|raja': {'ys_match_id': 'right'}}
        self.assertEqual(b.pick(m, rec)['ys_match_id'], 'right')

    def test_nothing_found_is_an_empty_mapping(self):
        self.assertEqual(b.pick({}, {'match_key': 'a'}), {})

