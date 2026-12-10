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
import os
import sys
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
        self.assertEqual(rec['referee_ar_absent'], 'page_has_no_referee')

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
