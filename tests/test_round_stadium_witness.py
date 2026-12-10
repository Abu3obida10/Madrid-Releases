"""The round is one shape, the stadium is a name a page stated, and both say where they came from.

. Measured on the served centre at tip 5414d06 (699 rows): 146 rows carried a round and 40 of
them differed from the channel lane's own string for the same fixture - «الجولة 14 - مباراة الذهاب» against
«الجولة 14 (مباراة الذهاب)» - because a row only ever took a round into an empty field. The owner's reading: that is
formatting, not a data conflict, so the row keeps the words and takes one shape, and the value it replaced stays on the
row. The same build measured 306 stadium names, 105 of them an Arabic name built by rule from the Latin
(`name_source: generated`), and 498 rows with no stadium at all of which 299 had a page-stated Arabic name sitting in
match_details that the centre never reached.

Two rules follow, and this file holds them: a round is written in one shape and carries the page it was read off; a
stadium name built by rule comes off the card with `stadium_ar_absent: "not_published"` standing where it was, because
a blank reads "this match has no stadium" when the truth is "no page stated one".
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

PAGE = {'page_id': '5836989', 'round': 'الجولة 14 - مباراة الذهاب',
        'source_url': 'https://www.ysscores.com/ar/match/5836989/x',
        'read_at_utc': '2026-12-08T06:05:09Z'}


class TheRoundIsOneShape(unittest.TestCase):

    def test_the_dash_becomes_brackets_and_the_words_stay(self):
        rec = {'round_ar': 'الجولة 14 - مباراة الذهاب'}
        self.assertEqual(B.settle_round(rec), 'named')
        self.assertEqual(rec['round_ar'], 'الجولة 14 (مباراة الذهاب)')
        self.assertEqual(rec['round_ar_previous'], 'الجولة 14 - مباراة الذهاب')
        self.assertIn('same round', rec['round_note'])

    def test_a_round_already_in_one_shape_is_not_touched(self):
        rec = {'round_ar': 'الجولة 14 (مباراة الذهاب)'}
        self.assertEqual(B.settle_round(rec), 'named')
        self.assertNotIn('round_ar_previous', rec)
        self.assertNotIn('round_note', rec)

    def test_two_different_rounds_are_not_formatted_into_one(self):
        rec = {'round_ar': 'الجولة 12 (مباراة الذهاب)'}
        B.settle_round(rec, {'page_id': '9', 'round': 'الجولة 12'})
        self.assertEqual(rec['round_ar'], 'الجولة 12 (مباراة الذهاب)')
        self.assertNotIn('round_ar_previous', rec)

    def test_the_page_that_lists_the_same_round_goes_on_the_row(self):
        rec = {'round_ar': 'الجولة 14 (مباراة الذهاب)'}
        B.settle_round(rec, PAGE)
        prov = rec['round_ar_provenance']
        self.assertEqual(prov['source'], 'ys_match_page')
        self.assertEqual(prov['source_url'], PAGE['source_url'])
        self.assertEqual(prov['read_at_utc'], PAGE['read_at_utc'])
        self.assertEqual(prov['as_listed'], PAGE['round'])

    def test_a_round_with_no_page_says_the_question_is_open(self):
        rec = {'round_ar': 'دور الـ 16'}
        B.settle_round(rec)
        self.assertEqual(rec['round_ar_provenance']['source'], 'unrecorded')
        self.assertNotIn('source_url', rec['round_ar_provenance'])

    def test_no_round_is_a_state_not_a_blank(self):
        rec = {}
        self.assertEqual(B.settle_round(rec), 'not_read')
        self.assertEqual(rec['round_ar_absent'], 'not_read')
        rec = {}
        B.settle_round(rec, {'page_id': '9', 'round': '', 'source_url': 'u', 'read_at_utc': 't'})
        self.assertEqual(rec['round_ar_absent'], 'page_has_no_round')


class TheGeneratedStadiumNameComesOff(unittest.TestCase):

    def test_a_name_built_from_the_latin_is_removed_and_the_cell_says_not_published(self):
        rec = {'match_key': 'k', 'stadium_ar': 'ملعب بمو', 'stadium_latin': 'BMO Stadium',
               'stadium_ar_provenance': {'source': 'venue_ref', 'source_label': 'data/match_venue_ref.json',
                                         'source_url': 'https://www.fotmob.com/match/1',
                                         'read_at_utc': '2026-12-06T21:36:56Z', 'name_source': 'generated'}}
        self.assertEqual(B.settle_stadium(rec, latin=B.stadium_latin_alternative(rec)), B.STADIUM_NOT_PUBLISHED)
        self.assertIsNone(rec['stadium_ar'])
        self.assertEqual(rec['stadium_ar_absent'], 'not_published')
        dropped = rec['stadium_dropped']
        self.assertEqual(dropped['value'], 'ملعب بمو')
        self.assertEqual(dropped['named_by'], 'venue_ref')
        self.assertEqual(dropped['name_source'], 'generated')
        self.assertEqual(dropped['provenance']['source_url'], 'https://www.fotmob.com/match/1')

    def test_a_name_a_page_stated_is_kept(self):
        rec = {'stadium_ar': 'ملعب بمو',
               'stadium_ar_provenance': {'source': 'live_lane', 'source_url': 'u', 'read_at_utc': 't',
                                         'name_source': 'source'}}
        self.assertEqual(B.settle_stadium(rec), 'named')
        self.assertNotIn('stadium_ar_absent', rec)
        self.assertNotIn('stadium_dropped', rec)

    def test_a_name_whose_lane_does_not_say_says_the_question_is_open(self):
        rec = {'stadium_ar': 'ملعب بمو', 'stadium_ar_provenance': {'source': 'live_lane', 'source_url': 'u'}}
        self.assertEqual(B.settle_stadium(rec), 'named')
        self.assertEqual(rec['stadium_ar_provenance']['name_source'], 'unrecorded')

    def test_no_stadium_is_a_state_not_a_blank(self):
        rec = {}
        self.assertEqual(B.settle_stadium(rec), 'not_read')
        self.assertEqual(rec['stadium_ar_absent'], 'not_read')
        rec = {}
        B.settle_stadium(rec, [{'stadium_ar': '', 'source_url': 'u', 'read_at_utc': 't'}])
        self.assertEqual(rec['stadium_ar_absent'], 'page_has_no_stadium')

    def test_a_drop_does_not_outlive_the_lane_that_refilled_the_field(self):
        rec = {'stadium_ar': 'أنفيلد', 'stadium_dropped': {'value': 'ملعب بمو'},
               'stadium_ar_absent': 'not_published',
               'stadium_ar_provenance': {'source': 'live_lane', 'source_url': 'u', 'read_at_utc': 't'}}
        self.assertEqual(B.settle_stadium(rec), 'named')
        self.assertNotIn('stadium_dropped', rec)
        self.assertNotIn('stadium_ar_absent', rec)


class TheDetailsLanePageReachesTheCentre(unittest.TestCase):

    def test_a_page_stated_name_is_carried_with_its_page(self):
        rec = {}
        n = B.apply_details_venue(rec, {'stadium_ar': 'مجمع ملاعب أسباير',
                                        'source_label': 'match_details/x.json',
                                        'source_url': 'https://www.filgoal.com/matches/380372',
                                        'read_at_utc': '2026-12-06T20:00:00Z'})
        self.assertEqual(n, 1)
        self.assertEqual(rec['stadium_ar'], 'مجمع ملاعب أسباير')
        prov = rec['stadium_ar_provenance']
        self.assertEqual(prov['source'], 'match_details')
        self.assertEqual(prov['source_url'], 'https://www.filgoal.com/matches/380372')
        self.assertEqual(prov['name_source'], 'source')

    def test_a_carried_name_survives_the_removal_rule(self):
        rec = {}
        B.apply_details_venue(rec, {'stadium_ar': 'استاد السلام', 'source_label': 'match_details/y.json',
                                    'source_url': 'https://www.filgoal.com/matches/1',
                                    'read_at_utc': '2026-12-06T20:00:00Z'})
        self.assertEqual(B.settle_stadium(rec), 'named')
        self.assertEqual(rec['stadium_ar'], 'استاد السلام')


class TheCompetitionNameSaysWhereItCameFrom(unittest.TestCase):

    def test_the_row_names_the_file_and_the_page_that_listed_it(self):
        rec = {'competition_ar': 'دوري أبطال إفريقيا'}
        B.annotate_competition_provenance(rec, {'competition': 'دوري أبطال إفريقيا'},
                                          dict(PAGE, comp='دوري أبطال إفريقيا'))
        prov = rec['competition_ar_provenance']
        self.assertEqual(prov['source'], 'match_channels')
        self.assertEqual(prov['as_listed'], 'دوري أبطال إفريقيا')
        self.assertEqual(prov['page_listed'], 'دوري أبطال إفريقيا')
        self.assertEqual(prov['page_source_url'], PAGE['source_url'])

    def test_a_renamed_row_says_the_name_came_from_his_own_list(self):
        rec = {'competition_ar': 'دوري روشن السعودي', 'competition_ar_renamed_from': 'الدوري السعودي'}
        B.annotate_competition_provenance(rec, {'competition': 'الدوري السعودي'})
        prov = rec['competition_ar_provenance']
        self.assertEqual(prov['display_name_from'], 'competition_standings.json#his_list_name')
        self.assertEqual(prov['renamed_from'], 'الدوري السعودي')


if __name__ == '__main__':
    unittest.main()


class TheRemovalWaitsForTheLatin(unittest.TestCase):
    """a centre row may not carry an empty stadium line while a Latin alternative exists.
    A generated name is better than a blank, so the removal is conditional on something Latin standing in the cell."""

    GENERATED = {'stadium_ar': 'ملعب بمو',
                 'stadium_ar_provenance': {'source': 'venue_ref', 'name_source': 'generated',
                                           'source_url': 'https://www.fotmob.com/match/1',
                                           'read_at_utc': '2026-12-06T21:36:56Z'}}

    def test_a_generated_name_with_no_latin_anywhere_stays_on_the_row(self):
        rec = dict(self.GENERATED)
        self.assertEqual(B.settle_stadium(rec), 'named')
        self.assertEqual(rec['stadium_ar'], 'ملعب بمو')
        self.assertEqual(rec['stadium_generated_kept'], 'no_latin_on_the_row')
        self.assertNotIn('stadium_ar_absent', rec)
        self.assertNotIn('stadium_dropped', rec)

    def test_a_generated_name_goes_when_the_row_carries_the_latin(self):
        rec = dict(self.GENERATED, stadium_latin='BMO Stadium')
        self.assertEqual(B.settle_stadium(rec, latin=B.stadium_latin_alternative(rec)), B.STADIUM_NOT_PUBLISHED)
        self.assertIsNone(rec['stadium_ar'])
        self.assertEqual(rec['stadium_dropped']['latin_alternative']['value'], 'BMO Stadium')
        self.assertNotIn('stadium_generated_kept', rec)

    def test_a_latin_that_only_sits_in_the_details_file_is_not_an_alternative(self):
        # this patch may not depend on another lane landing first. A Latin name in match_details is
        # not on the row the screen draws, so the generated name stays until the row itself carries the Latin.
        rec = dict(self.GENERATED)
        self.assertIsNone(B.stadium_latin_alternative(rec, {'name_latin': 'BMO Stadium'}))
        self.assertEqual(B.settle_stadium(rec, latin=B.stadium_latin_alternative(rec, {'name_latin': 'BMO'})),
                         'named')
        self.assertEqual(rec['stadium_ar'], 'ملعب بمو')
        self.assertEqual(rec['stadium_generated_kept'], 'no_latin_on_the_row')

    def test_the_latin_on_the_row_is_preferred_over_the_details_file(self):
        rec = {'stadium': 'BMO Stadium'}
        self.assertEqual(B.stadium_latin_alternative(rec, {'name_latin': 'Other'})['where'], 'row')


class APlayerNameIsNotAStadium(unittest.TestCase):
    """The details lane's venue field carried a player's name once. The guard sits on the
    carry from match_details only - a stadium the centre already publishes never passes through this path."""

    DOC = {'match_key': 'k', 'venue': {'name_ar': 'موديبو كيتا', 'name_ar_source': 'source',
                                       'name_latin': 'Moudibo Keita'},
           'players': {'home': {'stars': [{'name_ar': 'موديبو كيتا', 'name_latin': 'Moudibo Keita'}]},
                       'away': {'stars': []}}}

    def test_a_name_the_file_gives_a_player_is_not_carried_as_a_stadium(self):
        import tempfile, json as _j
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'x.json'), 'w', encoding='utf-8') as f:
                _j.dump(self.DOC, f, ensure_ascii=False)
            old = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = d
            try:
                self.assertEqual(B.load_match_details_venues(), {})
            finally:
                B.MATCH_DETAILS_DIR = old

    def test_a_real_stadium_name_still_travels(self):
        import tempfile, json as _j
        doc = _j.loads(_j.dumps(self.DOC))
        doc['venue'] = {'name_ar': 'استاد السلام', 'name_ar_source': 'source', 'name_latin': 'Al Salam Stadium'}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'y.json'), 'w', encoding='utf-8') as f:
                _j.dump(doc, f, ensure_ascii=False)
            old = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = d
            try:
                got = B.load_match_details_venues()
                self.assertEqual(got['k']['stadium_ar'], 'استاد السلام')
            finally:
                B.MATCH_DETAILS_DIR = old


class TheRoundCellShowsOnlyARoundAPageStated(unittest.TestCase):
    """Measured on the served centre at tip 27f4ea18: `round_ar` on 146 of 699 rows, and only 69 of them named the page
    the round was read off. The other 77 carried `source: unrecorded, witness: none`. A field that is
    not certain comes off the screen with its reason written where it was, because a blank reads "this match has no
    round" when the truth is that no page was recorded."""

    PAGE = {'source_url': 'https://www.ysscores.com/ar/match/5836989/Wrexham-vs-Charlton',
            'read_at_utc': '2026-12-06T01:11:48Z'}

    def test_a_round_a_page_stated_is_shown(self):
        rec = {'match_key': 'k', 'round_ar': 'الجولة 12',
               'round_ar_provenance': dict(self.PAGE, source='ys_match_page')}
        self.assertEqual(B.settle_round_line(rec), B.ROUND_NAMED)
        self.assertEqual(rec['round_ar'], 'الجولة 12')
        self.assertNotIn('round_ar_absent', rec)

    def test_a_round_nobody_can_re_check_comes_off_the_cell_and_stays_on_the_row(self):
        rec = {'match_key': 'k', 'round_ar': 'الجولة 6',
               'round_ar_provenance': {'source': 'unrecorded', 'source_label': 'match_center.json',
                                       'witness': 'none'}}
        self.assertEqual(B.settle_round_line(rec), B.ROUND_ABSENT_REMOVED)
        self.assertIsNone(rec['round_ar'])
        self.assertEqual(rec['round_ar_absent'], 'removed_unwitnessed')
        self.assertEqual(rec['round_dropped']['value'], 'الجولة 6')
        self.assertEqual(rec['round_dropped']['reason'], 'removed_unwitnessed')
        self.assertEqual(rec['round_dropped']['named_by'], 'unrecorded')
        self.assertEqual(rec['round_dropped']['source_label'], 'match_center.json')

    def test_a_row_with_no_round_keeps_the_state_the_settle_wrote(self):
        rec = {'match_key': 'k', 'round_ar_absent': 'page_has_no_round'}
        self.assertEqual(B.settle_round_line(rec), 'page_has_no_round')
        self.assertNotIn('round_dropped', rec)

    def test_a_row_with_no_state_at_all_says_not_read_not_blank(self):
        rec = {'match_key': 'k'}
        self.assertEqual(B.settle_round_line(rec), B.ROUND_NOT_READ)
        self.assertEqual(rec['round_ar_absent'], 'not_read')

    def test_the_absent_map_is_not_used_for_the_round_cell(self):
        rec = {'match_key': 'k', 'absent': {'home': 'not_probed'}}
        B.settle_round_line(rec)
        self.assertEqual(rec['absent'], {'home': 'not_probed'})

    def test_a_round_with_a_url_and_no_read_time_is_not_witnessed(self):
        rec = {'match_key': 'k', 'round_ar': 'الجولة 6',
               'round_ar_provenance': {'source': 'ys_match_page', 'source_url': 'https://x'}}
        self.assertEqual(B.settle_round_line(rec), B.ROUND_ABSENT_REMOVED)
        self.assertIsNone(rec['round_ar'])


class TheRoundComesFromAPageAndNeverFromTheRow(unittest.TestCase):
    """2026-12-10, measured on the served centre at tip 69416483: `round_ar` named a round on 69 of 699 rows while the
    filgoal match pages held a stage for 264 of them and the ysscores pages stated an Arabic round on 35 rows that drew
    nothing. The fill takes both, each with its page and the moment it was read, and it may write over a round the cell
    was about to drop for having no page - repair before removal. A round is never derived from row order or the match
    date: an invented round number is worse than no round at all."""

    def test_the_stage_is_separated_from_the_competition_before_it_is_written(self):
        self.assertEqual(B.split_filgoal_stage('الدوري السعودي للمحترفين - الأسبوع 14'), 'الأسبوع 14')
        self.assertEqual(B.split_filgoal_stage('كأس ملك إسبانيا - دور الـ 32'), 'دور الـ 32')

    def test_a_header_with_no_dash_is_not_a_stage(self):
        self.assertIsNone(B.split_filgoal_stage('دوري أبطال أوروبا'))

    def test_a_header_whose_stage_holds_another_dash_is_left_blank(self):
        self.assertIsNone(B.split_filgoal_stage('كأس العالم - دور الـ 16 - مباراة فاصلة'))

    def test_a_filgoal_stage_fills_an_empty_round_with_its_page_and_read_time(self):
        rec = {'match_key': 'k'}
        n = B.apply_filgoal_round(rec, {'stage': 'الأسبوع 14', 'as_listed': 'الدوري السعودي للمحترفين - الأسبوع 14',
                                        'source_url': 'https://www.filgoal.com/matches/380363',
                                        'read_at_utc': '2026-12-10T08:50:46Z',
                                        'source_label': 'data/filgoal_match_pages.json#380363'})
        self.assertEqual(n, 1)
        self.assertEqual(rec['round_ar'], 'الأسبوع 14')
        prov = rec['round_ar_provenance']
        self.assertEqual(prov['source'], 'filgoal_match_page')
        self.assertEqual(prov['source_url'], 'https://www.filgoal.com/matches/380363')
        self.assertEqual(prov['read_at_utc'], '2026-12-10T08:50:46Z')
        self.assertEqual(prov['as_listed'], 'الدوري السعودي للمحترفين - الأسبوع 14')
        self.assertTrue(B.round_witnessed(rec))

    def test_a_filgoal_stage_never_replaces_a_round_a_page_stated(self):
        rec = {'match_key': 'k', 'round_ar': 'الجولة 12',
               'round_ar_provenance': {'source': 'ys_match_page', 'source_url': 'https://x', 'read_at_utc': 't'}}
        self.assertEqual(B.apply_filgoal_round(rec, {'stage': 'الأسبوع 14', 'source_url': 'u', 'read_at_utc': 't',
                                                     'source_label': 'x', 'as_listed': 'x - الأسبوع 14'}), 0)
        self.assertEqual(rec['round_ar'], 'الجولة 12')

    def test_a_filgoal_stage_repairs_a_round_the_cell_was_about_to_drop(self):
        rec = {'match_key': 'k', 'round_ar': 'الجولة 6',
               'round_ar_provenance': {'source': 'unrecorded', 'source_label': 'match_center.json',
                                       'witness': 'none'}}
        n = B.apply_filgoal_round(rec, {'stage': 'مرحلة الدوري', 'as_listed': 'دوري أبطال أوروبا - مرحلة الدوري',
                                        'source_url': 'https://www.filgoal.com/matches/1',
                                        'read_at_utc': '2026-12-10T08:50:46Z', 'source_label': 'x'})
        self.assertEqual(n, 1)
        self.assertEqual(rec['round_ar'], 'مرحلة الدوري')
        self.assertEqual(rec['round_ar_previous'], 'الجولة 6')
        self.assertIn('with no page behind it', rec['round_note'])
        self.assertEqual(B.settle_round_line(rec), B.ROUND_NAMED)

    def test_the_ysscores_page_fills_a_round_the_row_does_not_draw(self):
        rec = {'match_key': 'k', 'round_ar_absent': 'not_read'}
        page = {'page_id': '5795551', 'round': 'الجولة 14 - مباراة الذهاب',
                'source_url': 'https://www.ysscores.com/ar/match/5795551/x',
                'read_at_utc': '2026-12-06T01:11:48Z'}
        self.assertEqual(B.apply_ys_page_round(rec, page), 1)
        self.assertEqual(rec['round_ar'], 'الجولة 14 (مباراة الذهاب)')
        self.assertNotIn('round_ar_absent', rec)
        prov = rec['round_ar_provenance']
        self.assertEqual(prov['source'], 'ys_match_page')
        self.assertEqual(prov['source_label'], 'channel_ys_layer.json#5795551')
        self.assertEqual(prov['as_listed'], 'الجولة 14 - مباراة الذهاب')

    def test_a_page_with_no_read_time_fills_nothing(self):
        rec = {'match_key': 'k'}
        self.assertEqual(B.apply_ys_page_round(rec, {'page_id': '1', 'round': 'الجولة 3'}), 0)
        self.assertNotIn('round_ar', rec)

    def test_the_page_index_is_the_live_layer_and_takes_the_row_as_it_stands(self):
        """The centre reads channel_ys_layer.json, not a copy of it: url verbatim, fetched_at, doubtful rows out."""
        doc = {'matches': [
            {'ys_match_id': '85338667', 'match_key': 'k1', 'url': 'https://www.ysscores.com/ar/match/85338667/x',
             'fetched_at': '2026-12-09T06:54:06Z', 'match_score': 2.0, 'round': 'الجولة 16 - مباراة الذهاب',
             'stadium': 'استاد نادي أمانة بغداد', 'referee': 'حكم ما', 'competition': 'الدوري العراقي'},
            {'ys_match_id': '6861412', 'match_key': 'k2', 'url': 'https://www.ysscores.com/ar/match/6861412/x',
             'fetched_at': '2026-12-09T07:00:00Z', 'match_score': 1.47, 'stadium': 'ملاعب أكاديمية أسباير'},
            {'ys_match_id': '6860821', 'match_key': 'k3', 'url': 'https://www.ysscores.com/ar/match/6860821/x',
             'fetched_at': '2026-12-09T07:01:00Z', 'match_score': 1.4, 'stadium': 'ملاعب أكاديمية أسباير'},
            {'ys_match_id': '77', 'match_key': 'k4', 'url': 'https://www.ysscores.com/ar/match/77/x',
             'stadium': 'استاد بلا وقت قراية'},
        ]}
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, 'channel_ys_layer.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False)
            kept = B.YS_CHANNEL_LAYER
            B.YS_CHANNEL_LAYER = path
            try:
                pages = B.load_ys_match_pages()
            finally:
                B.YS_CHANNEL_LAYER = kept
        self.assertEqual(sorted(pages), ['85338667'])
        page = pages['85338667']
        self.assertEqual(page['source_url'], 'https://www.ysscores.com/ar/match/85338667/x')
        self.assertEqual(page['read_at_utc'], '2026-12-09T06:54:06Z')
        self.assertEqual(page['round'], 'الجولة 16 - مباراة الذهاب')
        self.assertEqual(page['comp'], 'الدوري العراقي')
        self.assertEqual(page['stadium'], 'استاد نادي أمانة بغداد')

    def test_the_frozen_copy_witnesses_a_round_with_a_file_and_a_stamp_and_no_url(self):
        """Pipeline parent 2026-12-10: the frozen ys_match_page.json is kept for the round and the stadium, which do
        not change, and never for the referee. Its read has a file and a stamp and no url - a url built from its page
        id opens another match - so the witness rule has to accept that pair, and only with a read time."""
        rec = {'round_ar': 'الجولة 16 - مباراة الذهاب',
               'round_ar_provenance': {'source': 'ys_match_page', 'source_label': 'ys_match_page.json#123 (frozen_2026-12-06)',
                                       'read_at_utc': '2026-12-06T01:11:48Z', 'as_listed': 'الجولة 16 - مباراة الذهاب'}}
        self.assertTrue(B.round_witnessed(rec))
        self.assertEqual(B.settle_round_line(rec), B.ROUND_NAMED)
        rec['round_ar_provenance'].pop('read_at_utc')
        self.assertFalse(B.round_witnessed(rec), 'a file name with no read time is still not a witness')

    def test_the_frozen_loader_states_each_pages_own_read_and_skips_a_page_without_one(self):
        """Pipeline parent 2026-12-10 (15:13): the file's one `generated_at` is not any page's read time.

        The stamp belongs to the run that wrote the file; taking it as every page's read made a re-read of one page
        move the read time of all of them, which is the witness being a stamp again. Each page now states the read
        that produced it, and a page that states none is not an entry at all.
        """
        doc = {'generated_at': '2026-12-06T01:11:48Z',
               'pages': {'123': {'round': 'الجولة 16 - مباراة الذهاب', 'stadium': 'استاد', 'referee': 'حكم',
                                 'read_at_utc': '2026-12-10T12:59:59Z',
                                 'read_url': 'https://www.ysscores.com/ar/match/123/x'},
                         '456': {'round': 'الجولة 3', 'stadium': 'استاد'}}}
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, 'ys_match_page.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False)
            kept = B.YS_FROZEN_MATCH_PAGE
            B.YS_FROZEN_MATCH_PAGE = path
            try:
                pages = B.load_frozen_ys_match_pages()
            finally:
                B.YS_FROZEN_MATCH_PAGE = kept
        page = pages['123']
        self.assertEqual(page['read_at_utc'], '2026-12-10T12:59:59Z',
                         'the read time is the page\'s own, not the file\'s stamp')
        self.assertEqual(page['source_url'], 'https://www.ysscores.com/ar/match/123/x')
        self.assertEqual(page['page_source'], 'frozen_2026-12-10')
        self.assertEqual(B.round_source_label(page), 'ys_match_page.json#123 (frozen_2026-12-10)')
        self.assertEqual(B.round_source_label({'page_id': '9', 'page_source': 'live'}),
                         'channel_ys_layer.json#9')
        self.assertNotIn('456', pages, 'a page with no read time of its own witnesses nothing')

    def test_a_drop_the_row_later_made_good_does_not_stay_on_the_row(self):
        """A row that dropped a round for want of a witness and then drew the same words off a page must not keep the
        drop record: it would say "no witness" about a value that now has one (37 rows did at 2737b7f9)."""
        rec = {'match_key': 'k', 'round_ar': 'الجولة 6',
               'round_dropped': {'reason': 'removed_unwitnessed', 'value': 'الجولة 6', 'named_by': 'unrecorded'},
               'round_ar_provenance': {'source': 'ys_match_page', 'read_at_utc': '2026-12-10T12:59:59Z',
                                       'source_url': 'https://www.ysscores.com/ar/match/5836989/x'}}
        self.assertEqual(B.settle_round_line(rec), B.ROUND_NAMED)
        self.assertNotIn('round_dropped', rec)
        rec2 = {'match_key': 'k2', 'round_ar': 'الجولة 7',
                'round_dropped': {'reason': 'removed_unwitnessed', 'value': 'الجولة 6', 'named_by': 'unrecorded'},
                'round_ar_provenance': {'source': 'ys_match_page', 'read_at_utc': '2026-12-10T12:59:59Z',
                                        'source_url': 'https://www.ysscores.com/ar/match/5836989/x'}}
        self.assertEqual(B.settle_round_line(rec2), B.ROUND_NAMED)
        self.assertEqual(rec2['round_dropped']['value'], 'الجولة 6',
                         'a different round that was dropped is still recorded')

    def test_the_loader_counts_a_header_it_could_not_split(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, 'fg.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'matches': {
                    'a': {'competition_round_ar': 'الدوري السعودي للمحترفين - الأسبوع 14',
                          'source_url': 'https://www.filgoal.com/matches/1', 'read_at_utc': 't',
                          'filgoal_match_id': '1'},
                    'b': {'competition_round_ar': 'كأس العالم - دور الـ 16 - مباراة',
                          'source_url': 'https://www.filgoal.com/matches/2', 'read_at_utc': 't'},
                    'c': {'competition_round_ar': 'دوري أبطال أوروبا',
                          'source_url': 'https://www.filgoal.com/matches/3', 'read_at_utc': 't'},
                }}, f, ensure_ascii=False)
            old = B.FILGOAL_PAGES
            B.FILGOAL_PAGES = path
            try:
                rounds, ambiguous = B.load_filgoal_rounds()
            finally:
                B.FILGOAL_PAGES = old
        self.assertEqual(sorted(rounds), ['a'])
        self.assertEqual(rounds['a']['stage'], 'الأسبوع 14')
        self.assertEqual(ambiguous, 2)

    def test_the_absent_map_is_not_used_by_the_fill(self):
        rec = {'match_key': 'k', 'absent': {'home': 'not_probed'}}
        B.apply_filgoal_round(rec, {'stage': 'الأسبوع 14', 'as_listed': 'x - الأسبوع 14', 'source_url': 'u',
                                    'read_at_utc': 't', 'source_label': 'x'})
        self.assertEqual(rec['absent'], {'home': 'not_probed'})
