"""A referee publishes with the page it was read off, and a blank says which kind of blank it is.

Measured on the served centre at tip 5414d06 (699 rows): 307 rows carried a referee and
28 of those carried the page and the read time; 263 carried a label naming a file and nothing a reader could
re-check, and 16 carried neither. The files that gave those names carried the page all along - match_venue_ref.json
has source_url + read_at_utc on all 329 of its rows, match_live.json on all 174 of its referee rows, and
channel_ys_layer.json a url + fetched_at per page - so the fix is to carry the proof with the name, and to stop
publishing a name whose proof is nowhere.

The rule the owner set: a referee that is not certain is marked `removed_unwitnessed` and taken off the screen, not
left blank, because a blank reads "this match has no referee" when the truth is "nobody knows".
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

PAGE = {'source_url': 'https://www.ysscores.com/ar/match/5836989/Wrexham-vs-Charlton',
        'read_at_utc': '2026-12-08T06:05:09Z'}


class TheWitnessTravelsWithTheName(unittest.TestCase):

    def test_a_name_written_from_a_page_carries_that_page_and_its_read_time(self):
        rec = {}
        B.set_venue_name(rec, 'referee_ar', 'لويس سميث', 'venue_ref', 'data/match_venue_ref.json',
                         witness=dict(PAGE, name_source='generated'))
        prov = rec['referee_ar_provenance']
        self.assertEqual(prov['source_url'], PAGE['source_url'])
        self.assertEqual(prov['read_at_utc'], PAGE['read_at_utc'])
        self.assertEqual(prov['name_source'], 'generated')
        self.assertTrue(B.referee_witnessed(rec))

    def test_a_row_that_already_holds_the_name_gets_its_witness_lifted(self):
        rec = {'referee_ar': 'لويس سميث',
               'referee_ar_provenance': {'source': 'live_lane', 'source_label': 'match_live.json'}}
        B.set_venue_name(rec, 'referee_ar', 'لويس سميث', 'live_lane', 'match_live.json', witness=PAGE)
        self.assertEqual(rec['referee_ar_provenance']['source_url'], PAGE['source_url'])
        self.assertEqual(rec['referee_ar_provenance']['read_at_utc'], PAGE['read_at_utc'])

    def test_another_lanes_page_does_not_become_this_names_proof(self):
        rec = {'referee_ar': 'لويس سميث',
               'referee_ar_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
        B.set_venue_name(rec, 'referee_ar', 'لويس سميث', 'live_lane', 'match_live.json', witness=PAGE)
        self.assertNotIn('source_url', rec['referee_ar_provenance'])
        self.assertFalse(B.referee_witnessed(rec))

    def test_a_label_alone_is_not_a_witness(self):
        rec = {'referee_ar': 'لويس سميث',
               'referee_ar_provenance': {'source': 'venue_ref', 'source_label': 'data/match_venue_ref.json'}}
        self.assertFalse(B.referee_witnessed(rec))

    def test_the_ys_layer_row_gives_the_name_its_page(self):
        rec = {}
        B.apply_ys_ref(rec, {'referee': 'لويس سميث', 'url': PAGE['source_url'],
                             'fetched_at': PAGE['read_at_utc']})
        self.assertEqual(rec['referee_ar'], 'لويس سميث')
        self.assertEqual(rec['referee_ar_provenance']['source_url'], PAGE['source_url'])
        self.assertEqual(rec['referee_ar_provenance']['read_at_utc'], PAGE['read_at_utc'])

    def test_a_plain_string_still_fills_a_referee(self):
        rec = {}
        self.assertEqual(B.apply_ys_ref(rec, 'دانييلي دوفيري'), 1)
        self.assertEqual(rec['referee_ar'], 'دانييلي دوفيري')


class TheNameWithoutAPageComesOff(unittest.TestCase):

    def test_an_unwitnessed_name_stays_because_the_centre_publishes_it(self):
        # The centre's own published value wins; a missing page in the record is a gap, not a reason
        # to take a real name off the card
        rec = {'match_key': 'k', 'referee_ar': 'كيرستي دوولي',
               'referee_ar_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
        self.assertEqual(B.settle_referee(rec), 'unwitnessed_kept')
        self.assertEqual(rec['referee_ar'], 'كيرستي دوولي')
        self.assertEqual(rec['referee_ar_provenance']['witness'], 'none')
        self.assertTrue(rec['referee_ar_unwitnessed'])
        self.assertNotIn('referee_dropped', rec)
        self.assertNotIn('referee_ar_absent', rec)

    def test_a_name_with_no_provenance_at_all_also_stays(self):
        rec = {'match_key': 'k', 'referee_ar': 'كيرستي دوولي'}
        B.settle_referee(rec)
        self.assertEqual(rec['referee_ar'], 'كيرستي دوولي')
        self.assertTrue(rec['referee_ar_unwitnessed'])
        self.assertEqual(rec['referee_ar_provenance']['witness'], 'none')

    def test_a_witnessed_name_stays_and_clears_a_stale_state(self):
        rec = {'match_key': 'k', 'referee_ar': 'لويس سميث',
               'referee_ar_provenance': dict(PAGE, source='venue_ref'), 'referee_ar_absent': 'not_read'}
        self.assertEqual(B.settle_referee(rec), 'witnessed')
        self.assertEqual(rec['referee_ar'], 'لويس سميث')
        self.assertNotIn('absent', rec)

    def test_a_kept_name_does_not_take_the_goals_record_with_it(self):
        rec = {'match_key': 'k', 'referee_ar': 'كيرستي دوولي',
               'absent': {'goals_incomplete': {'expected': 3, 'found': 2}}}
        B.settle_referee(rec)
        self.assertEqual(rec['absent']['goals_incomplete'], {'expected': 3, 'found': 2})
        self.assertEqual(sorted(rec['absent']), ['goals_incomplete'])


class AnEmptyRefereeSaysWhichEmptyItIs(unittest.TestCase):

    def test_no_page_read_is_not_read(self):
        rec = {'match_key': 'k'}
        self.assertEqual(B.settle_referee(rec), B.REFEREE_NOT_READ)
        self.assertEqual(rec['referee_ar_absent'], 'not_read')

    def test_a_page_that_names_no_referee_says_so(self):
        rec = {'match_key': 'k'}
        self.assertEqual(B.settle_referee(rec, [{'referee': None, 'source_url': 'u', 'read_at_utc': 't'}]),
                         B.REFEREE_PAGE_HAS_NONE)
        self.assertEqual(rec['referee_ar_absent'], 'sources_read_none_named_one')

    def test_a_latin_name_is_not_an_arabic_name(self):
        rec = {'match_key': 'k'}
        self.assertEqual(B.settle_referee(rec, [{'referee': 'Lewis Smith'}]), B.REFEREE_LATIN_ONLY)
        self.assertEqual(rec['referee_ar_absent'], 'named_in_latin_only')

    def test_a_page_naming_him_in_arabic_while_the_row_is_empty_stays_not_read(self):
        # the page has the name and the row does not: that is a fill path that did not reach the row, not a fact
        # about the match, so it must not be written as "the page has no referee"
        rec = {'match_key': 'k'}
        self.assertEqual(B.settle_referee(rec, [{'referee': 'لويس سميث', 'url': 'u', 'fetched_at': 't'}]),
                         B.REFEREE_NOT_READ)


class TheGuardReadsTheDropAsJustified(unittest.TestCase):

    def test_a_name_the_centre_publishes_is_not_a_drop_the_guard_has_to_excuse(self):
        prev = [{'match_key': 'k', 'referee_ar': 'كيرستي دوولي'}]
        rec = {'match_key': 'k', 'referee_ar': 'كيرستي دوولي'}
        B.settle_referee(rec)
        # nothing was dropped, so the guard has nothing to account for and the row publishes as it is
        B.guard_fields([rec], prev)
        self.assertEqual(rec['referee_ar'], 'كيرستي دوولي')

    def test_a_row_that_loses_it_silently_does_stop_the_publish(self):
        prev = [{'match_key': 'k', 'referee_ar': 'كيرستي دوولي'}]
        rec = {'match_key': 'k', 'referee_ar': None}
        with self.assertRaises(ValueError):
            B.guard_fields([rec], prev)


if __name__ == '__main__':
    unittest.main()


class TheAbsentMapIsForGoalsOnly(unittest.TestCase):
    """`absent` on a match row holds the goals vocabulary and nothing else. A referee
    state written there is what took the goals read down in the gate, so the referee has its own field."""

    def test_a_row_with_no_referee_carries_no_absent_key(self):
        rec = {'match_key': 'k'}
        B.settle_referee(rec)
        self.assertNotIn('absent', rec)
        self.assertEqual(rec['referee_ar_absent'], B.REFEREE_NOT_READ)

    def test_a_kept_unwitnessed_name_leaves_the_absent_map_alone(self):
        rec = {'match_key': 'k', 'referee_ar': 'كيرستي دوولي',
               'referee_ar_provenance': {'source': 'match_channels'}}
        B.settle_referee(rec)
        self.assertNotIn('absent', rec)
        self.assertEqual(rec['referee_ar'], 'كيرستي دوولي')

    def test_a_witnessed_name_clears_the_state(self):
        rec = {'match_key': 'k', 'referee_ar': 'لويس سميث', 'referee_ar_absent': 'not_read',
               'referee_ar_provenance': dict(PAGE)}
        self.assertEqual(B.settle_referee(rec), 'witnessed')
        self.assertNotIn('referee_ar_absent', rec)


class TheRefereeCellShowsOnlyANameAPageStated(unittest.TestCase):
    """The cell the app draws is `referee_ar`. Measured at tip 527f5b4b: a name on 191 of 699 rows, 164 of them with
    the page and the read time behind the name, 27 with nothing a reader could re-check, and 0 built by rule. The
    owner's rule for the screen: a name that is not certain comes off, and so does a name built by rule, because a
    blank cell reads "this match has no referee" when the truth is that nobody knows."""

    def test_a_name_a_page_stated_is_shown(self):
        rec = {'match_key': 'k', 'referee_ar': 'لويس سميث', 'referee_ar_provenance': dict(PAGE, source='live_lane')}
        B.settle_referee(rec)
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_NAMED)
        self.assertEqual(rec['referee_ar'], 'لويس سميث')
        self.assertNotIn('referee_ar_absent', rec)

    def test_a_name_with_no_page_behind_it_comes_off_the_cell_and_stays_on_the_row(self):
        rec = {'match_key': 'k', 'referee_ar': 'عمر العلي',
               'referee_ar_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
        B.settle_referee(rec)
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_ABSENT_REMOVED)
        self.assertIsNone(rec['referee_ar'])
        self.assertEqual(rec['referee_ar_absent'], 'removed_unwitnessed')
        self.assertEqual(rec['referee_dropped']['value'], 'عمر العلي')
        self.assertEqual(rec['referee_dropped']['reason'], 'removed_unwitnessed')
        self.assertEqual(rec['referee_dropped']['named_by'], 'match_channels')
        self.assertEqual(rec['referee_dropped']['provenance']['source_label'], 'match_channels.json')

    def test_a_name_built_by_rule_is_never_shown_even_with_a_page(self):
        rec = {'match_key': 'k', 'referee_ar': 'فيكتور مانويل ريفاس',
               'referee_ar_provenance': dict(PAGE, source='venue_ref', name_source='generated'),
               'referee_latin': 'Victor Manuel Rivas'}
        B.settle_referee(rec)
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_ABSENT_GENERATED)
        self.assertIsNone(rec['referee_ar'])
        self.assertEqual(rec['referee_ar_absent'], 'removed_generated')
        self.assertEqual(rec['referee_dropped']['value'], 'فيكتور مانويل ريفاس')
        self.assertEqual(rec['referee_dropped']['reason'], 'generated_name_not_published')

    def test_a_generated_name_kept_for_want_of_a_latin_alternative_is_still_not_shown(self):
        rec = {'match_key': 'k', 'referee_ar': 'فيكتور مانويل ريفاس',
               'referee_ar_provenance': dict(PAGE, source='venue_ref', name_source='generated'),
               'referee_generated_kept': 'no_latin_on_the_row'}
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_ABSENT_GENERATED)
        self.assertIsNone(rec['referee_ar'])

    def test_a_row_a_guard_already_emptied_says_generated_not_blank(self):
        rec = {'match_key': 'k', 'referee_ar': 'فيكتور مانويل ريفاس',
               'referee_ar_provenance': dict(PAGE, name_source='generated'), 'referee_latin': 'Victor Manuel Rivas'}
        B.settle_referee(rec)
        B.drop_generated_referee(rec)
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_ABSENT_GENERATED)
        self.assertEqual(rec['referee_ar_absent'], 'removed_generated')

    def test_a_row_with_no_name_keeps_the_state_the_settle_wrote(self):
        rec = {'match_key': 'k'}
        B.settle_referee(rec)
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_NOT_READ)
        self.assertEqual(rec['referee_ar_absent'], B.REFEREE_NOT_READ)
        self.assertNotIn('referee_dropped', rec)

    def test_the_absent_map_is_not_used_for_the_referee_cell(self):
        rec = {'match_key': 'k', 'absent': {'home': 'not_probed'}}
        B.settle_referee(rec)
        B.settle_referee_line(rec)
        self.assertEqual(rec['absent'], {'home': 'not_probed'})


class TheDetailsLaneFillsARefereeOnlyWithThePageBehindIt(unittest.TestCase):
    """16 rows at tip 527f5b4b carried no referee in the centre while match_details held a page-stated Arabic name for
    them. The carry fills an empty field and never replaces a name the centre publishes, and a name the details row
    does not tie to a page is not carried at all - the centre would only take it off the card again."""

    def _details(self, tmpdir, key, name_ar, name_ar_source='source', prov=None):
        doc = {'match_key': key, 'referee': {'name_ar': name_ar, 'name_ar_source': name_ar_source}}
        if prov is not None:
            doc['referee']['provenance'] = {'name_ar': prov}
        path = os.path.join(tmpdir, key.replace('|', '_').replace(':', '') + '.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)
        return path

    def test_a_page_stated_name_with_its_page_is_carried(self):
        with tempfile.TemporaryDirectory() as td:
            self._details(td, 'k1', 'صبحي العمراوي',
                          prov={'source': 'filgoal match page', 'source_url': 'https://www.filgoal.com/matches/376069',
                                'read_at_utc': '2026-12-08T06:59:15Z'})
            old = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = td
            try:
                got = B.load_match_details_referees()
            finally:
                B.MATCH_DETAILS_DIR = old
        self.assertEqual(sorted(got), ['k1'])
        self.assertEqual(got['k1']['referee_ar'], 'صبحي العمراوي')
        self.assertEqual(got['k1']['source_url'], 'https://www.filgoal.com/matches/376069')
        self.assertEqual(got['k1']['read_at_utc'], '2026-12-08T06:59:15Z')

    def test_a_stated_name_with_no_page_is_not_carried(self):
        with tempfile.TemporaryDirectory() as td:
            self._details(td, 'k2', 'عبدالحكيم ناصر')  # stated, no provenance at all
            old = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = td
            try:
                got = B.load_match_details_referees()
            finally:
                B.MATCH_DETAILS_DIR = old
        self.assertEqual(got, {})

    def test_a_generated_name_is_not_carried(self):
        with tempfile.TemporaryDirectory() as td:
            self._details(td, 'k3', 'فيكتور مانويل ريفاس', name_ar_source='generated',
                          prov={'source_url': 'https://www.fotmob.com/match/1',
                                'read_at_utc': '2026-12-06T21:24:26Z'})
            old = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = td
            try:
                got = B.load_match_details_referees()
            finally:
                B.MATCH_DETAILS_DIR = old
        self.assertEqual(got, {})

    def test_the_carry_fills_an_empty_field_with_the_page_and_the_read_time(self):
        rec = {'match_key': 'k'}
        n = B.apply_details_referee(rec, {'referee_ar': 'صبحي العمراوي', 'source_url': 'https://www.filgoal.com/matches/376069',
                                          'read_at_utc': '2026-12-08T06:59:15Z', 'source_label': 'match_details/x.json'})
        self.assertEqual(n, 1)
        self.assertEqual(rec['referee_ar'], 'صبحي العمراوي')
        prov = rec['referee_ar_provenance']
        self.assertEqual(prov['source'], 'match_details')
        self.assertEqual(prov['source_url'], 'https://www.filgoal.com/matches/376069')
        self.assertEqual(prov['read_at_utc'], '2026-12-08T06:59:15Z')
        self.assertTrue(B.referee_witnessed(rec))

    def test_the_carry_never_replaces_a_name_the_centre_publishes(self):
        rec = {'match_key': 'k', 'referee_ar': 'أمين عمر',
               'referee_ar_provenance': dict(PAGE, source='live_lane')}
        n = B.apply_details_referee(rec, {'referee_ar': 'صبحي العمراوي', 'source_url': 'u', 'read_at_utc': 't',
                                          'source_label': 'match_details/x.json'})
        self.assertEqual(n, 0)
        self.assertEqual(rec['referee_ar'], 'أمين عمر')
        self.assertEqual(rec['referee_ar_provenance']['source'], 'live_lane')

    def test_the_carry_refuses_a_latin_string(self):
        rec = {'match_key': 'k'}
        n = B.apply_details_referee(rec, {'referee_ar': 'Sabhi El Omrawy', 'source_url': 'u', 'read_at_utc': 't',
                                          'source_label': 'match_details/x.json'})
        self.assertEqual(n, 0)
        self.assertNotIn('referee_ar', rec)

    def test_the_carry_does_not_overwrite_a_name_from_a_lane_the_rank_table_does_not_list(self):
        rec = {'match_key': 'k', 'referee_ar': 'ديفيد ماسا',
               'referee_ar_provenance': {'source': '365scores', 'source_label': '365scores'}}
        n = B.apply_details_referee(rec, {'referee_ar': 'اسم تاني', 'source_url': 'u', 'read_at_utc': 't',
                                          'source_label': 'match_details/x.json'})
        self.assertEqual(n, 0)
        self.assertEqual(rec['referee_ar'], 'ديفيد ماسا')
        self.assertEqual(rec['referee_ar_provenance']['source'], '365scores')



class TheCellIsRepairedAfterAnUnwitnessedNameComesOff(unittest.TestCase):
    """The details fill runs before the settle, so it saw the field occupied and skipped it; the page-stated name
    then had nowhere to land and the row served `removed_unwitnessed` for a fixture whose page named the referee.

    Measured on the served centre at tip 153a33a1 (699 rows): 27 rows carried `removed_unwitnessed` and 9 of them had
    a source-stated Arabic referee in match_details with the page and the read time behind it. The repair is the same
    one the round cell takes: the page's name goes on the cell, and what came off stays on the row.
    """

    def test_the_page_stated_name_lands_and_what_came_off_stays(self):
        rec = {'match_key': 'k', 'referee_ar': 'دافيدي ماسا',
               'referee_ar_provenance': {'source': 'channel_ys_layer', 'source_label': 'channel_ys_layer.json'}}
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_ABSENT_REMOVED)
        dr = {'referee_ar': 'ديفيد ماسا', 'source_url': PAGE['source_url'], 'read_at_utc': PAGE['read_at_utc'],
              'source_label': 'match_details/x.json'}
        self.assertEqual(B.apply_details_referee(rec, dr), 1)
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_NAMED)
        self.assertEqual(rec['referee_ar'], 'ديفيد ماسا')
        self.assertEqual(rec['referee_dropped']['value'], 'دافيدي ماسا')
        self.assertEqual(rec['referee_ar_provenance']['source_url'], PAGE['source_url'])
        self.assertEqual(rec['referee_ar_provenance']['read_at_utc'], PAGE['read_at_utc'])

    def test_the_loader_never_offers_a_details_name_with_no_page(self):
        # the repair can only put a name on the cell when the details row records the page it was read off: the
        # loader drops every other shape, so a name with no page never reaches the row at all.
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, 'a.json'), 'w', encoding='utf-8') as f:
                json.dump({'match_key': 'k1', 'referee': {'name_ar': 'ديفيد ماسا', 'name_ar_source': 'source',
                                                          'provenance': {'name_ar': {'source': 'filgoal match page',
                                                                                     'source_url': None,
                                                                                     'read_at_utc': None}}}}, f,
                          ensure_ascii=False)
            with open(os.path.join(td, 'b.json'), 'w', encoding='utf-8') as f:
                json.dump({'match_key': 'k2', 'referee': {'name_ar': 'ديفيد ماسا', 'name_ar_source': 'source',
                                                          'provenance': {'name_ar': dict(
                                                              {'source': 'filgoal match page'}, **PAGE)}}}, f,
                          ensure_ascii=False)
            old_dir = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = td
            try:
                got = B.load_match_details_referees()
            finally:
                B.MATCH_DETAILS_DIR = old_dir
        self.assertNotIn('k1', got)
        self.assertEqual(got['k2']['referee_ar'], 'ديفيد ماسا')
        self.assertEqual(got['k2']['source_url'], PAGE['source_url'])


class TheLatinNameDrawsWhenTheArabicIsNotThere(unittest.TestCase):
    """One rule for the stadium and the referee (LATIN_FALLBACK_FIELDS): Arabic first, the Latin in its own field with
    the page behind it, and a row with neither says which empty it is.

    Measured on the served centre at tip 153a33a1 (699 rows): 131 rows drew a Latin referee and 337 said `not_read`,
    while match_details held a page-witnessed Latin name for 24 of those and 22 rows that had lost their Arabic name
    still carried the Latin one.
    """

    def test_a_latin_name_lands_in_its_own_field_with_its_page(self):
        rec = {'match_key': 'k'}
        dr = {'name_latin': 'Simon Hooper', 'source_url': PAGE['source_url'], 'read_at_utc': PAGE['read_at_utc'],
              'source_label': 'match_details/x.json'}
        self.assertEqual(B.apply_details_referee_latin(rec, dr), 1)
        self.assertEqual(rec['referee_latin'], 'Simon Hooper')
        self.assertEqual(rec['referee_latin_provenance']['source_url'], PAGE['source_url'])
        self.assertNotIn('referee_ar', rec)

    def test_the_arabic_name_is_never_replaced_by_the_latin_one(self):
        rec = {'match_key': 'k', 'referee_ar': 'سيمون هوبر',
               'referee_ar_provenance': {'source': 'venue_ref', 'source_url': PAGE['source_url'],
                                         'read_at_utc': PAGE['read_at_utc']}}
        dr = {'name_latin': 'Simon Hooper', 'source_url': PAGE['source_url'], 'read_at_utc': PAGE['read_at_utc']}
        self.assertEqual(B.apply_details_referee_latin(rec, dr), 0)
        self.assertEqual(rec['referee_ar'], 'سيمون هوبر')
        self.assertNotIn('referee_latin', rec)

    def test_a_latin_name_the_row_already_holds_is_not_replaced(self):
        rec = {'match_key': 'k', 'referee_latin': 'S. Hooper',
               'referee_latin_provenance': {'source': 'venue_ref', 'source_url': 'https://x/1',
                                            'read_at_utc': '2026-12-08T00:00:00Z'}}
        self.assertEqual(B.apply_details_referee_latin(rec, {'name_latin': 'Simon Hooper',
                                                             'source_url': PAGE['source_url'],
                                                             'read_at_utc': PAGE['read_at_utc']}), 0)
        self.assertEqual(rec['referee_latin'], 'S. Hooper')

    def test_a_latin_name_with_no_page_is_not_carried(self):
        self.assertEqual(B.apply_details_referee_latin({'match_key': 'k'}, {'name_latin': 'Simon Hooper',
                                                                           'source_label': 'match_details/x.json'}), 0)

    def test_a_name_that_comes_off_leaves_the_latin_one_drawing(self):
        rec = {'match_key': 'k', 'referee_ar': 'سيمون هوبر',
               'referee_ar_provenance': {'source': 'channel_ys_layer', 'source_label': 'channel_ys_layer.json'},
               'referee_latin': 'Simon Hooper',
               'referee_latin_provenance': {'source': 'venue_ref', 'source_url': PAGE['source_url'],
                                            'read_at_utc': PAGE['read_at_utc']}}
        self.assertEqual(B.settle_referee_line(rec), B.REFEREE_LATIN_ONLY)
        self.assertEqual(rec['referee_dropped']['value'], 'سيمون هوبر')
        self.assertIsNone(rec['referee_ar'])
        self.assertEqual(rec['referee_latin'], 'Simon Hooper')

    def test_a_row_with_neither_name_says_which_empty_it_is(self):
        rec = {'match_key': 'k'}
        B.settle_referee_line(rec)
        self.assertEqual(rec['referee_ar_absent'], B.REFEREE_NOT_READ)
        self.assertNotIn('referee_ar', rec)

    def test_the_loader_drops_a_latin_name_with_no_page(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, 'a.json'), 'w', encoding='utf-8') as f:
                json.dump({'match_key': 'k1', 'referee': {'name_latin': 'Simon Hooper',
                                                          'provenance': {'name_latin': {'source': 'FotMob'}}}}, f)
            with open(os.path.join(td, 'b.json'), 'w', encoding='utf-8') as f:
                json.dump({'match_key': 'k2', 'referee': {'name_latin': 'Simon Hooper',
                                                          'provenance': {'name_latin': dict(
                                                              {'source': 'FotMob match page'}, **PAGE)}}}, f)
            old_dir = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = td
            try:
                got = B.load_match_details_referee_latin()
            finally:
                B.MATCH_DETAILS_DIR = old_dir
        self.assertNotIn('k1', got)
        self.assertEqual(got['k2']['name_latin'], 'Simon Hooper')
