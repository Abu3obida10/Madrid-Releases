#!/usr/bin/env python3
"""The rules the deep match file must keep: names that agree are not conflicts, names that do not
agree are both kept, and a missing field always says why it is missing."""
import io
import os
import sys
import time
import unittest
from unittest import mock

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
        # 2026-12-11: this used Michael Oliver, who was not in the curated table then and is now - the source-list
        # lane added him from an Arabic match page, so the lookup supplied a stated spelling and the assertion was
        # testing the table rather than the rule. The subject is a name the table does not carry, so the generated
        # spelling is the only candidate and the rule is what the test measures.
        vr = {'referee': 'Anthony Taylor', 'referee_ar': 'أنتوني تايلور',
              'referee_ar_source': 'generated', 'source_url': 'u', 'read_at_utc': 't'}
        r = b.build_referee({}, {}, vr, {}, {}, '', None)
        self.assertNotIn('name_ar', r)
        self.assertEqual(r['name_ar_absent'], 'not_published')
        self.assertNotIn('name_ar_generated', r)
        self.assertEqual(r['name_latin'], 'Anthony Taylor')

    def test_a_source_stated_referee_name_is_kept(self):
        fg = {'aux': {'referee': 'أندرو كيتشن'}, 'source_url': 'fg', 'read_at_utc': 't'}
        r = b.build_referee({}, {}, {}, fg, {}, '', None)
        self.assertEqual(r['name_ar'], 'أندرو كيتشن')
        self.assertEqual(r['name_ar_source'], 'source')

    class _Map:
        def __init__(self, ar, how):
            self._ar, self._how = ar, how

        def resolve(self, latin):
            return (({'ar': self._ar} if self._ar else None), self._how)

    def test_a_rule_built_coach_name_is_not_written_as_the_name(self):
        # 2026-12-12 (parent): the contract changed with (ب). An empty coach table no longer means not_published
        # by itself - the player map is asked, and a unique exact whole-name match IS published, marked as what it
        # is. What must never happen is a folded or ambiguous match, or a rule-built spelling.
        with mock.patch.object(b, 'coach_ar_lookup', return_value=None), \
                mock.patch.object(b.names_guard, 'load', return_value=self._Map(None, 'ambiguous')):
            c = b.build_coach(None, {}, {'name_latin': 'Freyr Alexandersson',
                                         'name_ar': 'فراير أليكسانديرسون',
                                         'name_ar_source': 'generated'},
                              {'source_url': 'tb', 'read_at_utc': 't'})
        self.assertNotIn('name_ar', c)
        self.assertEqual(c['name_ar_absent'], 'not_published')
        self.assertEqual(c['name_latin'], 'Freyr Alexandersson')

    def test_a_unique_exact_map_match_is_published_and_says_where_it_came_from(self):
        with mock.patch.object(b, 'coach_ar_lookup', return_value=None), \
                mock.patch.object(b.names_guard, 'load', return_value=self._Map('فراير أليكساندرسون', 'exact')):
            c = b.build_coach(None, {}, {'name_latin': 'Freyr Alexandersson',
                                         'name_ar_source': 'generated'},
                              {'source_url': 'tb', 'read_at_utc': 't'})
        self.assertEqual(c['name_ar'], 'فراير أليكساندرسون')
        self.assertEqual(c['name_ar_matched_by'], 'player_names_ar.json')
        self.assertTrue(c['name_ar_from_latin_map'])
        self.assertNotIn('name_ar_absent', c)

    def test_a_folded_map_match_is_not_published(self):
        with mock.patch.object(b, 'coach_ar_lookup', return_value=None), \
                mock.patch.object(b.names_guard, 'load', return_value=self._Map('فراير أليكساندرسون', 'folded')):
            c = b.build_coach(None, {}, {'name_latin': 'Freyr Alexandersson',
                                         'name_ar_source': 'generated'},
                              {'source_url': 'tb', 'read_at_utc': 't'})
        self.assertNotIn('name_ar', c)
        self.assertEqual(c['name_ar_absent'], 'not_published')

    def test_a_venue_does_not_publish_a_rule_built_arabic_name(self):
        vr = {'stadium': 'BMO Stadium', 'stadium_ar': 'ملعب بمو', 'stadium_ar_source': 'generated',
              'source_url': 'u', 'read_at_utc': 't'}
        v = b.build_venue({}, {}, vr, {})
        self.assertIsNone(v.get('name_ar'))
        self.assertEqual(v['name_ar_absent'], 'not_published')
        self.assertEqual(v['name_latin'], 'BMO Stadium')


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


class TheGoalsWitnessIndexMark(unittest.TestCase):
    """The index row's mark is null, never the string 'none' """

    def test_the_mark_is_null_not_the_word_none(self):
        self.assertIsNone(b.index_goals_witness())
        self.assertNotEqual(b.index_goals_witness(), 'none')

    def test_the_gate_reads_the_word_none_as_a_placeholder_and_null_as_a_value(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        'scripts', 'feed_gate'))
        import validate_feeds as V

        def placeholder_for(value):
            row = {'home_ar': 'أ', 'away_ar': 'ب', 'goals_witness': value}
            res = {'errors': [], 'warnings': [], 'fields': {}, 'status': 'ok'}
            V.check_text_hygiene(res, [('k', row)], {'name': 'match_details/index.json'})
            return [e for e in res['errors'] if e['check'] == 'placeholder']

        self.assertTrue(placeholder_for('none'), 'the word none is a placeholder in a rendered field')
        self.assertFalse(placeholder_for(None), 'null is a value the reader can tell apart')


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
        self.assertNotIn('name_ar_generated', r)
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
        self.assertNotIn('name_ar_generated', r)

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

    The sources this screen joins are keyed by the old key until their own lanes catch up,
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



class OneBadFixtureDoesNotStopTheCycle(unittest.TestCase):
    """the guard that used to raise SystemExit is why the details index stopped
    updating. One fixture missing a value must not cost the other 425 their cycle."""

    def test_a_field_the_previous_build_published_stops_the_row(self):
        doc = {'absent': {'venue': 'probed_empty', 'referee': 'probed_empty', 'round': 'probed_empty'}}
        prev = {'has': {'venue': True, 'referee': False, 'round': True}}
        stopped, allowed = b.note_dropped(doc, prev)          # must not raise
        self.assertEqual(stopped, ['round', 'venue'])
        self.assertEqual(allowed, [])
        self.assertEqual(doc['dropped']['fields'], ['round', 'venue'])
        self.assertIn('no source read this cycle', doc['dropped']['reason'])
        self.assertIn('the last published version stands', doc['stopped']['reason'])

    def test_a_proven_correction_publishes_instead_of_stopping_the_row(self):
        doc = {'absent': {'stats': 'not_played'}}
        prev = {'has': {'stats': True}}
        stopped, allowed = b.note_dropped(doc, prev, allow=('stats',))
        self.assertEqual(stopped, [])
        self.assertEqual(allowed, ['stats'])
        self.assertNotIn('stopped', doc)

    def test_a_fixture_that_kept_its_fields_records_nothing(self):
        doc = {'absent': {}, 'venue': {'name_ar': 'ملعب'}}
        self.assertEqual(b.note_dropped(doc, {'has': {'venue': True}}), ([], []))
        self.assertNotIn('dropped', doc)

    def test_no_previous_row_is_not_a_drop(self):
        doc = {'absent': {'venue': 'no_source'}}
        self.assertEqual(b.note_dropped(doc, {}), ([], []))


class AnEntryIsNeverRemoved(unittest.TestCase):
    """no entry that already exists may leave the index because a cycle did not
    rebuild it."""

    def test_an_entry_the_cycle_did_not_rebuild_is_carried_forward(self):
        prev = {'a|1': {'has': {'venue': True}}, 'gone|2': {'has': {'venue': False}}}
        rows = {'a|1': {'has': {'venue': True}}}
        carried = b.carry_forward(prev, rows)
        self.assertEqual(carried, ['gone|2'])
        self.assertIn('gone|2', rows)
        self.assertIn('carried_forward', rows['gone|2'])
        self.assertEqual(rows['gone|2']['has'], {'venue': False})

    def test_a_rebuilt_entry_is_not_overwritten_by_the_previous_row(self):
        prev = {'a|1': {'has': {'venue': False}}}
        rows = {'a|1': {'has': {'venue': True}}}
        self.assertEqual(b.carry_forward(prev, rows), [])
        self.assertEqual(rows['a|1']['has'], {'venue': True})


class The365GameMustBeThisFixture(unittest.TestCase):
    """The 365 game is the source for the fixtures FotMob does not carry, so it has to prove it is the
    same fixture before it writes anything."""

    def _game(self, home, away):
        return {'_read_at_utc': '2026-12-07T15:20:57Z', 'game': {
            'homeCompetitor': {'name': home}, 'awayCompetitor': {'name': away},
            'stageName': 'ربع النهائي', 'statusText': 'لم تبدأ', 'statusId': 1,
            'venue': {'name': 'أكاديمية أسباير - ملعب 2', 'capacity': 1500, 'countryCode': 'qa'},
            'officials': [{'name': 'Ismael Rosario Lopez Peñuelas'}]}}

    def test_the_age_group_words_do_not_make_it_another_club(self):
        self.assertTrue(b.name_close('إسبانيا', 'إسبانيا تحت 17'))
        self.assertFalse(b.name_close('إسبانيا', 'فرنسا'))

    def test_a_proved_game_fills_the_gaps_and_says_where_they_came_from(self):
        doc = {'home_ar': 'إسبانيا', 'away_ar': 'الأرجنتين', 'absent': {'venue': 'no_source',
                                                                       'referee': 'no_source',
                                                                       'round': 'no_source'}}
        b.fill_from_365(doc, self._game('إسبانيا تحت 17', 'الأرجنتين تحت 17'), 4905517)
        self.assertEqual(doc['venue']['name_ar'], 'أكاديمية أسباير - ملعب 2')
        self.assertEqual(doc['venue']['capacity'], 1500)
        self.assertEqual(doc['venue']['provenance']['name_ar']['source'], b.S_365)
        self.assertEqual(doc['referee']['name_latin'], 'Ismael Rosario Lopez Peñuelas')
        self.assertIsNone(doc['referee']['name_ar'])       # no Arabic name is invented
        self.assertEqual(doc['round']['value'], 'ربع النهائي')
        # The field is no longer written at all - nothing read it
        self.assertNotIn('status_365', doc)
        self.assertEqual(doc['status'], 'لم تبدأ')
        for f in ('venue', 'referee', 'round'):
            self.assertNotIn(f, doc['absent'])

    def test_a_game_for_another_fixture_writes_nothing(self):
        doc = {'home_ar': 'إسبانيا', 'away_ar': 'الأرجنتين', 'absent': {'venue': 'no_source'}}
        b.fill_from_365(doc, self._game('فرنسا', 'البرازيل'), 1)
        self.assertNotIn('venue', doc)
        self.assertIn('venue_365', doc['absent'])

    def test_a_field_another_source_stated_is_never_overwritten(self):
        doc = {'home_ar': 'إسبانيا', 'away_ar': 'الأرجنتين', 'absent': {},
               'venue': {'name_ar': 'ملعب من مصدر تاني', 'sources': []}}
        b.fill_from_365(doc, self._game('إسبانيا تحت 17', 'الأرجنتين تحت 17'), 4905517)
        self.assertEqual(doc['venue']['name_ar'], 'ملعب من مصدر تاني')

    def test_a_source_that_did_not_answer_is_not_a_crash(self):
        doc = {'home_ar': 'إسبانيا', 'away_ar': 'الأرجنتين', 'absent': {'venue': 'no_source'}}
        b.fill_from_365(doc, {'error': 'URLError: timed out'}, 1)
        self.assertNotIn('venue', doc)


class AValueCarriesTheKeyItCameFrom(unittest.TestCase):
    """Enzo Maresca reached the Barcelona x Manchester City row from a page filed
    under manchester-city|leeds-united. A value born for one match is never shown on another."""

    def _rec(self, **kw):
        rec = {'match_key': '2026-12-08|20:00|ys:8634|ys:8456', 'legacy_keys': []}
        rec.update(kw)
        return rec

    def test_its_own_key_is_this_fixture(self):
        rec = self._rec()
        self.assertTrue(b.same_fixture_key(rec, '2026-12-08|20:00|ys:8634|ys:8456'))

    def test_a_legacy_key_of_the_same_kickoff_is_this_fixture(self):
        rec = self._rec(legacy_keys=['2026-12-08|20:00|fc-barcelona|manchester-city'])
        self.assertTrue(b.same_fixture_key(rec, '2026-12-08|20:00|fc-barcelona|manchester-city'))

    def test_another_fixtures_key_is_not(self):
        rec = self._rec()
        self.assertFalse(b.same_fixture_key(rec, '2026-12-02|19:30|manchester-city|leeds-united'))

    def test_a_legacy_key_for_another_kickoff_is_not(self):
        rec = self._rec(legacy_keys=['2026-12-02|19:30|manchester-city|leeds-united'])
        self.assertFalse(b.same_fixture_key(rec, '2026-12-02|19:30|manchester-city|leeds-united'))

    def test_a_foreign_page_is_dropped_and_the_key_is_recorded(self):
        rec = self._rec()
        page = {'coaches': [{'side': 'away', 'name_ar': 'إنزو ماريسكا'}]}
        value, mismatch = b.drop_foreign(rec, b.S_FILGOAL, '2026-12-02|19:30|manchester-city|leeds-united', page)
        self.assertEqual(value, {})
        self.assertEqual(mismatch['key'], '2026-12-02|19:30|manchester-city|leeds-united')
        self.assertIn('another fixture key', mismatch['reason'])

    def test_this_fixtures_page_is_kept(self):
        rec = self._rec()
        page = {'coaches': [{'side': 'away', 'name_ar': 'إنزو ماريسكا'}]}
        value, mismatch = b.drop_foreign(rec, b.S_FILGOAL, rec['match_key'], page)
        self.assertEqual(value, page)
        self.assertIsNone(mismatch)

    def test_pick_keyed_keeps_the_key_the_value_came_from(self):
        rec = self._rec(legacy_keys=['2026-12-08|20:00|fc-barcelona|manchester-city'])
        key, value = b.pick_keyed({'2026-12-08|20:00|fc-barcelona|manchester-city': {'x': 1}}, rec)
        self.assertEqual(key, '2026-12-08|20:00|fc-barcelona|manchester-city')
        self.assertEqual(value, {'x': 1})
        self.assertEqual(b.pick_keyed({}, rec), (None, {}))

    def test_pick_keyed_never_reaches_a_key_the_row_does_not_carry(self):
        rec = self._rec()
        self.assertEqual(b.pick_keyed({'2026-12-02|19:30|manchester-city|leeds-united': {'x': 1}}, rec),
                         (None, {}))


class ThePageBlockIsASourceWithoutALineup(unittest.TestCase):
    """the meetings sit on the same page read as the lineup, and the details screen
    is what shows them. They are published as their own file, so no lineup file changes shape and a fixture
    with no published XI still has meetings."""

    def _block(self, home_id, away_id, league):
        return {'last5': [{'utc': '2026-11-24T01:20:00.000Z', 'league_latin': league,
                           'home_id': str(home_id), 'away_id': str(away_id),
                           'score_home': 2, 'score_away': 1}],
                'source': 'FotMob match page (head-to-head block)',
                'source_url': 'https://www.fotmob.com/match/1',
                'read_at_utc': '2026-12-07T15:20:57Z'}

    def _league(self):
        from build_match_h2h_ar import MAP
        return sorted(MAP)[0]

    def _league_and_clubs(self):
        """A mapped league and two clubs that sit in the country its Arabic name belongs to.

        The label is now checked against the clubs, so a test that pairs a German league
        with any two clubs at all is asserting the defect. The pair has to come from the league's own country.
        """
        from build_match_h2h_ar import MAP, load_competition_country, load_team_countries
        declared, countries = load_competition_country(), load_team_countries()
        for latin in sorted(MAP):
            entry = declared.get(MAP[latin])
            if not entry:
                continue
            allowed = {entry[0]} | set(entry[1] or ())
            ids = sorted(i for i, c in countries.items() if c in allowed)
            if len(ids) >= 2:
                return latin, ids[0], ids[1]
        self.skipTest('no mapped league has two clubs whose country agrees with it')

    def test_a_block_with_arabic_clubs_and_a_mapped_competition_is_used(self):
        ar = {str(t.get('ys_team_id')): t.get('name_ar') for t in
              (b.load('crests_by_id.json') or {}).get('teams') or [] if t.get('name_ar')}
        league, home_id, away_id = self._league_and_clubs()
        out = b.page_h2h_block({'h2h': self._block(home_id, away_id, league)})
        self.assertIsNotNone(out)
        self.assertEqual(out['matches'][0]['home_ar'], ar[home_id])
        self.assertEqual(out['matches'][0]['competition_ar'], __import__('build_match_h2h_ar').MAP[league])

    def test_a_mapped_competition_whose_country_the_clubs_do_not_sit_in_is_not_printed(self):
        ar = {str(t.get('ys_team_id')): t.get('name_ar') for t in
              (b.load('crests_by_id.json') or {}).get('teams') or [] if t.get('name_ar')}
        from build_match_h2h_ar import load_competition_country, load_team_countries
        declared, countries = load_competition_country(), load_team_countries()
        league, home_id, away_id = self._league_and_clubs()
        allowed = set(declared[__import__('build_match_h2h_ar').MAP[league]][0])
        outside = sorted(i for i, c in countries.items() if c not in allowed and i in ar)
        if not outside:
            self.skipTest('no club outside the league country')
        out = b.page_h2h_block({'h2h': self._block(outside[0], home_id, league)})
        self.assertIsNotNone(out)
        self.assertIsNone(out['matches'][0]['competition_ar'])
        self.assertTrue(out['matches'][0]['competition_ar_unverified'])

    def _league_first(self):
        return self._league()

    def test_a_club_without_an_arabic_name_drops_the_row(self):
        self.assertIsNone(b.page_h2h_block({'h2h': self._block('not-a-team', 'also-not', self._league())}))

    def test_a_competition_that_is_not_mapped_drops_the_row(self):
        ar = {str(t.get('ys_team_id')): t.get('name_ar') for t in
              (b.load('crests_by_id.json') or {}).get('teams') or [] if t.get('name_ar')}
        ids = sorted(ar)[:2]
        self.assertIsNone(b.page_h2h_block({'h2h': self._block(ids[0], ids[1], 'Some League Nobody Mapped')}))

    def test_no_block_is_none(self):
        self.assertIsNone(b.page_h2h_block({}))
        self.assertIsNone(b.page_h2h_block({'h2h': None}))


class StatisticsBelongToTheMatchThatWasPlayed(unittest.TestCase):
    """the return leg of a tie was published with has.stats true while it was still
    not_started, because the played match's row is filed under the return leg's key."""

    ROW = {'match_key': '2026-11-29|16:00|ys:101745|ys:101667', 'status': 'finished',
           'legacy_keys': ['2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto']}
    LEG2 = {'match_key': '2027-01-15|17:00|ys:101667|ys:101745', 'status': 'not_started',
            'legacy_keys': ['2027-01-15|17:00|cd-1º-de-agosto|al-ahly-egypt']}
    BLOCK = {'stats': [{'key': 'possession', 'label_ar': 'الاستحواذ', 'home': 57, 'away': 43,
                        'sources': [{'source': 'FotMob', 'url': 'u', 'read_at_utc': 't'}]}]}
    KM = {'2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto': '2027-01-15|17:00|ys:101667|ys:101745'}

    def test_the_played_match_takes_the_row_filed_under_the_return_leg(self):
        stats = {'2027-01-15|17:00|ys:101667|ys:101745': self.BLOCK}
        block, key = b.stats_for(self.ROW, stats, self.KM, self.ROW['match_key'])
        self.assertIsNotNone(block)
        self.assertEqual(key, '2027-01-15|17:00|ys:101667|ys:101745')

    def test_the_unplayed_return_leg_has_no_statistics(self):
        stats = {'2027-01-15|17:00|ys:101667|ys:101745': self.BLOCK}
        block, key = b.stats_for(self.LEG2, stats, self.KM, self.LEG2['match_key'])
        self.assertIsNone(block)
        self.assertIsNone(key)

    def test_a_row_filed_under_another_fixture_is_not_read(self):
        stats = {'2026-12-02|20:15|ys:10261|ys:10260': self.BLOCK}
        block, key = b.stats_for(self.ROW, stats, {}, self.ROW['match_key'])
        self.assertIsNone(block)

    def test_its_own_row_is_read(self):
        stats = {self.ROW['match_key']: self.BLOCK}
        block, key = b.stats_for(self.ROW, stats, {}, self.ROW['match_key'])
        self.assertIsNotNone(block)
        self.assertEqual(key, self.ROW['match_key'])

    def test_played_is_finished_or_live_only(self):
        self.assertTrue(b.played({'status': 'finished'}))
        self.assertTrue(b.played({'status': 'live'}))
        self.assertFalse(b.played({'status': 'not_started'}))
        self.assertFalse(b.played({'status': 'postponed'}))
        self.assertFalse(b.played({}))


class EveryValueRecordsItsKey(unittest.TestCase):
    """stats_filed_under was right and it was only on statistics. A url says where a
    value was read; the key says which fixture the page was filed under."""

    REC = {'match_key': '2026-12-08|20:00|ys:8634|ys:8456', 'legacy_keys': []}

    def test_a_value_from_a_page_gets_the_key_that_page_was_filed_under(self):
        doc = {'coaches': {'away': {'name_ar': 'إنزو ماريسكا',
                                    'provenance': {'name_ar': {'source': b.S_FILGOAL, 'source_url': 'u',
                                                               'read_at_utc': 't'}}}}}
        b.stamp_source_keys(doc, {b.S_FILGOAL: '2026-12-02|19:30|manchester-city|leeds-united'})
        self.assertEqual(doc['coaches']['away']['provenance']['name_ar']['source_key'],
                         '2026-12-02|19:30|manchester-city|leeds-united')

    def test_a_field_whose_every_value_came_from_another_key_is_foreign(self):
        doc = {'coaches': {'away': {'name_ar': 'إنزو ماريسكا',
                                    'provenance': {'name_ar': {'source': b.S_FILGOAL, 'source_key':
                                                               '2026-12-02|19:30|manchester-city|leeds-united',
                                                               'read_at_utc': 't'}}}}}
        hits = b.foreign_fields(doc, self.REC)
        self.assertEqual([h['source'] for h in hits], ['coaches'])
        self.assertIn('manchester-city|leeds-united', hits[0]['key'])

    def test_a_field_from_this_fixtures_key_is_not_foreign(self):
        doc = {'venue': {'name_ar': 'ملعب',
                         'provenance': {'name_ar': {'source': b.S_FILGOAL, 'source_key': self.REC['match_key'],
                                                    'read_at_utc': 't'}}}}
        self.assertEqual(b.foreign_fields(doc, self.REC), [])

    def test_a_field_with_no_recorded_key_is_not_foreign(self):
        doc = {'venue': {'name_ar': 'ملعب',
                         'provenance': {'name_ar': {'source': b.S_FILGOAL, 'read_at_utc': 't'}}}}
        self.assertEqual(b.foreign_fields(doc, self.REC), [])

    def test_a_legacy_key_of_the_same_kickoff_is_not_foreign(self):
        rec = {'match_key': '2026-12-08|20:00|ys:8634|ys:8456',
               'legacy_keys': ['2026-12-08|20:00|fc-barcelona|manchester-city']}
        doc = {'round': {'value': 'دور المجموعات', 'source': b.S_FILGOAL,
                         'source_key': '2026-12-08|20:00|fc-barcelona|manchester-city', 'read_at_utc': 't'}}
        self.assertEqual(b.foreign_fields(doc, rec), [])

    def test_goals_on_a_fixture_that_was_never_played_is_a_correction_not_a_loss(self):
        doc = {'absent': {'goals': 'probed_empty'}}
        stopped, allowed = b.note_dropped(doc, {'has': {'goals': True}}, allow=('stats', 'goals'))
        self.assertEqual(stopped, [])
        self.assertEqual(allowed, ['goals'])


class AStoppedRowSaysWhyEachFieldWent(unittest.TestCase):
    """the gate has to tell a correction from a loss. The row carries the reason this
    build recorded, and the last published values stand.

    `reasons: {referee.country: null}` is not a reason, it is the field name repeated.
    Every stopped field now says what happened, in words, and names the sources this cycle did read."""

    def test_every_stopped_field_says_what_happened(self):
        prev = {'has': {'coaches': True}, 'probed': True}
        row = b.stopped_row(prev, {'fields': ['coaches', 'stats'], 'reason': 'r'},
                            {'coaches': 'probed_empty', 'stats': 'not_played'}, reads=['filgoal page'])
        self.assertEqual(row['has'], {'coaches': True})
        self.assertEqual(row['stopped']['reason'], 'r')
        for field, text in row['stopped']['reasons'].items():
            self.assertIsInstance(text, str)
            self.assertIn('filgoal page', text)
            self.assertNotEqual(text.strip(), field)

    def test_a_field_with_no_absence_record_still_says_what_happened(self):
        row = b.stopped_row({'has': {}}, {'fields': ['venue']}, {}, reads=['lineup file'])
        text = row['stopped']['reasons']['venue']
        self.assertIsInstance(text, str)
        self.assertIn('venue', text)
        self.assertIn('lineup file', text)

    def test_the_reason_distinguishes_not_read_from_read_and_empty(self):
        not_read = b.stopped_row({}, {'fields': ['referee.country']}, {'referee': 'not_probed'}, reads=[])
        read_empty = b.stopped_row({}, {'fields': ['referee.country']}, {'referee': 'probed_empty'}, reads=[])
        self.assertIn('no page that states', not_read['stopped']['reasons']['referee.country'])
        self.assertIn('did not carry it', read_empty['stopped']['reasons']['referee.country'])

    def test_a_stopped_row_still_publishes_the_centres_facts(self):
        # the whole point: a field that cannot be proved does not freeze the status, the score or the kickoff
        row = b.stopped_row({'has': {}, 'status': 'live', 'score': {'home': 0, 'away': 0}},
                            {'fields': ['referee.country']}, {'referee': 'not_probed'},
                            centre_facts={'status': 'finished', 'score': {'home': 1, 'away': 0},
                                          'kickoff_utc': '2026-12-07T18:15:00Z'})
        self.assertEqual(row['status'], 'finished')
        self.assertEqual(row['score'], {'home': 1, 'away': 0})
        self.assertEqual(row['kickoff_utc'], '2026-12-07T18:15:00Z')
        self.assertEqual(row['stopped']['fields'], ['referee.country'])


class AHeadToHeadMeetingKeepsItsCompetitionLabel(unittest.TestCase):
    """28 rows were frozen over an Arabic competition label inside the h2h block. The
    label is the same meeting and the same league, so it is carried as it was instead of freezing the page."""

    def test_a_meeting_keeps_the_label_the_last_build_published(self):
        prev = {'h2h': {'matches': [{'utc': 'u1', 'home_ar': 'أ', 'away_ar': 'ب',
                                     'competition_ar': 'دوري أبطال آسيا'}]}}
        doc = {'h2h': {'matches': [{'utc': 'u1', 'home_ar': 'أ', 'away_ar': 'ب', 'competition_ar': None}]}}
        self.assertEqual(b.carry_h2h_labels(doc, prev), 1)
        row = doc['h2h']['matches'][0]
        self.assertEqual(row['competition_ar'], 'دوري أبطال آسيا')
        self.assertTrue(row['competition_ar_carried'])

    def test_a_meeting_the_last_build_did_not_carry_gets_no_label(self):
        prev = {'h2h': {'matches': [{'utc': 'u2', 'home_ar': 'ج', 'away_ar': 'د',
                                     'competition_ar': 'دوري'}]}}
        doc = {'h2h': {'matches': [{'utc': 'u1', 'home_ar': 'أ', 'away_ar': 'ب'}]}}
        self.assertEqual(b.carry_h2h_labels(doc, prev), 0)
        self.assertNotIn('competition_ar', doc['h2h']['matches'][0])


class AMissingPageH2HFileIsNotZeroMeetings(unittest.TestCase):
    """a file that was never published says no_source, not zero meetings."""

    def test_no_published_file_says_no_source(self):
        self.assertEqual(b.h2h_absent_reason(True, False, False), 'no_source')

    def test_a_fixture_nothing_read_also_says_no_source(self):
        self.assertEqual(b.h2h_absent_reason(False, False, False), 'no_source')

    def test_a_published_file_with_nothing_for_this_fixture_is_probed_empty(self):
        self.assertEqual(b.h2h_absent_reason(True, True, False), 'probed_empty')

    def test_a_fixture_that_was_never_read_is_not_probed(self):
        self.assertEqual(b.h2h_absent_reason(False, True, False), 'not_probed')

    def test_a_value_that_exists_has_no_absent_reason(self):
        self.assertIsNone(b.h2h_absent_reason(True, False, True))


class AValueInsideAFieldIsAField(unittest.TestCase):
    """the stop rule covers the values inside a composite field, not only its name.

    Except the four parts of the ground the screen does not draw
    (`NOT_A_LOSS_PATHS`). A sub-field that is drawn still stops the row."""

    def test_a_value_that_vanishes_inside_venue_stops_the_row(self):
        # The rule stands for a part of the ground the screen draws. The city is on
        # the screen (`has_city`); the country code, the capacity, the Latin name and the source kind are not, and a
        # row held on old data over a field nobody draws is a bigger loss than the field. Those four are still
        # recorded in `dropped` with a written reason - see tests/test_details_venue_subfield.py.
        prev = {'venue': {'name_ar': 'ملعب', 'city': 'الدوحة', 'country_code': 'qa', 'capacity': 1000}}
        doc = {'venue': {'name_ar': 'ملعب', 'capacity': 1000}}
        stopped_here = b.note_nested(doc, prev)
        # 2026-12-12: the return value is what this function stopped, and both paths are still recorded where a
        # reader looks for them. The caller unions the return into the stopped set, so returning every path it
        # looked at stopped a path this function had just excused.
        self.assertEqual(sorted(doc['dropped']['fields']), ['venue.city', 'venue.country_code'])
        self.assertEqual(stopped_here, ['venue.city'])
        self.assertIn('venue.city', doc['stopped']['fields'])
        self.assertNotIn('venue.country_code', doc['stopped']['fields'])

    def test_a_list_with_fewer_rows_is_not_a_lost_field(self):
        prev = {'goals': [{'minute': 12}, {'minute': 40}]}
        doc = {'goals': [{'minute': 12}]}
        self.assertEqual(b.note_nested(doc, prev), [])

    def test_a_provenance_entry_is_not_a_value_of_its_own(self):
        prev = {'venue': {'country_code': 'qa',
                          'provenance': {'country_code': {'source': 'x', 'source_url': 'u',
                                                          'read_at_utc': 't', 'source_key': 'k'}}}}
        doc = {'venue': {'country_code': 'qa'}}
        self.assertEqual(b.note_nested(doc, prev), [])

    def test_a_correction_the_build_can_prove_is_allowed(self):
        prev = {'stats': {'home': {'shots': 3}}}
        doc = {}
        self.assertEqual(b.note_nested(doc, prev, allow=('stats',)), [])

    def test_an_absent_record_is_not_a_value(self):
        prev = {'absent': {'venue': 'probed_empty'}, 'venue': {'name_ar': 'ملعب'}}
        doc = {'venue': {'name_ar': 'ملعب'}}
        self.assertEqual(b.note_nested(doc, prev), [])

    def test_a_null_is_not_a_published_value(self):
        prev = {'venue': {'name_latin': None, 'name_ar': 'ملعب'}}
        doc = {'venue': {'name_ar': 'ملعب'}}
        self.assertEqual(b.note_nested(doc, prev), [])


class AStoppedRowDoesNotDenyTheFileItNames(unittest.TestCase):
    """a row cannot say "here is the file" and "there is no file" at once."""

    def test_a_stale_absent_reason_goes_when_the_file_is_there(self):
        row = {'file': None, 'file_absent_reason': 'no file for this key in the match_details/ directory listing',
               'stopped': {'fields': ['venue']}}
        out = b.row_file(row, 'match_details/2026_11_29_16_00_ys_101745_ys_101667.json', True)
        self.assertEqual(out['file'], 'match_details/2026_11_29_16_00_ys_101745_ys_101667.json')
        self.assertNotIn('file_absent_reason', out)

    def test_a_row_with_no_file_keeps_a_reason(self):
        out = b.row_file({'file': 'x'}, None, False)
        self.assertIsNone(out['file'])
        self.assertIn('no file for this key', out['file_absent_reason'])


class TheIndexAlwaysSaysHowManyValuesCameFromElsewhere(unittest.TestCase):
    """a field written only when non-empty cannot be told apart from one nobody writes."""

    def test_a_row_with_no_foreign_value_says_zero(self):
        self.assertEqual(b.mismatch_keys({}), [])
        self.assertEqual(b.mismatch_keys({'key_mismatch': []}), [])

    def test_a_foreign_value_names_the_key_it_came_from(self):
        doc = {'key_mismatch': [{'source': 'coaches', 'key': '2026-12-02|20:15|ys:10261|ys:10260'},
                                {'source': 'venue', 'key': '2026-11-30|18:00|ys:1|ys:2'}]}
        self.assertEqual(b.mismatch_keys(doc),
                         ['2026-12-02|20:15|ys:10261|ys:10260', '2026-11-30|18:00|ys:1|ys:2'])


class AFlaggedBlockCorrectsAStoppedRowWithoutUnstoppingIt(unittest.TestCase):
    """a known-wrong stats block must not publish as verified even when the row is
    stopped for another field, and a row with no published file has nothing to correct."""

    def test_no_published_doc_means_no_correction(self):
        self.assertIsNone(b.flag_stats_on_published('k', None, {'k': {'why': 'x', 'cited_id': '1'}}))
        self.assertIsNone(b.flag_stats_on_published('other', {'stats': {'rows': [{'state': 'verified'}]}},
                                                    {'k': {'why': 'x'}}))

    def test_a_stopped_row_keeps_its_values_and_loses_only_verified(self):
        pub = {'venue': {'name': 'Cairo Stadium'},
               'stats': {'rows': [{'state': 'verified', 'n': 1}, {'state': 'id_unverified', 'n': 2}]}}
        flags = {'k': {'why': 'the page is another match', 'cited_id': '5795612', 'page_title': 'Man Utd v Newcastle'}}
        out = b.flag_stats_on_published('k', pub, flags, '2026-12-08T00:00:00Z')
        self.assertEqual([r['state'] for r in out['stats']['rows']], ['id_mismatch', 'id_unverified'])
        self.assertEqual(out['venue'], {'name': 'Cairo Stadium'})
        self.assertTrue(out['stats_corrected_on_stopped_row'])
        self.assertEqual(out['stats']['flagged']['cited_id'], '5795612')


class TheCitationComesFromTheMap(unittest.TestCase):
    """rebuild every cited id from the map; where the map has no id the citation goes."""

    def _block(self, fotmob_id):
        return {'rows': [{'key': 'possession', 'state': 'verified', 'sources': [
            {'source': 'FotMob', 'url': 'https://www.fotmob.com/match/%s' % fotmob_id},
            {'source': 'YSscores', 'url': 'https://www.ysscores.com/ar/match/%s/x' % fotmob_id}]}]}

    def test_a_cited_id_is_replaced_by_the_proven_one(self):
        out, cit = b.rebuild_citations(self._block('5795612'), '5795543')
        urls = [s['url'] for s in out['rows'][0]['sources']]
        self.assertEqual(urls[0], 'https://www.fotmob.com/match/5795543')
        self.assertEqual(out['rows'][0]['sources'][0]['id_corrected_from'], '5795612')
        self.assertEqual(cit['corrected'], [{'from': '5795612', 'to': '5795543'}])

    def test_the_ysscores_url_is_never_rewritten(self):
        out, _ = b.rebuild_citations(self._block('5795612'), '5795543')
        self.assertEqual(out['rows'][0]['sources'][1]['url'],
                         'https://www.ysscores.com/ar/match/5795612/x')

    def test_no_proven_id_drops_the_citation_and_says_so(self):
        out, cit = b.rebuild_citations(self._block('5795612'), '')
        self.assertEqual([s['source'] for s in out['rows'][0]['sources']], ['YSscores'])
        self.assertEqual(cit['dropped'], 1)
        self.assertIn('no proven fotmob id', cit['reason'])

    def test_nothing_to_change_is_not_recorded(self):
        out, cit = b.rebuild_citations(self._block('5795543'), '5795543')
        self.assertIsNone(cit)
        self.assertNotIn('citations', out)


class AYsscoresCitationStandsOnARead(unittest.TestCase):
    """a url built from an id is not a citation until the page it resolves to is read."""

    def _block(self):
        return {'rows': [{'key': 'possession', 'state': 'verified', 'sources': [
            {'source': 'FotMob', 'url': 'https://www.fotmob.com/match/6050109'},
            {'source': 'YSscores', 'url': 'https://www.ysscores.com/ar/match/4818353/x'}]}]}

    def test_a_page_that_names_the_fixture_marks_the_entry(self):
        reads = {'https://www.ysscores.com/ar/match/4818353/x':
                 {'result': 'proven', 'title': 'نتيجة مباراة', 'read_at_utc': '2026-12-08T01:40:00Z'}}
        out, r = b.apply_ys_citation_reads(self._block(), reads)
        self.assertEqual(out['rows'][0]['sources'][1]['read_verified']['read_at_utc'], '2026-12-08T01:40:00Z')
        self.assertEqual(r['proven'], 1)

    def test_a_page_that_is_another_match_drops_the_entry_with_its_reason(self):
        reads = {'https://www.ysscores.com/ar/match/4818353/x':
                 {'result': 'failed', 'why': 'the page resolves to another match'}}
        out, _ = b.apply_ys_citation_reads(self._block(), reads)
        self.assertEqual([x['source'] for x in out['rows'][0]['sources']], ['FotMob'])
        self.assertEqual(out['ys_citations_dropped'][0]['why'], 'the page resolves to another match')

    def test_an_unread_url_is_left_alone(self):
        out, r = b.apply_ys_citation_reads(self._block(), {})
        self.assertIsNone(r)
        self.assertEqual(len(out['rows'][0]['sources']), 2)


class AnAbsentReasonBelongsToTheFieldNotTheFixture(unittest.TestCase):
    """not_probed is a promise to read, no_source is a fact about the fixture."""

    def test_a_page_that_was_read_and_carried_nothing_says_probed_empty(self):
        self.assertEqual(b.absent_reason(True, True), 'probed_empty')

    def test_a_page_not_read_yet_says_not_probed(self):
        self.assertEqual(b.absent_reason(False, True), 'not_probed')

    def test_a_field_no_source_can_state_says_no_source(self):
        self.assertEqual(b.absent_reason(False, False), 'no_source')

    def test_an_unknown_source_never_claims_no_source(self):
        self.assertEqual(b.absent_reason(False, None), 'not_probed')

    def test_a_previous_probed_empty_is_not_evidence_for_this_cycle(self):
        # the field is recomputed from its own page every build; nothing carries the old claim forward
        self.assertEqual(b.absent_reason(False, True), 'not_probed')


class TheIndexSaysWhenItWasBuilt(unittest.TestCase):
    """a field named updated_at reports this file's build, not another file's age."""

    def test_updated_at_is_the_build_time_and_the_centre_stamp_sits_beside_it(self):
        s = b.index_stamps('2026-12-07T23:16:08Z', '2026-12-08T02:30:00Z')
        self.assertEqual(s['updated_at'], '2026-12-08T02:30:00Z')
        self.assertEqual(s['centre_updated_at'], '2026-12-07T23:16:08Z')

    def test_two_builds_over_the_same_centre_do_not_report_the_same_age(self):
        a = b.index_stamps('2026-12-07T23:16:08Z', '2026-12-08T02:30:00Z')
        c = b.index_stamps('2026-12-07T23:16:08Z', '2026-12-08T03:00:00Z')
        self.assertNotEqual(a['updated_at'], c['updated_at'])
        self.assertEqual(a['centre_updated_at'], c['centre_updated_at'])


class AWrongPageRemovalKeepsItsOwnReason(unittest.TestCase):
    """five rows went blank and said probed_empty - "a page was read and had nothing" -
    when what happened is that the venue or referee came from another match's page and was removed."""

    def test_the_wrong_page_reason_is_not_replaced_by_the_generic_one(self):
        doc = {'absent': {'venue': 'source_wrong_match'},
               'dropped': {'fields': ['venue'], 'allowed': ['venue'],
                           'reason': 'read from a page filed under another fixture id (4818347)',
                           'wrong_page': {'cited_id': '4818347', 'fields': ['venue']}}}
        b.note_dropped(doc, {'has': {'venue': True}})
        self.assertEqual(doc['dropped']['reason'],
                         'read from a page filed under another fixture id (4818347)')
        self.assertEqual(doc['dropped']['wrong_page']['cited_id'], '4818347')
        self.assertEqual(doc['dropped']['fields'], ['venue'])

    def test_a_loss_with_no_wrong_page_record_still_gets_the_generic_reason(self):
        doc = {'absent': {'venue': 'probed_empty'}}
        b.note_dropped(doc, {'has': {'venue': True}})
        self.assertIn('no source read this cycle states them', doc['dropped']['reason'])
        self.assertNotIn('wrong_page', doc['dropped'])


class CoverageSaysWhichOfThreeItIs(unittest.TestCase):
    """a counter that adds "no source can ever state this" to "we read the page and
    did not fill it" stops meaning "we have a defect" and becomes "some rows are what they are"."""

    def test_a_value_is_present(self):
        self.assertEqual(b.field_state(True, None), 'present')
        self.assertEqual(b.field_state(True, 'probed_empty'), 'present')

    def test_a_source_grounded_absence_is_checked_absent(self):
        for why in ('probed_empty', 'no_source', 'not_played'):
            self.assertEqual(b.field_state(False, why), 'checked_absent', why)

    def test_a_read_that_did_not_happen_is_not_the_sources_answer(self):
        # A reason that describes the reading - the page was not read, the read did not come back, the budget ran
        # out - is not the source saying no: on the served index at 2026-12-11T07:55:41Z, 554 rows were filed as
        # "the source said no" while their own reason said nobody had read them. The reason stays written in
        # `absent`; the word is the honest one now. 2026-12-12 (parent): `not_read_this_cycle` is the one of the
        # three that says the fixture WAS read, so it got a word of its own instead of sharing `not_probed`.
        self.assertEqual(b.field_state(False, 'not_read_this_cycle'), 'not_read_this_cycle')
        for why in ('source_unreachable', 'read_budget_exhausted'):
            self.assertEqual(b.field_state(False, why), 'not_probed', why)

    def test_a_lost_value_is_not_a_read_act(self):
        # `removed_unwitnessed` was filed with the read acts and it is the one token there that is not one: it
        # says a value the last build published was not witnessed leaving, which is a loss - the thing this
        # counter exists to count. Filed as `not_probed` it disappeared from the only column that reports it:
        # 121 rows on the served index at 2026-12-11T09:07:36Z (27 referee, 27 h2h, 26 stats, 21 coaches,
        # 10 round, 10 players). It says `checked_absent`, where a reader can see it.
        self.assertEqual(b.field_state(False, 'removed_unwitnessed'), 'checked_absent')

    def test_a_page_nobody_read_is_its_own_state(self):
        # not_probed was counted as `missing`, so the defect count reported how many fixtures had a readable
        # page rather than how many fields the build failed to answer. It is a coverage statement of its own.
        self.assertEqual(b.field_state(False, 'not_probed'), 'not_probed')

    def test_a_value_this_build_proved_and_did_not_publish_is_missing(self):
        # a stopped row republishes the previous file, so a venue this build read from its own match page can be
        # withheld; that is a defect to fix, not a coverage statement
        self.assertEqual(b.field_state(False, 'held_by_stop'), 'missing')

    def test_a_wrong_page_is_missing_because_the_right_page_was_not_found(self):
        self.assertEqual(b.field_state(False, 'source_wrong_match'), 'missing')

    def test_no_reason_at_all_is_missing(self):
        self.assertEqual(b.field_state(False, None), 'missing')
        self.assertEqual(b.field_state(False, 'a sentence the build wrote'), 'missing')


class CoverageNamesTheSourcesItRead(unittest.TestCase):
    def test_the_sources_are_written_only_for_a_field_that_is_not_present(self):
        cov = b.field_coverage(
            {'venue': {'name_latin': 'X'}, 'absent': {'referee': 'probed_empty'}},
            {'venue': [b.source_read('filgoal match page', 'k', 'u', 't', True)],
             'referee': [b.source_read('filgoal match page', 'k', 'u', 't', False)]},
            {'referee': ['ysscores match page']})
        self.assertEqual(cov['venue'], {'state': 'present'})
        self.assertEqual(cov['referee']['state'], 'checked_absent')
        self.assertFalse(cov['referee']['sources'][0]['had'])
        self.assertEqual(cov['referee']['not_read'], ['ysscores match page'])
        self.assertEqual(cov['referee']['reason'], 'probed_empty')

    def test_a_block_with_no_value_and_no_reason_is_missing(self):
        cov = b.field_coverage({'absent': {}}, None, None)
        self.assertEqual(cov['stats'], {'state': 'missing'})

    def test_the_index_form_is_one_word_per_block(self):
        cov = b.field_coverage({'venue': {'name_latin': 'X'}, 'absent': {'referee': 'no_source'}})
        states = b.coverage_states(cov)
        self.assertEqual(states['venue'], 'present')
        self.assertEqual(states['referee'], 'checked_absent')
        # The two blocks this lane added (teams, players) are covered by the same rule, and the two the screen
        # asks for on the club (table_full, team_rating) are in the vocabulary rather than absent from it: a
        # field the index cannot name is a column the screen can only report as zero.
        self.assertEqual(set(states), set(b.COVERAGE_FIELDS))
        self.assertEqual(len(states), 11)

    def test_the_two_club_fields_the_index_had_no_name_for(self):
        """table_full lives under teams and is named in the coverage; team_rating never can be filled and is not.

        Owner 2026-12-11 (parent): its only source is a page the owner excludes, so a field in this list would say
        "this block is part of the picture" about a block that can never exist. The row still says why it is absent.
        """
        self.assertNotIn('team_rating', b.COVERAGE_FIELDS)
        self.assertNotIn('team_rating', b.field_coverage({'absent': {}}))
        self.assertEqual(b.field_coverage({'absent': {}})['table_full']['state'], 'missing')
        self.assertEqual(b.field_coverage({'absent': {'table_full': 'no_standings_for_competition'}})
            ['table_full']['state'], 'checked_absent')
        with_value = b.field_coverage({'teams': {'home': {'table_full': {'points': 30}}}})
        self.assertEqual(with_value['table_full']['state'], 'present')
        # a row that only has the other side's table is still a value on this row
        self.assertEqual(b.field_coverage({'teams': {'away': {'table_full': {'points': 1}}}})
                         ['table_full']['state'], 'present')

    def test_the_club_table_is_ours_and_says_which_table(self):
        """The block is computed from the standings file, carries no read time, and says it is today's table."""
        block = {'competition_ar': 'الدوري الإسباني', 'as_of': '2026-12-11T04:07:51Z',
                 'sides': {'home': {'rank': 2, 'team_ar': 'ريال مدريد', 'played': 12, 'won': 8, 'drawn': 3,
                                    'lost': 1, 'goals_for': 19, 'goals_against': 9, 'points': 27},
                           'away': {'rank': 9, 'team_ar': 'أوساسونا', 'played': 12, 'won': 3, 'drawn': 4,
                                    'lost': 5, 'goals_for': 11, 'goals_against': 18, 'points': 13}}}
        out, why = b.table_full_from_standings(block, None)
        self.assertIsNone(why)
        home = out['home']
        self.assertEqual((home['position'], home['points'], home['played'], home['wins'], home['draws'],
                          home['losses'], home['goals_for'], home['goals_against'], home['goal_difference']),
                         (2, 27, 12, 8, 3, 1, 19, 9, 10))
        self.assertEqual(home['source'], 'competition_standings')
        self.assertTrue(home['derived'])
        self.assertTrue(home['current_table'])
        self.assertEqual(home['as_of'], '2026-12-11T04:07:51Z')
        self.assertNotIn('read_at_utc', home)
        self.assertNotIn('stated_by', home)

    def test_a_table_that_cannot_be_said_names_the_reason(self):
        out, why = b.table_full_from_standings(None, 'no_standings_table_for_competition')
        self.assertEqual(out, {})
        self.assertEqual(why, 'no_standings_for_competition')
        out, why = b.table_full_from_standings(None, 'team_not_in_the_table')
        self.assertEqual(why, 'team_not_in_the_table')

    def test_the_coverage_block_is_not_a_published_value(self):
        # a rebuild compares every published value with the previous file; a meta block counted as a value stops
        # every row on the next cycle (measured: 436 of 436 rows stopped when coverage was not in NESTED_META)
        self.assertIn('coverage', b.NESTED_META)
        self.assertEqual(b.field_values({'coverage': {'venue': {'state': 'present'}},
                                        'venue': {'name_latin': 'X'}}),
                         {'venue.name_latin': 'X'})


class AProvenIdIsAPageToRead(unittest.TestCase):
    """25 fixtures sat on the card with an empty screen behind them. Every one of them
    carried a proven id; the build dropped each row as `unread` before reading anything, because its population
    test counted only pages already read and not the ids that say which page to read."""

    def test_a_proven_365_game_id_is_a_page_to_read(self):
        self.assertTrue(b.proven_id_readable(101655, None))

    def test_a_verified_or_found_fotmob_id_is_a_page_to_read(self):
        self.assertTrue(b.proven_id_readable(None, {'status': 'verified', 'fotmob_id': '6106241'}))
        self.assertTrue(b.proven_id_readable(None, {'status': 'found', 'fotmob_id': '1000022871'}))

    def test_an_id_the_map_did_not_prove_is_not(self):
        self.assertFalse(b.proven_id_readable(None, {'status': 'dead', 'fotmob_id': '4818347'}))
        self.assertFalse(b.proven_id_readable(None, {'status': 'verified', 'fotmob_id': ''}))
        self.assertFalse(b.proven_id_readable(None, {'status': 'verified', 'fotmob_id': 'x6106241'}))
        self.assertFalse(b.proven_id_readable(None, {}))

    def test_no_id_at_all_is_not(self):
        self.assertFalse(b.proven_id_readable(None, None))


class GroundOnlyMatchPageRead(unittest.TestCase):
    """a fixture still to come reads its own page for the ground and the referee. The
    coach is not taken here - for a fixture to come that is the team overview page's answer."""

    def page(self):
        return {'stadium': 'Allianz Arena', 'referee': 'Goga Kikacheishvili',
                'coach_home': 'Julian Nagelsmann', 'coach_away': 'Jindrich Trpisovsky',
                'source_url': 'https://www.fotmob.com/match/6106241',
                'read_at_utc': '2026-12-08T04:15:00Z'}

    def test_the_ground_and_the_referee_are_taken(self):
        doc = {'absent': {}}
        b.fill_from_match_page(doc, self.page(), ground_only=True)
        self.assertEqual(doc['venue']['name_latin'], 'Allianz Arena')
        self.assertEqual(doc['referee']['name_latin'], 'Goga Kikacheishvili')

    def test_the_coach_route_is_not_touched(self):
        doc = {'absent': {}, 'coaches': {'home': {'name_latin': 'Nagelsmann', 'source_kind': 'team_overview'}}}
        b.fill_from_match_page(doc, self.page(), ground_only=True)
        self.assertEqual(doc['coaches'], {'home': {'name_latin': 'Nagelsmann', 'source_kind': 'team_overview'}})
        self.assertNotIn('coaches', doc['absent'])

    def test_a_page_that_carries_no_ground_says_probed_empty_only_for_what_it_owns(self):
        doc = {'absent': {}}
        b.fill_from_match_page(doc, {'source_url': 'https://www.fotmob.com/match/1',
                                     'read_at_utc': '2026-12-08T04:15:00Z'}, ground_only=True)
        self.assertEqual(doc['absent'], {'venue': 'probed_empty', 'referee': 'probed_empty'})
        self.assertNotIn('coaches', doc['absent'])

    def test_the_played_fixture_read_still_takes_the_coach(self):
        doc = {'absent': {}}
        b.fill_from_match_page(doc, self.page())
        self.assertEqual(doc['coaches']['home']['name_latin'], 'Julian Nagelsmann')
        self.assertEqual(doc['coaches']['away']['name_latin'], 'Jindrich Trpisovsky')

    def test_a_page_that_did_not_answer_writes_nothing(self):
        doc = {'absent': {}}
        b.fill_from_match_page(doc, {'error': 'HTTPError: 404'}, ground_only=True)
        self.assertEqual(doc, {'absent': {}})

class NotReadThisCycle(unittest.TestCase):
    """A row that says a page was read for it may not say, on one of its fields, that none was.

    `probed: true` on the row and `not_probed` on the field said
    opposite things about the same fixture, because the reason was rebuilt from this cycle's reads
    alone while the row's fact is carried across cycles. Fails on the build before the change: there
    `absent_reason(False, True)` returned `not_probed` for a probed row.
    """

    def test_a_probed_row_says_the_field_was_not_read_this_cycle(self):
        self.assertEqual(b.absent_reason(False, True, True), 'not_read_this_cycle')

    def test_an_unprobed_row_still_says_not_probed(self):
        self.assertEqual(b.absent_reason(False, True, False), 'not_probed')

    def test_a_fixture_no_source_can_state_still_says_no_source(self):
        self.assertEqual(b.absent_reason(False, False, True), 'no_source')

    def test_a_field_read_now_is_probed_empty(self):
        self.assertEqual(b.absent_reason(True, True, True), 'probed_empty')

    def test_the_reason_has_its_own_state(self):
        # a read that did not happen is not the source answering "no": field_state says so, and the name of this
        # test said the opposite until the two vocabularies became one. 2026-12-12 (parent): it is also not
        # `not_probed` - that word says no page was read for the fixture at all, and this row says one was.
        self.assertIn('not_read_this_cycle', b.READ_ACT_TOKENS)
        self.assertEqual('not_read_this_cycle', b.field_state(False, 'not_read_this_cycle'))
        self.assertNotEqual('checked_absent', b.field_state(False, 'not_read_this_cycle'))


class ProvedIdButUnread(unittest.TestCase):
    """The counter reads 0 on today's data, so the test enters the case rather than waiting for it.

    A count of 0 that nobody can make move is not evidence of
    health. The case is built here by hand - a fixture whose id the resolver proved, and an attempt
    that came back empty - and the counter has to move from 0 to 1.
    """

    KEY = '2026-12-07|16:00|ys:102111|ys:8577'

    def test_the_injected_case_moves_the_counter_from_zero_to_one(self):
        rec = {'match_key': self.KEY}
        g365 = {self.KEY: 102111}          # the resolver proved an int id for this fixture
        counted = []
        self.assertEqual(len(counted), 0)
        if b.id_proved_but_unread(rec, g365, {}, self.KEY, None):
            counted.append(self.KEY)
        self.assertEqual(len(counted), 1, 'a proved id with no read must reach the counter')

    def test_a_read_that_came_back_is_not_counted(self):
        rec = {'match_key': self.KEY}
        g365 = {self.KEY: 102111}
        self.assertFalse(b.id_proved_but_unread(rec, g365, {}, self.KEY, {'page': 'read'}))

    def test_a_fixture_with_no_proved_id_is_not_counted(self):
        rec = {'match_key': self.KEY}
        self.assertFalse(b.id_proved_but_unread(rec, {}, {}, self.KEY, None))

    def test_a_proved_fotmob_id_counts_the_same_way(self):
        rec = {'match_key': self.KEY}
        fotmob = {self.KEY: {'status': 'verified', 'fotmob_id': '987654'}}
        self.assertTrue(b.id_proved_but_unread(rec, {}, fotmob, self.KEY, None))

    def test_the_line_prints_at_zero(self):
        buf = io.StringIO()
        b.report_id_proved_unread([], 465, out=buf)
        self.assertEqual(buf.getvalue().strip(), 'proved id but unread: 0 of 465 unread')

    def test_the_line_names_the_key_when_there_is_one(self):
        buf = io.StringIO()
        b.report_id_proved_unread([self.KEY], 465, out=buf)
        self.assertEqual(buf.getvalue().strip(),
                         'proved id but unread: 1 of 465 unread (%s)' % self.KEY)

class ProbedRowCannotSayUnread(unittest.TestCase):
    """A row that says a page was read for it may not say, on any field, that none was.

    The contradiction came from three paths - the field loop,
    `h2h_absent_reason`, and a reason carried from the previous index on a row this cycle did not
    read. The landed chain carries 223 such cells; the h2h path alone is 149 of them.
    """

    def test_the_h2h_path_says_not_read_this_cycle_on_a_probed_row(self):
        self.assertEqual(b.h2h_absent_reason(False, True, False, True), 'not_read_this_cycle')
        # A fixture with no FotMob id has no page to read: the queue did not skip a readable page, there was none.
        # Measured 2026-12-11 on the served index: 133 of the 139 h2h cells labelled not_read / not_probed /
        # not_read_this_cycle belong to a fixture with no id (312 of 1,063 rows carry one).
        self.assertEqual(b.h2h_absent_reason(False, True, False, False, has_source_id=False), 'no_source_id')
        self.assertEqual(b.h2h_absent_reason(False, True, False, True, has_source_id=False), 'no_source_id')
        # a page that was read this cycle still answers for itself, whatever the id map says now
        self.assertEqual(b.h2h_absent_reason(True, True, False, False, has_source_id=False), 'probed_empty')
        # and a fixture that has an id keeps the queue words, because there the words are true
        self.assertEqual(b.h2h_absent_reason(False, True, False, False, has_source_id=True), 'not_probed')

    def test_the_h2h_path_still_says_not_probed_on_an_unprobed_row(self):
        self.assertEqual(b.h2h_absent_reason(False, True, False, False), 'not_probed')

    def test_the_h2h_path_keeps_no_source_and_probed_empty(self):
        self.assertEqual(b.h2h_absent_reason(False, False, False, True), 'no_source')
        self.assertEqual(b.h2h_absent_reason(True, True, False, True), 'probed_empty')

    def test_a_carried_not_probed_is_reclassified_on_a_probed_row(self):
        doc = {'absent': {'venue': 'not_probed', 'venue.city': 'not_probed',
                          'referee': 'probed_empty'}}
        self.assertEqual(b.reconcile_probed_reasons(doc, True), 2)
        self.assertEqual(doc['absent'], {'venue': 'not_read_this_cycle',
                                         'venue.city': 'not_read_this_cycle',
                                         'referee': 'probed_empty'})

    def test_an_unprobed_row_is_left_alone(self):
        doc = {'absent': {'venue': 'not_probed'}}
        self.assertEqual(b.reconcile_probed_reasons(doc, False), 0)
        self.assertEqual(doc['absent'], {'venue': 'not_probed'})

class ABuildStampIsNotAField(unittest.TestCase):
    """A stamp this build writes is not a field a page states, and the stop rule may not treat it as one.

    466 of 471 rows were stopped for `written_at` when the previous index came
    from another lineage. A stop signal with 466 false alarms buries the one that is real.
    """

    def test_the_metadata_list_is_explicit(self):
        self.assertIn('written_at', b.BUILD_METADATA)
        self.assertIn('generated_utc', b.BUILD_METADATA)
        self.assertNotIn('venue', b.BUILD_METADATA)

    def test_a_lost_stamp_does_not_stop_the_row(self):
        doc = {'absent': {'written_at': 'the sources read this cycle do not state written_at at all'}}
        prev_row = {'has': {'written_at': True}}
        stopped, allowed = b.note_dropped(doc, prev_row)
        self.assertEqual((stopped, allowed), ([], []))

    def test_a_lost_field_still_stops_the_row(self):
        doc = {'absent': {'venue': 'not_probed'}}
        prev_row = {'has': {'venue': True}}
        stopped, _allowed = b.note_dropped(doc, prev_row)
        self.assertEqual(stopped, ['venue'])

    def test_a_stamp_never_reaches_a_stopped_row(self):
        prev_row = {'has': {'venue': True, 'written_at': True}, 'venue': {'name_latin': 'X'}}
        row = b.stopped_row(prev_row, {'fields': ['written_at', 'venue']}, {}, None, None)
        self.assertEqual((row.get('stopped') or {}).get('fields'), ['venue'])

class AStopThatNamesNoFieldIsNotAStop(unittest.TestCase):
    """the served file carried 468 stop blocks, 414 of them with an empty field
    list, and grew 557,298 -> 947,492 bytes with the same 476 rows. The block goes with its last field.
    """

    def test_a_stop_left_with_no_field_publishes_no_stop(self):
        row = b.stopped_row({'has': {'written_at': True}}, {'fields': ['written_at']}, {}, {}, None)
        self.assertNotIn('stopped', row)

    def test_a_real_field_still_publishes_its_stop(self):
        row = b.stopped_row({'has': {'venue': True}}, {'fields': ['written_at', 'venue']}, {}, {}, None)
        self.assertEqual((row.get('stopped') or {}).get('fields'), ['venue'])

class ABuildStampIsNotAReasonEither(unittest.TestCase):
    """the stamp filter cleaned `stopped.fields` and left the same stamp in the
    row's `absent` map on ~172 rows. A stamp is not a field, so it is not a reason a field is missing.
    """

    def test_the_helper_knows_a_stamp(self):
        self.assertTrue(b.is_a_build_stamp('written_at'))
        self.assertTrue(b.is_a_build_stamp('generated_utc'))
        self.assertFalse(b.is_a_build_stamp('venue.capacity'))
        self.assertFalse(b.is_a_build_stamp('referee'))

class AStampIsNotInTheMatchDocumentEither(unittest.TestCase):
    """the index said the row was clean and the match document it points at still
    named `written_at` in `stopped.fields` on 467 of 467 documents. The contradiction was moved, not fixed.
    """

    def test_the_document_is_cleaned(self):
        doc = {'stopped': {'fields': ['written_at', 'venue'], 'reasons': {'written_at': 'x', 'venue': 'y'}},
               'absent': {'written_at': 'z', 'venue': 'q'}}
        b.strip_build_stamps(doc)
        self.assertEqual(doc['stopped']['fields'], ['venue'])
        self.assertNotIn('written_at', doc['stopped']['reasons'])
        self.assertNotIn('written_at', doc['absent'])

    def test_a_stop_that_only_named_a_stamp_goes_with_it(self):
        doc = {'stopped': {'fields': ['written_at']}, 'absent': {}}
        b.strip_build_stamps(doc)
        self.assertNotIn('stopped', doc)

    def test_the_written_match_files_name_no_stamp(self):
        import glob
        import json
        import os
        import time
        index = 'match_details/index.json'
        # Only documents a build in this run wrote. A fresh checkout carries the last commit's files, and their
        # mtimes are the checkout time, so the index's own `updated_at` is what says whether a build ran here.
        if not os.path.exists(index):
            self.skipTest('no index in this tree')
        stamp = str(json.load(open(index, encoding='utf-8')).get('updated_at') or '')
        try:
            built = time.mktime(time.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S')) - time.timezone
        except ValueError:
            self.skipTest('index carries no readable updated_at')
        # The window was 300 seconds while the line said half an hour, so a five-minute
        # old index was skipped under a message that read as if the check had run. A skip that says nothing about how
        # old the index is cannot be told from a pass, so the threshold is the half hour the message names and the
        # age is printed in seconds.
        age = time.time() - built
        if age > 1800:
            self.skipTest('no build in this tree in the last half hour (index says %s, %ds old)' % (stamp, int(age)))
        files = [p for p in glob.glob('match_details/*.json') if not p.endswith('index.json')]
        bad = [p for p in files
               if 'written_at' in (((json.load(open(p, encoding='utf-8')).get('stopped') or {}).get('fields')) or [])]
        self.assertEqual(bad[:3], [], '%d of %d match documents still name a build stamp' % (len(bad), len(files)))


class ABlockRemovedForWantOfAWitnessMayNotComeBackWithoutOne(unittest.TestCase):
    """ten rows whose goals were removed as `removed_unwitnessed` came back on the
    next cycle carrying a goals block whose every row had `source_urls: []`, and the reason went with it.
    """

    def test_an_unsourced_block_does_not_restore_the_field(self):
        prev_row = {'absent': {'goals': 'removed_unwitnessed'}}
        doc = {'goals': [{'minute': 4, 'source_urls': []}], 'absent': {}}
        refused = b.refuse_unwitnessed_return(doc, prev_row, {})
        self.assertIn('goals', refused)
        self.assertNotIn('goals', doc)
        self.assertEqual(doc['absent']['goals'], 'removed_unwitnessed')

    def test_a_block_that_names_a_page_restores_it(self):
        prev_row = {'absent': {'goals': 'removed_unwitnessed'}}
        doc = {'goals': [{'minute': 4, 'source_urls': ['https://example.test/match/1']}], 'absent': {}}
        self.assertEqual(b.refuse_unwitnessed_return(doc, prev_row, {}), {})
        self.assertIn('goals', doc)
        self.assertNotIn('goals', doc['absent'])

    def test_a_block_the_previous_document_already_carried_is_not_a_return(self):
        prev_row = {'absent': {'goals': 'removed_unwitnessed'}}
        prev_doc = {'goals': [{'minute': 4, 'source_urls': []}]}
        doc = {'goals': [{'minute': 4, 'source_urls': []}], 'absent': {}}
        self.assertEqual(b.refuse_unwitnessed_return(doc, prev_row, prev_doc), {})
        self.assertIn('goals', doc)

    def test_a_row_with_no_unwitnessed_reason_is_left_alone(self):
        doc = {'goals': [{'minute': 4, 'source_urls': []}], 'absent': {'goals': 'probed_empty'}}
        self.assertEqual(b.refuse_unwitnessed_return(doc, {'absent': {}}, {}), {})
        self.assertIn('goals', doc)

    def test_goals_is_the_block_that_could_publish_without_a_page(self):
        self.assertFalse(b.block_witness([{'minute': 4, 'source_urls': []}]))
        self.assertTrue(b.block_witness({'provenance': {'name_latin': {'source_url': 'https://x.test/1'}}}))
        self.assertTrue(b.block_witness({'rows': [{'sources': [{'url': 'https://x.test/1'}]}]}))


class AStopNamesAFieldOrItDoesNotStand(unittest.TestCase):
    """`stats_corrected_on_stopped_row` is a flag this build writes about its own
    work, and it was published inside `stopped.fields` as though a source had failed to state it.
    """

    def test_a_build_flag_is_not_a_field_name(self):
        prev = {'stats_corrected_on_stopped_row': True, 'venue': {'city': 'Cairo'}}
        doc = {'stopped': {'fields': ['stats_corrected_on_stopped_row', 'venue.city'],
                           'reasons': {'stats_corrected_on_stopped_row': 'x', 'venue.city': 'y'}},
               'absent': {'stats_corrected_on_stopped_row': 'z'}}
        bad = b.reject_non_field_names(doc, prev)
        self.assertEqual(bad, ['stats_corrected_on_stopped_row'])
        self.assertEqual(doc['stopped']['fields'], ['venue.city'])
        self.assertNotIn('stats_corrected_on_stopped_row', doc['stopped']['reasons'])
        self.assertNotIn('stats_corrected_on_stopped_row', doc['absent'])

    def test_a_stop_that_names_only_a_flag_goes_with_it(self):
        doc = {'stopped': {'fields': ['stats_corrected_on_stopped_row']}}
        b.reject_non_field_names(doc, {'stats_corrected_on_stopped_row': True})
        self.assertNotIn('stopped', doc)
        self.assertEqual(doc['rejected_stop_names'], ['stats_corrected_on_stopped_row'])

    def test_no_previous_document_rejects_nothing(self):
        doc = {'stopped': {'fields': ['venue']}}
        self.assertEqual(b.reject_non_field_names(doc, None), [])
        self.assertEqual(doc['stopped']['fields'], ['venue'])

    def test_a_name_that_resolves_to_nothing_is_rejected(self):
        self.assertFalse(b.field_path_resolves({'venue': {'city': 'Cairo'}}, 'venue.capacity'))
        self.assertTrue(b.field_path_resolves({'venue': {'city': 'Cairo'}}, 'venue.city'))
        self.assertFalse(b.field_path_resolves({'stats': {'rows': []}}, 'stats.rows.0'))

    def test_a_flag_never_enters_the_stop_list_from_the_nested_walk(self):
        prev = {'stats_corrected_on_stopped_row': True, 'venue': {'city': 'Cairo'}}
        doc = {'venue': {'city': 'Cairo'}}
        self.assertEqual(b.note_nested(doc, prev, allow=(), reads=['x']), [])


class AStoppedDocumentSaysItIsStopped(unittest.TestCase):
    """on `2026-12-02|20:15|ys:10261|ys:10260` the index carried a stop block
    naming three fields and the document it points at carried `stopped: null` and a shorter `absent` map.
    """

    def test_the_corrected_document_carries_the_stop_and_the_absences(self):
        kept = {'stopped': {'fields': ['round'], 'reasons': {'round': 'x'}},
                'absent': {'round': 'probed_empty', 'venue.city': 'probed_empty'}}
        fixed = {'stats': {'rows': []}}
        b.keep_stop_on_corrected_doc(fixed, kept)
        self.assertEqual(fixed['stopped'], kept['stopped'])
        self.assertEqual(fixed['absent'], kept['absent'])

    def test_a_row_that_is_not_stopped_changes_nothing(self):
        fixed = {'stats': {}}
        b.keep_stop_on_corrected_doc(fixed, {'absent': {}})
        self.assertEqual(fixed, {'stats': {}})


class FormSaysWhichOfThreeStatesItIsIn(unittest.TestCase):
    """`no_source` carried three different states - no team id at all, an id with
    no team page fetched, and a page read that carries no form - so the real gap (12 fixtures) could not be counted
    apart from the structural one (219 fixtures whose teams have no id).
    """

    def test_no_team_id_at_all(self):
        self.assertEqual(b.form_absent_reason('', '', {}), 'no_fotmob_team_id')

    def test_an_id_with_no_team_page(self):
        self.assertEqual(b.form_absent_reason('103017', '', {}), 'no_team_page')

    def test_a_team_page_that_was_read_and_carries_no_form(self):
        blocks = {'103017': {'name_latin': 'Petrojet-Suez'}}
        self.assertEqual(b.form_absent_reason('103017', '316504', blocks), 'team_page_without_form')

    def test_one_side_with_a_page_is_enough_to_say_the_page_was_read(self):
        blocks = {'316504': {'name_latin': 'Abo Qir Semad'}}
        self.assertEqual(b.form_absent_reason('103017', '316504', blocks), 'team_page_without_form')

    def test_the_three_states_count_as_checked_absence_not_as_missing(self):
        for tok in ('no_fotmob_team_id', 'no_team_page', 'team_page_without_form'):
            self.assertIn(tok, b.SOURCE_ANSWER_TOKENS)
            self.assertEqual(b.field_state(False, tok), 'checked_absent')


class ADroppedListNamesNoBuildStamp(unittest.TestCase):
    """the gate counted 255 rows whose `dropped.fields` still named `written_at`
    and reported each as "no state recorded" - a field the previous build published and the row cannot account for.
    The stamp had been taken out of `stopped.fields` and `absent` and left in the third list of field names.
    """

    def test_the_dropped_list_is_cleaned_too(self):
        doc = {'dropped': {'fields': ['written_at', 'h2h'], 'reason': 'x'}, 'absent': {}}
        b.strip_build_stamps(doc)
        self.assertEqual(doc['dropped']['fields'], ['h2h'])

    def test_a_dropped_list_that_only_named_stamps_goes_with_them(self):
        doc = {'dropped': {'fields': ['written_at'], 'reason': 'x'}, 'absent': {}}
        b.strip_build_stamps(doc)
        self.assertNotIn('dropped', doc)


class AMissingReasonCannotStandBesideTheValue(unittest.TestCase):
    """a document on the server may not say two things about itself. The pass that
    removed a missing-reason from a field carrying a value read only the eight top-level block names, so
    `referee.name_latin` kept both halves: 174 documents on the 09:10 file, 21 of them inside the live window.
    """

    def test_a_nested_path_loses_its_reason_and_the_removal_is_recorded(self):
        doc = {'referee': {'name_latin': 'Mahmoud Nagy'},
               'absent': {'referee.name_latin': 'the sources read this cycle do not state it'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertNotIn('referee.name_latin', doc['absent'])
        self.assertIn('referee.name_latin', doc['absent_dropped'])

    def test_a_path_with_no_value_keeps_its_reason(self):
        doc = {'referee': {'name_latin': None}, 'absent': {'referee.name_latin': 'not stated'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertIn('referee.name_latin', doc['absent'])

    def test_an_empty_list_is_not_a_value(self):
        doc = {'goals': [], 'absent': {'goals': 'not stated'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertIn('goals', doc['absent'])

    def test_the_held_first_read_and_the_removal_records_are_left_alone(self):
        doc = {'first_read': {'why': 'x'}, 'absent_dropped': {'goals': 'removed_unwitnessed'},
               'absent': {'first_read.why': 'the sources do not state it',
                          'absent_dropped.goals': 'the sources do not state absent_dropped'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertEqual(sorted(doc['absent']), ['absent_dropped.goals', 'first_read.why'])


class TheRefereeNameGoesIntoTheFieldItsScriptBelongs(unittest.TestCase):
    """365 answers in the language of the request. For a fixture near kickoff it
    states the referee in Arabic under `officials`, and the builder put that text into `name_latin` whatever
    script it was in, beside the fixed sentence "the source gives the referee in Latin script only".
    """

    def _doc(self):
        return {'home_ar': 'طلائع الجيش', 'away_ar': 'وادي دجلة', 'absent': {}}

    def _game(self, name):
        return {'_read_at_utc': '2026-12-08T06:33:24Z',
                'game': {'homeCompetitor': {'name': 'طلائع الجيش'},
                         'awayCompetitor': {'name': 'وادي دجلة'},
                         'officials': [{'name': name}]}}

    def test_an_arabic_name_is_name_ar_and_name_latin_stays_empty(self):
        # A copy of the Arabic text under `name_latin` is a value claiming a script it is not written in, which
        # the screen then draws in a Latin slot. The Arabic field states the name and the Latin field says why it
        # is empty; no Latin spelling is invented.
        doc = self._doc()
        b.fill_from_365(doc, self._game('محمود ناجي'), 4804767)
        r = doc['referee']
        self.assertEqual(r['name_ar'], 'محمود ناجي')
        self.assertEqual(r['name_ar_source'], 'source')
        self.assertIsNone(r['name_latin'])
        self.assertNotIn('name_latin_script', r)
        self.assertNotIn('referee.name_ar', doc['absent'])
        self.assertIn('referee.name_latin', doc['absent'])

    def test_a_latin_name_is_name_latin_and_the_sentence_says_so(self):
        doc = self._doc()
        b.fill_from_365(doc, self._game('Michael Oliver'), 1)
        r = doc['referee']
        self.assertEqual(r['name_latin'], 'Michael Oliver')
        self.assertIsNone(r['name_ar'])
        self.assertIn('Latin script only', doc['absent']['referee.name_ar'])

    def test_an_arabic_name_does_not_overwrite_a_latin_one(self):
        doc = self._doc()
        doc['referee'] = {'name_latin': 'Mahmoud Nagy', 'name_ar': None, 'name_ar_source': 'missing'}
        b.fill_from_365(doc, self._game('محمود ناجي'), 4804767)
        r = doc['referee']
        self.assertEqual(r['name_latin'], 'Mahmoud Nagy')
        self.assertEqual(r['name_ar'], 'محمود ناجي')


class OneComputationForCoverage(unittest.TestCase):
    """The index and the document answer the same question about a field, so they answer it in one place.

    The index row computed its coverage states with its own copy of the loop, and the
    copy a test could reach - field_coverage, on the document - was not the one the index published from. The
    extraction is behaviour-identical for both callers: measured on the served index, 477 of 477 rows publish the
    same states the new path produces. What is NOT unified is the absent map the two callers read: the index
    reclassifies the reasons it carries, so on 12 of those 477 rows the document and the index publish different
    states for the same field (4 of them a `no_source` overwritten by a sentence that is not a known state, which
    turns checked_absent into missing; 8 where the document carries no coverage block at all). That is a separate
    defect, recorded rather than hidden by a merge.
    """

    def test_the_document_form_is_the_has_form(self):
        doc = {'venue': {'name_latin': 'X'}, 'absent': {'referee': 'no_source', 'coaches': 'not_probed'}}
        self.assertEqual(b.field_coverage(doc), b.coverage_from_has(doc, doc['absent']))

    def test_the_index_form_reproduces_the_rule_it_replaced(self):
        everything = {f: True for f in b.COVERAGE_FIELDS}
        for has, absent in (({'venue': True, 'referee': False}, {'referee': 'no_source'}),
                            ({}, {'round': 'the previous build published this field and this cycle read no '
                                            'source that states it'}),
                            (everything, None),
                            (None, None)):
            expected = {f: b.field_state(bool((has or {}).get(f)), (absent or {}).get(f))
                        for f in b.COVERAGE_FIELDS}
            self.assertEqual(b.coverage_states(b.coverage_from_has(has, absent)), expected)

    def test_an_absent_map_that_is_not_a_map_reads_as_missing_and_does_not_crash(self):
        states = b.coverage_states(b.coverage_from_has({'venue': 'X'}, ['nonsense']))
        self.assertEqual(states['venue'], 'present')
        self.assertEqual(states['referee'], 'missing')

class AGhostRowIsNamedBeforeItIsTouched(unittest.TestCase):
    """the index published ريال أفيلا x ريال مدريد on 2026-12-15 while the centre
    keys the same two teams on 2026-12-17. A wrong date on the screen for the user's own team is worse than the
    match not being there, so a carried row whose pair the centre has on another date is removed; a carried row
    whose pair the centre has nowhere is kept and marked, because a real match is not deleted for a short centre.
    """

    def _row(self, date, home='ريال أفيلا', away='ريال مدريد'):
        return {'home_ar': home, 'away_ar': away, 'date': date, 'kickoff_utc': date + 'T17:00:00Z',
                'has': {'venue': True}}

    def test_a_carried_row_the_centre_keys_on_another_date_is_removed_and_named(self):
        index_rows = {'2026-12-15|17:00|ys:1|ys:2': self._row('2026-12-15')}
        centre = [{'home_ar': 'ريال أفيلا', 'away_ar': 'ريال مدريد', 'date': '2026-12-17'}]
        dropped, missing = b.settle_ghosts(centre, index_rows, ['2026-12-15|17:00|ys:1|ys:2'])
        self.assertNotIn('2026-12-15|17:00|ys:1|ys:2', index_rows)
        self.assertEqual(dropped['2026-12-15|17:00|ys:1|ys:2']['centre_dates'], ['2026-12-17'])
        self.assertEqual(missing, {})

    def test_a_carried_row_the_centre_does_not_carry_at_all_is_kept_and_marked(self):
        index_rows = {'2027-01-17|14:00|ys:9|ys:8': self._row('2027-01-17', 'ملقا', 'ريال مدريد')}
        dropped, missing = b.settle_ghosts([], index_rows, ['2027-01-17|14:00|ys:9|ys:8'])
        self.assertIn('2027-01-17|14:00|ys:9|ys:8', index_rows)
        self.assertIn('centre_missing', index_rows['2027-01-17|14:00|ys:9|ys:8'])
        self.assertEqual(dropped, {})

    def test_a_carried_row_on_its_own_date_is_left_alone(self):
        index_rows = {'2026-12-17|20:00|ys:1|ys:2': self._row('2026-12-17')}
        centre = [{'home_ar': 'ريال أفيلا', 'away_ar': 'ريال مدريد', 'date': '2026-12-17'}]
        dropped, missing = b.settle_ghosts(centre, index_rows, ['2026-12-17|20:00|ys:1|ys:2'])
        self.assertEqual((dropped, missing), ({}, {}))
        self.assertNotIn('centre_missing', index_rows['2026-12-17|20:00|ys:1|ys:2'])


    def test_a_carried_row_on_the_same_date_at_another_kickoff_is_removed_and_named(self):
        """ريال مدريد x خيتافي sat in the served index twice on 2027-01-03, at
        14:00 and at 15:15, while the centre keys the pair once. Both rows share a date, so a date rule cannot
        see it; the pair is matched by team id and the carried key that is not the centre's key leaves."""
        index_rows = {'2027-01-03|14:00|ys:8633|ys:8305': self._row('2027-01-03', 'ريال مدريد', 'خيتافي')}
        centre = [{'home_team_id': 8633, 'away_team_id': 8305, 'home_ar': 'ريال مدريد',
                   'away_ar': 'خيتافي', 'date': '2027-01-03',
                   'match_key': '2027-01-03|15:15|ys:8633|ys:8305'}]
        dropped, missing = b.settle_ghosts(centre, index_rows, ['2027-01-03|14:00|ys:8633|ys:8305'])
        self.assertNotIn('2027-01-03|14:00|ys:8633|ys:8305', index_rows)
        self.assertEqual(dropped['2027-01-03|14:00|ys:8633|ys:8305']['centre_keys'],
                         ['2027-01-03|15:15|ys:8633|ys:8305'])
        self.assertEqual(missing, {})

    def test_a_carried_row_whose_club_is_spelled_another_way_is_matched_by_id(self):
        """the carried row spells the club منتخب السويس بتروجت and the centre
        spells it السويس بتروجيت, so the two rows never met by name and the same fixture stood on two dates.
        A club's display name is not an identity; the two team ids are."""
        index_rows = {'2026-12-09|15:00|ys:103017|ys:517894': self._row('2026-12-09', 'منتخب السويس بتروجت',
                                                                      'بيراميدز')}
        centre = [{'home_team_id': 103017, 'away_team_id': 517894, 'home_ar': 'السويس بتروجيت',
                   'away_ar': 'بيراميدز', 'date': '2026-12-10',
                   'match_key': '2026-12-10|15:00|ys:103017|ys:517894'}]
        dropped, missing = b.settle_ghosts(centre, index_rows, ['2026-12-09|15:00|ys:103017|ys:517894'])
        self.assertNotIn('2026-12-09|15:00|ys:103017|ys:517894', index_rows)
        self.assertIn('2026-12-09|15:00|ys:103017|ys:517894', dropped)
        self.assertEqual(missing, {})


class TheKeyMovesAndTheReadStays(unittest.TestCase):
    """زد x السويس بتروجيت stood in the served index under `2026-12-14|18:00|ys:585662|ys:103017` while the
    centre keys those two teams at 15:00, and the row's file pointer named a 15:00 file that was never written.
    A row the centre keys elsewhere moves to the centre key: the read it was published with is kept, the old key
    is written beside it as `rekeyed_from`, and the kickoff follows the key. A fix never erases the original.
    """

    def _row(self, key, home='زد', away='السويس بتروجيت'):
        date = key.split('|')[0]
        return {'home_ar': home, 'away_ar': away, 'date': date, 'kickoff_utc': date + 'T18:00:00Z',
                'file': 'match_details/' + b.slug(key) + '.json', 'has': {'venue': True}}

    def _centre(self, key, home='زد', away='السويس بتروجيت'):
        return {'home_team_id': int(key.split('ys:')[1].split('|')[0]),
                'away_team_id': int(key.split('ys:')[2]), 'home_ar': home, 'away_ar': away,
                'date': key.split('|')[0], 'match_key': key}

    def test_a_row_the_centre_keys_elsewhere_moves_to_that_key(self):
        old = '2026-12-14|18:00|ys:585662|ys:103017'
        new_key = '2026-12-14|15:00|ys:585662|ys:103017'
        index_rows = {old: self._row(old)}
        moved, blocked = b.move_to_centre_keys(index_rows, {}, [self._centre(new_key)])
        self.assertNotIn(old, index_rows)
        self.assertIn(new_key, index_rows)
        self.assertEqual(index_rows[new_key]['rekeyed_from'], [old])
        self.assertEqual(moved[old]['moved_to'], new_key)
        self.assertEqual(blocked, {})

    def test_the_kickoff_follows_the_key_it_moved_to(self):
        old = '2026-12-14|18:00|ys:585662|ys:103017'
        new_key = '2026-12-14|15:00|ys:585662|ys:103017'
        index_rows = {old: self._row(old)}
        b.move_to_centre_keys(index_rows, {}, [self._centre(new_key)])
        self.assertEqual(index_rows[new_key]['kickoff_utc'], '2026-12-14T15:00:00Z')
        self.assertEqual(index_rows[new_key]['date'], '2026-12-14')

    def test_the_read_the_row_was_published_with_is_kept(self):
        old = '2026-12-14|18:00|ys:585662|ys:103017'
        new_key = '2026-12-14|15:00|ys:585662|ys:103017'
        index_rows = {old: self._row(old)}
        docs = {old: {'match_key': old, 'venue': {'name_ar': 'استاد السويس'}, 'goals': [{'minute': 41}]}}
        b.move_to_centre_keys(index_rows, docs, [self._centre(new_key)])
        self.assertNotIn(old, docs)
        self.assertEqual(docs[new_key]['venue'], {'name_ar': 'استاد السويس'})
        self.assertEqual(docs[new_key]['goals'], [{'minute': 41}])
        self.assertEqual(docs[new_key]['rekeyed_from'], [old])
        self.assertEqual(docs[new_key]['kickoff_utc'], '2026-12-14T15:00:00Z')

    def test_the_file_pointer_names_the_file_the_key_names(self):
        old = '2026-12-14|18:00|ys:585662|ys:103017'
        new_key = '2026-12-14|15:00|ys:585662|ys:103017'
        index_rows = {old: self._row(old)}
        index_rows[old]['file'] = 'match_details/2026_12_14_15_00_ys_585662_ys_103017.json'
        b.move_to_centre_keys(index_rows, {}, [self._centre(new_key)])
        self.assertEqual(index_rows[new_key]['file'], 'match_details/' + b.slug(new_key) + '.json')

    def test_a_pair_the_centre_keys_twice_is_not_moved(self):
        old = '2027-01-03|14:00|ys:8633|ys:8305'
        index_rows = {old: self._row(old, 'ريال مدريد', 'خيتافي')}
        centre = [self._centre('2027-01-03|15:15|ys:8633|ys:8305', 'ريال مدريد', 'خيتافي'),
                  self._centre('2027-01-03|20:00|ys:8633|ys:8305', 'ريال مدريد', 'خيتافي')]
        moved, blocked = b.move_to_centre_keys(index_rows, {}, centre)
        self.assertEqual(moved, {})
        self.assertIn(old, index_rows)
        self.assertEqual(len(blocked[old]['centre_keys']), 2)

    def test_a_key_the_index_already_carries_is_not_overwritten(self):
        old = '2026-12-14|18:00|ys:585662|ys:103017'
        new_key = '2026-12-14|15:00|ys:585662|ys:103017'
        index_rows = {old: self._row(old), new_key: self._row(new_key)}
        moved, blocked = b.move_to_centre_keys(index_rows, {}, [self._centre(new_key)])
        self.assertEqual(moved, {})
        self.assertIn(old, index_rows)
        self.assertEqual(blocked[old]['centre_key'], new_key)

    def test_a_row_already_on_the_centre_key_is_left_alone(self):
        key = '2026-12-14|15:00|ys:585662|ys:103017'
        index_rows = {key: self._row(key)}
        moved, blocked = b.move_to_centre_keys(index_rows, {}, [self._centre(key)])
        self.assertEqual((moved, blocked), ({}, {}))
        self.assertNotIn('rekeyed_from', index_rows[key])

    def test_a_centre_row_with_no_key_is_not_a_place_to_move_to(self):
        """a centre row that states the two teams and no key names no key to move to, so the row is left for the
        ghost settlement and its own written rule rather than moved somewhere invented."""
        old = '2026-12-15|17:00|ys:1|ys:2'
        index_rows = {old: self._row(old, 'ريال أفيلا', 'ريال مدريد')}
        centre = [{'home_team_id': 1, 'away_team_id': 2, 'home_ar': 'ريال أفيلا',
                   'away_ar': 'ريال مدريد', 'date': '2026-12-17'}]
        moved, blocked = b.move_to_centre_keys(index_rows, {}, centre)
        self.assertEqual((moved, blocked), ({}, {}))
        self.assertIn(old, index_rows)


class AGoalWithNoPageIsMarkedNotRemoved(unittest.TestCase):
    """a goal with no witness is better than no goal, because the goal is what
    the screen is for. The block stays and the row says it is unwitnessed.
    """

    def test_a_block_whose_rows_name_no_page_is_marked(self):
        doc = {'goals': [{'minute': 21, 'team': 'home', 'source_urls': []}]}
        self.assertEqual(b.mark_unwitnessed_goals(doc), 'none')
        self.assertEqual(doc['goals_witness']['state'], 'none')

    def test_a_block_that_names_a_page_is_not_marked(self):
        doc = {'goals': [{'minute': 21, 'source_urls': ['https://example.test/match/1']}]}
        self.assertIsNone(b.mark_unwitnessed_goals(doc))
        self.assertNotIn('goals_witness', doc)

    def test_a_row_that_loses_its_goals_loses_the_mark_too(self):
        doc = {'goals_witness': {'state': 'none'}}
        self.assertIsNone(b.mark_unwitnessed_goals(doc))
        self.assertNotIn('goals_witness', doc)


class ARemovalRecordIsNotAValue(unittest.TestCase):
    """`absent_dropped` says a field was removed and why. Read as a value it made
    the next build write a reason for its loss at a path that was never a field, which is how the index came to
    carry `absent["absent_dropped.referee.name_latin"]` while the document carried the same fact as
    `absent_dropped: {referee.name_latin: reason}`.
    """

    def test_the_record_is_not_a_published_value(self):
        values = b.field_values({'absent_dropped': {'referee.name_latin': 'x'}, 'referee': {'name_latin': 'y'}})
        self.assertNotIn('absent_dropped.referee.name_latin', values)
        self.assertIn('referee.name_latin', values)

    def test_a_vanished_record_is_not_a_lost_field(self):
        doc = {'absent': {}}
        b.note_nested(doc, {'absent_dropped': {'goals': 'removed_unwitnessed'}})
        self.assertEqual(doc['absent'], {})


class AFieldThatReportsCoverageReportsWhy(unittest.TestCase):
    """only venue, referee and stats summed their reasons, so 142 rows said
    `missing` for round, coaches, form, h2h, goals, teams and players with nothing under
    `coverage_missing_reasons`. A `missing` count with no reason is a defect of ours, not missing data, so every
    field that reports a coverage state reports why, and a row with no reason at all says so.
    """

    def test_every_field_with_a_missing_row_names_its_reason(self):
        rows = {
            'a|1|ys:1|ys:2': {'coverage': {'round': 'missing', 'teams': 'missing', 'venue': 'present'},
                              'absent': {'round': 'not_probed', 'teams': 'no_source'}},
            'b|1|ys:3|ys:4': {'coverage': {'round': 'missing', 'players': 'missing', 'venue': 'missing'},
                              'absent': {}},
        }
        cov_reasons, cov_missing = b.coverage_reason_maps(rows, {'venue': {'present': 1}})
        self.assertEqual(cov_missing['round'], {'not_probed': 1, 'no written reason': 1})
        self.assertEqual(cov_missing['teams'], {'no_source': 1, 'no written reason': 1})
        self.assertEqual(cov_missing['players'], {'no written reason': 2})
        self.assertEqual(cov_missing['venue'], {'no written reason': 1})
        for field, reasons in cov_missing.items():
            if reasons:
                self.assertTrue(all(isinstance(k, str) and k for k in reasons), field)

    def test_a_checked_absent_row_keeps_its_own_reason(self):
        rows = {'a|1|ys:1|ys:2': {'coverage': {'referee': 'checked_absent'}, 'absent': {'referee': 'probed_empty'}}}
        cov_reasons, cov_missing = b.coverage_reason_maps(rows, {})
        self.assertEqual(cov_reasons['referee'], {'probed_empty': 1})
        self.assertEqual(cov_missing['referee'], {})


class AFixtureWithNoPageSaysWhichKindOfFixtureItIs(unittest.TestCase):
    """`not_indexed` named all 136 with one sentence. The five finished ones are
    the real defect - a played match the user can open nothing for - so each class states its own reason instead
    of borrowing the sentence written for a fixture nobody has read yet.
    """

    def test_each_class_of_omission_states_its_own_reason(self):
        centre = [{'match_key': '2026-12-08|11:00|ys:1|ys:2', 'status': 'finished'},
                  {'match_key': 'postponed|ys:3|ys:4', 'status': 'postponed'},
                  {'match_key': '2026-12-09|15:00|ys:5|ys:6', 'status': 'not_started'},
                  {'match_key': '2026-12-09|18:00|ys:7|ys:8', 'status': 'not_started'}]
        block = b.not_indexed_block(centre, {'2026-12-09|18:00|ys:7|ys:8': {}}, {})
        self.assertEqual(block['count'], 3)
        self.assertEqual(block['reasons']['the fixture is finished and no source page has been read for it'],
                         ['2026-12-08|11:00|ys:1|ys:2'])
        self.assertEqual(block['reasons']['the fixture is postponed and no new date has been announced'],
                         ['postponed|ys:3|ys:4'])
        self.assertEqual(block['reasons']['no source page has been read for this fixture'],
                         ['2026-12-09|15:00|ys:5|ys:6'])


class ARoundTheSourceStatesIsReadFromTheFieldItStates(unittest.TestCase):
    """365 leaves `stageName` null on a league game and states the round as
    `roundName` ("الجولة") plus `roundNum` (10). The round was read from `stageName` only, so five fixtures whose
    page the resolver had already proved published no round while the page said exactly which one it was.
    """

    def test_round_name_and_number_make_the_label(self):
        label, note = b.round_from_365({'roundName': 'الجولة', 'roundNum': 10, 'stageName': None})
        self.assertEqual(label, 'الجولة 10')
        self.assertIn('composed', note)

    def test_a_round_name_alone_is_the_label(self):
        self.assertEqual(b.round_from_365({'roundName': 'مرحلة الدوري'}), ('مرحلة الدوري', None))

    def test_a_source_that_states_no_round_states_no_round(self):
        self.assertEqual(b.round_from_365({'roundName': None, 'roundNum': None}), (None, None))

    def test_fill_from_365_writes_the_round_with_its_source_and_read_time(self):
        doc = {'home_ar': 'السويس بتروجيت', 'away_ar': 'بيراميدز', 'absent': {'round': 'not_probed'}}
        game = {'game': {'homeCompetitor': {'name': 'السويس بتروجيت'},
                         'awayCompetitor': {'name': 'بيراميدز'},
                         'roundName': 'الجولة', 'roundNum': 10, 'stageName': None},
                '_read_at_utc': '2026-12-08T14:34:44Z'}
        b.fill_from_365(doc, game, 4804770)
        self.assertEqual(doc['round']['value'], 'الجولة 10')
        self.assertIn('365scores.com', doc['round']['source_url'])
        self.assertEqual(doc['round']['read_at_utc'], '2026-12-08T14:34:44Z')
        self.assertNotIn('round', doc['absent'])


class AnIdentityThatRestsOnTheKickoff(unittest.TestCase):
    """365 spells a club its own way, and the similarity gate refused a game the
    resolver had already proved. A club cannot play two matches at the same instant, so one competitor matching
    exactly at the row's own kickoff names the same fixture; anything else still refuses.
    """

    def _game(self, start):
        return {'game': {'homeCompetitor': {'name': 'منتخب السويس بتروجت'},
                         'awayCompetitor': {'name': 'بيراميدز'},
                         'roundName': 'الجولة', 'roundNum': 10, 'stageName': None, 'startTime': start},
                '_read_at_utc': '2026-12-08T14:34:44Z'}

    def test_one_side_exact_at_the_same_kickoff_is_the_same_fixture(self):
        doc = {'home_ar': 'السويس بتروجيت', 'away_ar': 'بيراميدز',
               'kickoff_utc': '2026-12-10T15:00:00Z', 'absent': {}}
        b.fill_from_365(doc, self._game('2026-12-10T17:00:00+02:00'), 4804770)
        self.assertIn('identity_365', doc)
        self.assertEqual(doc['round']['value'], 'الجولة 10')

    def test_another_kickoff_still_refuses_and_says_why(self):
        doc = {'home_ar': 'السويس بتروجيت', 'away_ar': 'بيراميدز',
               'kickoff_utc': '2026-12-10T15:00:00Z', 'absent': {}}
        b.fill_from_365(doc, self._game('2026-12-11T17:00:00+02:00'), 4804770)
        self.assertNotIn('round', doc)
        self.assertIn('not this fixture', doc['absent']['venue_365'])


class AGoallessDrawHasNoGoalList(unittest.TestCase):
    """a 0-0 match was publishing `removed_unwitnessed` for goals - a marker that
    says a published field left the file, on a match where the field could never have carried anything."""

    def setUp(self):
        import build_match_details_feed as b
        self.b = b

    def test_the_token_is_a_checked_absent_reason(self):
        self.assertIn('no_goals_in_a_0_0', self.b.SOURCE_ANSWER_TOKENS)

    def test_a_goalless_score_is_recognised(self):
        self.assertEqual(self.b.goals_wanted({'home': 0, 'away': 0}), (0, 0))
        self.assertNotEqual(self.b.goals_wanted({'home': 1, 'away': 0}), (0, 0))
        self.assertIsNone(self.b.goals_wanted(None))

    def test_a_goalless_draw_is_never_told_the_goals_were_removed(self):
        # The outcome, not the line that produces it: a 0-0 fixture must not be told an earlier build published
        # goals it is now missing, which is what the removal marker says. The previous version of this test pinned
        # the source text of the guard and went red on a refactor that kept the behaviour identical.
        reason = self.b.stop_reason('goals', {'goals': 'no_goals_in_a_0_0'}, ['filgoal match page'])
        removal = self.b.stop_reason('goals', {'goals': 'removed_unwitnessed'}, ['filgoal match page'])
        self.assertNotIn('an earlier build published', reason)
        self.assertIn('an earlier build published', removal)
        self.assertNotEqual(reason, removal)


class ADroppedCompetitionNameDoesNotComeBack(unittest.TestCase):
    """match_h2h.json removes a competition name when the clubs prove another
    competition, and the carry from the previous file must not put the rejected name back. A meeting printed
    without its competition is worse than a shorter list - the rule page_h2h_block already states."""

    def test_a_meeting_whose_name_was_dropped_is_not_printed(self):
        h = {'state': 'ok', 'finished_matches': 2, 'matches': [
            {'utc': 'u1', 'home_ar': 'أ', 'away_ar': 'ب', 'score_home': 1, 'score_away': 0,
             'league_ar': 'الدوري الإيطالي'},
            {'utc': 'u2', 'home_ar': 'ج', 'away_ar': 'د', 'score_home': 2, 'score_away': 2, 'league_ar': None,
             'league_ar_dropped': {'was': 'الدوري الإيطالي', 'competition': 'الدوري البرازيلي'}}]}
        out = b.h2h_block(h)
        self.assertEqual([m['utc'] for m in out['matches']], ['u1'])

    def test_a_dropped_name_is_not_carried_back_from_the_previous_file(self):
        prev = {'h2h': {'matches': [{'utc': 'u2', 'home_ar': 'ج', 'away_ar': 'د',
                                     'competition_ar': 'الدوري الإيطالي'}]}}
        doc = {'h2h': {'matches': [{'utc': 'u2', 'home_ar': 'ج', 'away_ar': 'د'}]}}
        self.assertEqual(b.carry_h2h_labels(doc, prev, dropped={('u2', 'ج', 'د')}), 0)
        self.assertNotIn('competition_ar', doc['h2h']['matches'][0])

    def test_a_meeting_that_was_not_dropped_still_carries_its_label(self):
        prev = {'h2h': {'matches': [{'utc': 'u1', 'home_ar': 'أ', 'away_ar': 'ب',
                                     'competition_ar': 'دوري أبطال آسيا'}]}}
        doc = {'h2h': {'matches': [{'utc': 'u1', 'home_ar': 'أ', 'away_ar': 'ب'}]}}
        self.assertEqual(b.carry_h2h_labels(doc, prev, dropped={('u2', 'ج', 'د')}), 1)
        self.assertEqual(doc['h2h']['matches'][0]['competition_ar'], 'دوري أبطال آسيا')


class TheStripAccumulatorCoversItsFunction(unittest.TestCase):
    """2026-12-11: `strip_generated_names` grew a fourth counter ('marker') and the accumulator in `main()` stayed
    three keys, so the first document raised `KeyError: 'marker'` and the lane died after every row had already been
    built - runs 171 (04:02Z) and 172 (04:28Z) both failed on it. The module imported and its own tests passed;
    nothing ran `main()`. This asks the one question that would have caught it before a run: is every counter the
    function returns a key the accumulator holds?"""

    def test_every_counter_the_function_returns_is_a_key_of_the_accumulator(self):
        import ast
        returned = set(b.strip_generated_names({}))
        self.assertTrue(returned, 'strip_generated_names returned no counters at all')
        with open(b.__file__, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        keys = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            if not any(isinstance(t, ast.Name) and t.id == '_strip_total' for t in node.targets):
                continue
            if not isinstance(node.value, ast.Dict):
                continue
            for k in node.value.keys:
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    keys.add(k.value)
        self.assertTrue(keys, '_strip_total was not found as a literal in build_match_details_feed.py, so this test '
                              'cannot say whether a new counter would be accumulated')
        self.assertEqual(sorted(returned - keys), [],
                         'strip_generated_names returns counters the accumulator in main() does not hold; the first '
                         'document raises KeyError and the lane dies before the commit')


class ARowDoesNotStateTwoThingsAboutOneValue(unittest.TestCase):
    """2026-12-11: 70 documents on the served set carried `city_ar` beside `city_ar_absent` - the name one cycle
    read, and the note the cycle before it wrote when it had none - and 215 `teams.*.city` fields carried neither an
    Arabic name nor a reason, because a carried block never passes the naming rule again. The screen reads `city_ar`
    and was right; the record said two things about one value, which is the shape this lane exists to refuse."""

    def test_a_name_takes_the_note_that_says_there_is_no_name(self):
        doc = {'venue': {'city': 'Kashiwa', 'city_ar': 'كاشيوا (تشيبا)', 'city_ar_absent': 'no_arabic_page'}}
        self.assertEqual(b.a_reason_the_value_contradicts(doc), 1)
        self.assertNotIn('city_ar_absent', doc['venue'])
        self.assertEqual(doc['venue']['city_ar'], 'كاشيوا (تشيبا)')

    def test_a_country_name_takes_its_note_too(self):
        doc = {'country': 'Qatar', 'country_ar': 'قطر', 'country_ar_absent': 'no_arabic_page'}
        self.assertEqual(b.a_reason_the_value_contradicts(doc), 1)
        self.assertNotIn('country_ar_absent', doc)

    def test_a_city_the_table_states_loses_the_old_note_as_the_name_is_written(self):
        table = {'Kashiwa': {'from': 'Kashiwa', 'to': 'كاشيوا (تشيبا)', 'source_url': 'https://ar.wikipedia.org/wiki/x'}}
        doc = {'venue': {'city': 'Kashiwa', 'city_ar_absent': 'no_arabic_page'}}
        counts = b.apply_city_names(doc, table)
        self.assertEqual(counts['filled'], 1)
        self.assertEqual(doc['venue']['city_ar'], 'كاشيوا (تشيبا)')
        self.assertNotIn('city_ar_absent', doc['venue'])

    def test_the_settle_pass_leaves_no_city_without_a_name_or_a_reason(self):
        # a carried team block: the copy a previous build wrote, which never passes the naming rule again
        doc = {'teams': {'home': {'name_latin': 'Ittihad', 'city': 'İzmir'},
                         'away': {'name_latin': 'Ahli', 'city': 'Falmer, East Sussex'}}}
        b.settle_city_and_country_names(doc)
        for side in ('home', 'away'):
            node = doc['teams'][side]
            self.assertTrue(node.get('city_ar') or node.get('city_ar_absent'),
                            'teams.%s.city has neither an Arabic name nor a reason' % side)

    def test_a_document_never_says_a_name_exists_and_does_not(self):
        doc = {'venue': {'city': 'Kashiwa', 'city_ar': 'كاشيوا', 'city_ar_absent': 'no_arabic_page'},
               'teams': {'home': {'city': 'İzmir', 'city_ar': 'إزمير', 'city_ar_absent': 'no_arabic_page'}}}
        b.settle_city_and_country_names(doc)
        for node in (doc['venue'], doc['teams']['home']):
            self.assertFalse(node.get('city_ar') and node.get('city_ar_absent'),
                             'a row states the name and states that it has none')


class ACarriedHeadToHeadKeepsItsCitation(unittest.TestCase):
    """2026-12-11: a carried block said where its rows came from and not which page.

    Measured on 2026-12-14|18:00|ys:101745|ys:139526: the published block carried its row and
    `source: match_h2h.json` with source_url null and read_at_utc null, while the feed entry for the same key carried
    the page and a read time from 12:03:08Z. The document was carried, not rebuilt, so the citation the feed held
    never reached the screen.
    """

    FEED = {'source_url': 'https://www.fotmob.com/match/5996785', 'read_at_utc': '2026-12-11T12:03:08Z'}

    def doc(self, block):
        return {'match_key': 'k', 'h2h': block}

    def test_a_carried_block_takes_the_page_and_the_read_time(self):
        d = self.doc({'matches': [{'utc': 'x'}], 'source': 'match_h2h.json', 'source_url': None, 'read_at_utc': None})
        self.assertTrue(b.carry_h2h_provenance(d, self.FEED))
        self.assertEqual(d['h2h']['source_url'], self.FEED['source_url'])
        self.assertEqual(d['h2h']['read_at_utc'], self.FEED['read_at_utc'])

    def test_it_moves_nothing_the_second_time(self):
        d = self.doc({'matches': [{'utc': 'x'}], 'source_url': None, 'read_at_utc': None})
        b.carry_h2h_provenance(d, self.FEED)
        self.assertFalse(b.carry_h2h_provenance(d, self.FEED))

    def test_a_block_that_already_names_its_page_is_left_alone(self):
        d = self.doc({'matches': [{'utc': 'x'}], 'source_url': 'https://a/b', 'read_at_utc': 't'})
        self.assertFalse(b.carry_h2h_provenance(d, self.FEED))
        self.assertEqual(d['h2h']['source_url'], 'https://a/b')

    def test_a_block_with_no_rows_is_not_given_a_citation(self):
        d = self.doc({'matches': [], 'source_url': None})
        self.assertFalse(b.carry_h2h_provenance(d, self.FEED))
        self.assertIsNone(d['h2h']['source_url'])

    def test_a_feed_entry_with_no_page_fills_nothing(self):
        d = self.doc({'matches': [{'utc': 'x'}], 'source_url': None})
        self.assertFalse(b.carry_h2h_provenance(d, {'read_at_utc': 't'}))
        self.assertIsNone(d['h2h']['source_url'])


class AGoalsReasonIsReadFromAReadThisBuildPublishes(unittest.TestCase):
    """Owner 2026-12-11 (parent): a reason must come from a read equal to or newer than the score in the same
    document. `2026-12-11|11:40|ys:101919|ys:177356` published `no_goals_in_a_0_0` on a document with no score at
    all, for a match that was 1-1, because the reason was inherited from a build whose score was 0-0.
    """

    def test_a_document_with_no_score_does_not_restate_an_inherited_zero_zero(self):
        doc = {'absent': {'goals': 'no_goals_in_a_0_0'},
               'absent_reason': {'goals': 'the score is 0-0, so there are no goals to list'}}
        self.assertEqual(b.apply_goals_absence(doc), 'goals_not_checked')
        self.assertEqual(doc['absent']['goals'], 'goals_not_checked')
        self.assertIn('publishes no score', doc['absent_reason']['goals'])
        self.assertNotIn('0-0, so there are no goals', doc['absent_reason']['goals'])

    def test_every_score_derived_reason_is_replaced_when_the_score_is_gone(self):
        for tok in ('no_goals_in_a_0_0', 'scored_match_without_goal_list', 'goals_missing',
                    'goals_fewer_than_score', 'goals_more_than_score', 'goals_published_in_centre'):
            doc = {'absent': {'goals': tok}}
            self.assertEqual(b.apply_goals_absence(doc), 'goals_not_checked', tok)
            self.assertEqual(doc['absent']['goals'], 'goals_not_checked', tok)

    def test_a_reason_that_is_not_about_a_score_is_left_alone(self):
        doc = {'absent': {'goals': 'not_permitted_source: the club rating is read only from a page we may not read'}}
        self.assertIsNone(b.apply_goals_absence(doc))
        self.assertTrue(doc['absent']['goals'].startswith('not_permitted_source'))

    def test_a_document_that_publishes_0_0_still_says_no_goals_in_a_0_0(self):
        doc = {'score': {'home': 0, 'away': 0}, 'absent': {}}
        self.assertEqual(b.apply_goals_absence(doc), 'no_goals_in_a_0_0')
        self.assertEqual(doc['absent']['goals'], 'no_goals_in_a_0_0')
        self.assertIn('0-0', doc['absent_reason']['goals'])

    def test_a_published_0_0_keeps_its_reason_with_an_empty_list(self):
        # an empty list on a 0-0 is the same statement as the reason, and the reason is the one a screen reads
        doc = {'score': {'home': 0, 'away': 0}, 'goals': [], 'absent': {'goals': 'no_goals_in_a_0_0'}}
        self.assertEqual(b.apply_goals_absence(doc), 'no_goals_in_a_0_0')
        self.assertEqual(doc['absent']['goals'], 'no_goals_in_a_0_0')

    def test_a_list_with_no_score_drops_the_reason_rather_than_claiming_absence(self):
        doc = {'goals': [{'minute': 27, 'team': 'home', 'player_ar': 'ماتيو ريتيجي'}],
               'absent': {'goals': 'no_goals_in_a_0_0'}}
        self.assertIsNone(b.apply_goals_absence(doc))
        self.assertNotIn('goals', doc['absent'])


class TheLiveRowIsWhereALiveFixturesGoalsAre(unittest.TestCase):
    """The details screen for a live fixture drew a score with no scorers under it while match_live.json held both
    goals with names, minutes, assists and photos. The list and the score it is checked against come from the same
    read, or a fresh list is dropped for disagreeing with a stale score."""

    def test_a_live_list_and_its_score_agree_so_the_list_survives(self):
        live_goals = [{'minute': 27, 'team': 'home', 'player_ar': 'ماتيو ريتيجي', 'player_photo': None,
                       'type': 'goal', 'assist_ar': 'ناتشو فيرنانديز', 'state': 'unconfirmed', 'source_urls': []},
                      {'minute': 40, 'team': 'away', 'player_ar': 'مراد باتنا', 'player_photo': None,
                       'type': 'goal', 'assist_ar': 'عبدالعزيز الفواز', 'state': 'unconfirmed', 'source_urls': []}]
        live_score = {'home': 1, 'away': 1, 'source': 'live-lane/365scores'}
        kept, why = b.goals_reconcile(live_goals, live_score)
        self.assertEqual(len(kept), 2)
        self.assertIsNone(why)

    def test_the_same_list_against_the_stale_centre_score_would_be_dropped(self):
        # this is the defect: the centre said 0-0 twenty minutes earlier, so a list that agrees with the live score
        # would have been thrown away for disagreeing with a score nobody was looking at
        live_goals = [{'minute': 27, 'team': 'home', 'player_ar': 'x'},
                      {'minute': 40, 'team': 'away', 'player_ar': 'y'}]
        kept, why = b.goals_reconcile(live_goals, {'home': 0, 'away': 0})
        self.assertIsNone(kept)
        self.assertIn('0-0', why)


class EveryChannelAndEverySatelliteReachesTheDocument(unittest.TestCase):
    """Owner 2026-12-11 (parent): the match document is the one file a screen should read.

    It carried `channel` - one channel, no tuning numbers - while every channel and every satellite line lived in
    match_satellite_verified.json. A channel carried on two satellites is two elements: an app that prints the first
    line prints half the answer, which is the complaint he has made twenty times.
    """

    LINE = {'channel': 'بي إن سبورت 1', 'channel_id': 'beinsports1', 'access': 'satellite',
            'satellite': "Es'hail-2", 'position': '26.0E', 'frequency_mhz': 10810, 'frequency_tune_mhz': 10810,
            'polarity': 'H', 'symbol_rate': 27500, 'fec': '2/3', 'system': 'DVB-S2 8PSK',
            'commentator_ar': 'خليل البلوشي', 'frequency_source': 'channels_frequencies.json',
            'satellite_sources': ['bein.com/en/frequencies', 'KingOfSat'], 'satellite_source_count': 2}

    def test_a_channel_on_two_satellites_is_two_elements(self):
        second = dict(self.LINE, satellite='Eutelsat 8 West B', position='8.0W', frequency_mhz=11013,
                      frequency_tune_mhz=11013, satellite_sources=['KingOfSat'], satellite_source_count=1)
        out, why = b.broadcasts_block({'broadcasts': [self.LINE, second]}, '2026-12-11T11:00:44Z')
        self.assertIsNone(why)
        self.assertEqual([(x['satellite'], x['position'], x['frequency_mhz']) for x in out],
                         [("Es'hail-2", '26.0E', 10810), ('Eutelsat 8 West B', '8.0W', 11013)])

    def test_the_element_carries_every_field_the_owner_named(self):
        out, _ = b.broadcasts_block({'broadcasts': [self.LINE]}, 'S')
        self.assertEqual(sorted(out[0]), ['access', 'channel', 'commentator_ar', 'fec', 'frequency_mhz',
                                          'frequency_source', 'polarity', 'position', 'read_at_utc', 'satellite',
                                          'symbol_rate', 'system', 'witness'])
        self.assertEqual(out[0]['channel'], {'name_ar': 'بي إن سبورت 1'})
        self.assertEqual(out[0]['read_at_utc'], 'S')

    def test_a_line_one_source_states_is_marked_single_witness(self):
        one = dict(self.LINE, satellite_sources=['KingOfSat'], satellite_source_count=1)
        out, _ = b.broadcasts_block({'broadcasts': [one]}, 'S')
        self.assertTrue(out[0]['witness']['single_witness'])
        self.assertEqual(out[0]['witness']['count'], 1)
        out2, _ = b.broadcasts_block({'broadcasts': [self.LINE]}, 'S')
        self.assertFalse(out2[0]['witness']['single_witness'])
        self.assertEqual(out2[0]['witness']['sources'], ['bein.com/en/frequencies', 'KingOfSat'])

    def test_the_tune_frequency_is_published_and_the_centre_is_kept_when_it_differs(self):
        odd = dict(self.LINE, frequency_centre_mhz=10810.5, frequency_tune_mhz=10810)
        out, _ = b.broadcasts_block({'broadcasts': [odd]}, 'S')
        self.assertEqual(out[0]['frequency_mhz'], 10810)
        self.assertEqual(out[0]['frequency_centre_mhz'], 10810.5)

    def test_an_app_only_channel_has_no_satellite_and_says_so(self):
        app = {'channel': 'ستارزبلاي', 'access': 'app', 'satellite': None, 'position': None,
               'frequency_mhz': None, 'polarity': None, 'symbol_rate': None, 'fec': None, 'system': None,
               'commentator_ar': None, 'frequency_source': None, 'satellite_sources': None,
               'satellite_source_count': None}
        out, _ = b.broadcasts_block({'broadcasts': [app]}, 'S')
        self.assertEqual(len(out), 1)
        self.assertIsNone(out[0]['satellite'])
        self.assertIsNone(out[0]['frequency_mhz'])
        self.assertTrue(out[0]['witness']['single_witness'])

    def test_a_fixture_the_satellite_file_does_not_carry_states_the_reason(self):
        out, why = b.broadcasts_block(None, 'S')
        self.assertIsNone(out)
        self.assertIn('match_satellite_verified.json', why)
        self.assertTrue(why.startswith('no_channel_for_this_fixture'))

    def test_a_row_with_no_broadcast_states_the_reason_rather_than_an_empty_list(self):
        out, why = b.broadcasts_block({'broadcasts': []}, 'S')
        self.assertIsNone(out)
        self.assertTrue(why.startswith('no_channel_for_this_fixture'))


class TheSplitRidesOnThePerMatchFile(unittest.TestCase):
    """2026-12-12 (parent, from the details design): the app downloads match_h2h.json - 1.3 MB - to draw three
    numbers and six rows for one match, and it already downloads match_details/<key>.json for that match. The
    split is three numbers, so it goes on the per-match file; match_h2h.json stays where it is until the app is
    known to read everything from the details file."""

    def setUp(self):
        self.fx = {'match_key': 'k1', 'split': {'home_wins': 3, 'draws': 1, 'away_wins': 2,
                                                'from_list': True, 'list_count': 6},
                   'matches': [{'utc': 'x'}], 'read_at_utc': '2026-12-11T00:00:00Z'}
        self._orig = b._h2h_split_index
        b._h2h_split_index = lambda: {'k1': self.fx}

    def tearDown(self):
        b._h2h_split_index = self._orig

    def test_the_split_and_its_count_land_on_the_doc(self):
        doc = b._attach_h2h_split({'match_key': 'k1'})
        self.assertEqual(6, doc['h2h']['list_count'])
        self.assertEqual(3, doc['h2h']['split']['home_wins'])
        self.assertEqual('match_h2h.json', doc['h2h']['split_source'])
        self.assertEqual('2026-12-11T00:00:00Z', doc['h2h']['split_read_at_utc'])

    def test_a_page_block_keeps_its_meetings(self):
        doc = b._attach_h2h_split({'match_key': 'k1', 'h2h': {'matches': [{'a': 1}]}})
        self.assertEqual([{'a': 1}], doc['h2h']['matches'])
        self.assertEqual(6, doc['h2h']['list_count'])

    def test_a_match_the_table_does_not_carry_is_left_alone(self):
        doc = b._attach_h2h_split({'match_key': 'nope'})
        self.assertNotIn('h2h', doc)


class TheTwoReadQuestionsAreIndependent(unittest.TestCase):
    """Measured 2026-12-12 15:58 Cairo on the served `match_details/index.json` (generated 12:26:50Z, 1063 rows).

    `probed` was the gate on both "has this row been read" and "is a re-read due", and it answers neither. 52 rows
    carried a `last_read_at` and no probe: the first-read branch refused them because they have a read, the refresh
    branch refused them because `probed` is false, and 19 of them sat inside the +/-6h window never to be read
    again. Another 310 carried a probe and no read, and only the ones that fell inside the window were ever read.
    """
    NOW = 1765548000.0   # 2026-12-12T14:00:00Z

    def rec(self, hours_from_now):
        kick = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(self.NOW + hours_from_now * 3600))
        return {'match_key': 'k', 'kickoff_utc': kick}

    def test_a_row_with_a_read_and_no_probe_inside_the_window_is_read_again(self):
        # the case that was frozen: it has a read, so the first-read branch skipped it, and `probed` was false
        prev = {'last_read_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(self.NOW - 7200))}
        due, read_here = b.read_decisions(self.rec(2), prev, now=self.NOW)
        self.assertTrue(due)
        self.assertFalse(read_here)   # one fetch, in the refresh branch

    def test_a_row_with_no_read_is_read_whatever_a_probe_left_behind(self):
        due, read_here = b.read_decisions(self.rec(48), {}, now=self.NOW)
        self.assertFalse(due)
        self.assertTrue(read_here)

    def test_a_row_read_long_ago_outside_the_window_is_not_read(self):
        prev = {'last_read_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(self.NOW - 48 * 3600))}
        due, read_here = b.read_decisions(self.rec(48), prev, now=self.NOW)
        self.assertFalse(due)
        self.assertFalse(read_here)

    def test_a_read_inside_the_window_waits_its_45_minutes(self):
        prev = {'last_read_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(self.NOW - 20 * 60))}
        due, read_here = b.read_decisions(self.rec(2), prev, now=self.NOW)
        self.assertFalse(due)
        self.assertFalse(read_here)


class ADropByAWrittenRuleIsNotASilentLoss(unittest.TestCase):
    """Measured 2026-12-12 15:59 Cairo on the 15:59Z build log.

    The centre dropped 257 fixtures out of scope, the details tree removed their documents and rows, and the
    coverage guard read the removal as a silent loss - `venue 980 -> 745`, `referee 536 -> 207` - and refused the
    write, so `match_details/index.json` stood at 12:26:50Z while the centre published 13:46:41Z. The keys are all
    in `data/scope_dropped.json` with their reason: the removal is a written rule, and `coverage_lost` already
    accounts for that case. It was simply never told.
    """
    def prev(self):
        return {'coverage_counts': {'venue': {'present': 2}},
                'matches': {'a': {'has': {'venue': True}}, 'b': {'has': {'venue': True}}}}

    def new(self):
        return {'coverage_counts': {'venue': {'present': 1}},
                'matches': {'a': {'has': {'venue': True}}}}

    def test_the_same_drop_refuses_when_nothing_accounts_for_it(self):
        self.assertTrue(b.coverage_lost(self.prev(), self.new()))

    def test_the_same_drop_passes_when_it_is_the_written_rule(self):
        self.assertEqual(b.coverage_lost(self.prev(), self.new(), {'b': {'read': {
            'source': 'match_center.json',
            'read_at': b.datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'rows': 2}}}), {})

    def test_a_silent_drop_beside_a_rule_drop_still_refuses(self):
        prev = self.prev()
        prev['coverage_counts']['venue']['present'] = 3
        prev['matches']['c'] = {'has': {'venue': True}}
        self.assertTrue(b.coverage_lost(prev, self.new(), {'b'}))


class ABannedSourceIsNotALostValue(unittest.TestCase):
    """Owner 2026-12-12 (parent): banning a source leaves a permanent hole in the values it already supplied.

    The values stay in the published files, marked `value_source_banned_host`, and no build can read them again -
    so the stop rule froze 773 of 806 rows for losing them, and each frozen row took the rest of its fields with
    it. Measured on `2026-11-29|11:30|ys:8600|ys:8535`: referee.name_latin and referee.country both carry
    `value_source_banned_host: www.fotmob.com`, and the row stopped for referee.country_ar among 27 paths.
    """

    def setUp(self):
        # 2026-12-13 (parent): these cases used to pass on the marker alone - `banned_source_paths` read
        # `value_source_banned_host` out of the previous document as if it were the policy, so a test that set no
        # policy still got a ban. With the owner's decision (856fc1eb1) the policy is the only thing that bans a
        # host, so the ban is set here and the cases test what their names say.
        self._banned_hosts = b.publish_guard.BANNED_HOSTS
        b.publish_guard.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        b.publish_guard.BANNED_HOSTS = self._banned_hosts

    def prev(self):
        return {'referee': {
            'name_latin': 'Federico La Penna', 'country': 'Italy',
            'provenance': {
                'name_latin': {'value_source_banned_host': 'www.fotmob.com',
                               'value_source_banned_was': 'https://www.fotmob.com/match/1'},
                'country': {'value_source_banned_host': 'www.fotmob.com',
                            'value_source_banned_was': 'https://www.fotmob.com/match/1'}}}}

    def test_a_field_whose_source_is_banned_says_so_and_does_not_stop_the_row(self):
        prev = self.prev()
        doc = {'referee': {'name_ar_absent': 'not_published'}}
        stopped_here = b.note_nested(doc, prev, reads=['365scores'])
        self.assertIn('referee.country', doc['dropped']['fields'])
        self.assertNotIn('referee.country', stopped_here)
        self.assertEqual('source_not_permitted:www.fotmob.com', doc['absent']['referee.country'])
        self.assertEqual('source_not_permitted:www.fotmob.com', doc['absent']['referee.name_latin'])
        self.assertNotIn('referee.country', (doc.get('stopped') or {}).get('fields') or [])
        self.assertTrue(b.absent_says_why(doc, 'referee'))

    def test_a_whole_block_from_a_banned_source_names_the_block(self):
        prev = self.prev()
        doc = {}
        b.note_nested(doc, prev, reads=['365scores'])
        self.assertEqual('source_not_permitted:www.fotmob.com', doc['absent']['referee'])
        self.assertTrue(b.absent_says_why(doc, 'referee'))
        self.assertNotIn('referee', (doc.get('stopped') or {}).get('fields') or [])

    def test_a_value_from_an_allowed_source_still_stops_the_row(self):
        prev = self.prev()
        prev['referee']['provenance'].pop('country')
        doc = {'referee': {'name_ar_absent': 'not_published'}}
        b.note_nested(doc, prev, reads=['365scores'])
        self.assertIn('referee.country', (doc.get('stopped') or {}).get('fields') or [])


class AnUnreadFollowedRowStillStatesItsChannel(unittest.TestCase):
    """Owner 2026-12-13 (parent): a followed fixture nothing was read for keeps the broadcaster the centre states.

    Measured on 2027-01-15|NA|ys:101667|ys:101745 (Premiero de Agosto x Al Ahly, Confederation Cup, a favourite):
    the centre states «بي إن سبورت 3» and match_satellite_verified.json carries the row with `has_satellite_row`, and
    the document carried no `channel` block at all - the unread path was written before the block existed, so the
    card for a favourite's match showed no station. The block is the same shape channel_block builds everywhere else,
    and a row that states no channel still publishes no block.
    """

    rec = {'match_key': '2027-01-15|NA|ys:101667|ys:101745', 'kickoff_utc': None,
           'competition_ar': 'كأس الكونفيدرالية', 'competition_full_ar': 'كأس الكونفيدرالية',
           'home_ar': 'بريميرو دي اوجوستو', 'away_ar': 'الأهلي المصري',
           'status': 'not_started', 'followed': True, 'channel_ar': 'بي إن سبورت 3',
           'channel_state': 'confirmed',
           'channel_provenance': {'source_label': 'match_center.json', 'source_url': 'https://example/page'}}

    def test_the_channel_block_is_the_same_shape_as_every_other_document(self):
        doc, _row = b.unread_followed_row(self.rec, 'كأس الكونفيدرالية', None, '2026-12-13T06:43:45Z')
        self.assertIn('channel', doc)
        self.assertEqual('بي إن سبورت 3', doc['channel']['name_ar'])
        self.assertEqual(set(b.channel_block(self.rec) or {}), set(doc['channel']),
                         'the same keys the ordinary document carries, not a new shape')
        self.assertIsNone(doc['kickoff_utc'], 'a fixture with no kickoff stays a fixture with no kickoff')

    def test_a_row_that_states_no_channel_publishes_no_block(self):
        rec = dict(self.rec)
        rec.pop('channel_ar')
        rec.pop('channel_state')
        doc, _row = b.unread_followed_row(rec, 'كأس الكونفيدرالية', None, '2026-12-13T06:43:45Z')
        self.assertNotIn('channel', doc)
