"""The pass that grows the map from the evidence the resolver already recorded.

Every case below is a shape the 2026-12-10 run actually produced: a club the page names in another word order,
three clubs called Bournemouth, a fixture with no 365 page at all, and a page that names a club the Arabic
search never returned.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts', 'lineups_lane'))
import ss_alias_grow as grow  # noqa: E402

CENTRE = {
    'k1': {'match_key': 'k1', 'channel_provenance': {
        'source_url': 'https://www.ysscores.com/ar/match/5996779/Petrol-Asyut-vs-Zed-FC'}},
    'k2': {'match_key': 'k2', 'channel_provenance': {
        'source_url': 'https://www.ysscores.com/ar/match/5795555/Arsenal-FC-vs-AFC-Bournemouth'}},
    'k3': {'match_key': 'k3', 'commentator_provenance': {
        'source_url': 'https://www.ysscores.com/ar/match/6112343/Omonia-Nicosia-vs-Celtic-FC'}},
}


def row(k, h, a, refused_h=None, refused_a=None, ambig_h=None, ambig_a=None, how='name-went-to-another-club'):
    return {'k': k, 'h': h, 'a': a, 'comp': 'x', 'how': how,
            'refused_h': refused_h or [], 'refused_a': refused_a or [],
            'ambig_h': ambig_h or [], 'ambig_a': ambig_a or []}


class TheWitnessDecides(unittest.TestCase):
    def test_a_page_in_another_word_order_is_the_same_club(self):
        rows = [row('k1', 'بترول أسيوط', 'زد',
                    refused_h=[{'id': 370883, 'name': 'Asyut Petroleum SC', 'ar': 'أسيوط بتروليوم إس سي'}])]
        applied, queued, empty, unasked = grow.grow(rows, CENTRE, {})
        self.assertEqual([(e['name_ar'], e['id']) for e in applied], [('بترول أسيوط', 370883)])
        self.assertEqual(queued, [])
        self.assertEqual(empty, [])

    def test_the_entry_carries_the_page_it_came_from(self):
        rows = [row('k1', 'بترول أسيوط', 'زد',
                    refused_h=[{'id': 370883, 'name': 'Asyut Petroleum SC', 'ar': 'أسيوط بتروليوم إس سي'}])]
        applied, _, _, _ = grow.grow(rows, CENTRE, {})
        self.assertIn('Petrol-Asyut', applied[0]['witness']['page'])
        self.assertEqual(applied[0]['witness']['type'], 'match_page')

    def test_two_clubs_the_page_cannot_tell_apart_wait_for_their_fixtures(self):
        """بورنموث: the page says AFC Bournemouth and three candidates are called Bournemouth in England. The
        witness that decides is each candidate's own league, which this pass does not fetch."""
        rows = [row('k2', 'بورنموث', 'أرسنال', refused_h=[
            {'id': 60, 'name': 'Bournemouth', 'ar': 'بورنموث'},
            {'id': 57911, 'name': 'Bournemouth', 'ar': 'بورنموث'}])]
        applied, queued, empty, unasked = grow.grow(rows, CENTRE, {})
        self.assertEqual(applied, [])
        self.assertEqual([q['wanted'] for q in queued], ['club_fixtures'])
        self.assertEqual(empty, [])

    def test_no_page_is_left_empty_and_recorded(self):
        """بئر السبع and بافوس have no 365 page in our own data. Empty and recorded beats a pick."""
        rows = [row('k9', 'بئر السبع', 'x',
                    refused_h=[{'id': 5202, 'name': "Hapoel Be'er Sheva", 'ar': 'ه. بئر السبع'},
                               {'id': 36273, 'name': 'Maccabi Beer Sheva', 'ar': 'م بئر السبع'}])]
        applied, queued, empty, unasked = grow.grow(rows, CENTRE, {})
        self.assertEqual(applied, [])
        self.assertEqual(queued, [])
        self.assertEqual([e['verdict'] for e in empty], ['no_witness'])

    def test_a_page_naming_a_club_the_search_missed_is_a_search_not_a_guess(self):
        """Celtic: the page says Celtic-FC and the Arabic search never returned it, so the entry comes from
        searching the Latin name. The pass records that as the next step instead of picking a candidate."""
        rows = [row('k3', 'سيلتك', 'نيقوسيا',
                    refused_h=[{'id': 1272670, 'name': 'Lajee Celtic', 'ar': 'لاجئ سيلتك'}])]
        applied, queued, empty, unasked = grow.grow(rows, CENTRE, {})
        self.assertEqual(applied, [])
        self.assertEqual([q['wanted'] for q in queued], ['search_by_latin_name'])
        self.assertIn('Celtic', queued[0]['witness']['page'])

    def test_a_row_whose_search_never_answered_decides_nothing(self):
        """could_not_ask is not source_has_no_entry: a 403 says nothing about the source, so the name goes in its
        own bucket and the map is not touched."""
        r = row('k1', 'بترول أسيوط', 'زد',
                refused_h=[{'id': 370883, 'name': 'Asyut Petroleum SC', 'ar': 'أسيوط بتروليوم إس سي'}])
        r['state_h'] = 'unreachable'
        applied, queued, empty, unasked = grow.grow([r], CENTRE, {})
        self.assertEqual((applied, queued, empty), ([], [], []))
        self.assertEqual([u['name_ar'] for u in unasked], ['بترول أسيوط'])
        # a payload written before the rename says could_not_ask; it must route the same way
        r['state_h'] = 'could_not_ask'
        self.assertEqual(len(grow.grow([r], CENTRE, {})[3]), 1)

    def test_a_name_already_mapped_is_not_touched(self):
        rows = [row('k1', 'بترول أسيوط', 'زد',
                    refused_h=[{'id': 370883, 'name': 'Asyut Petroleum SC', 'ar': 'أسيوط بتروليوم إس سي'}])]
        applied, _, _, _ = grow.grow(rows, CENTRE, {'بترول أسيوط': [999]})
        self.assertEqual(applied, [])

    def test_three_ids_for_one_club_name_are_three_candidates_not_a_choice(self):
        """بورنموث: the search keeps three senior clubs all called Bournemouth in one club key, so the row's
        ambiguity is three ids, not two club keys. The page names the club and cannot name which one, and the
        entry must not be written from the one candidate that happened to be refused."""
        rows = [row('k2', 'بورنموث', 'أرسنال', refused_h=[
            {'id': 1109345, 'name': 'Bournemouth FC', 'ar': 'بورنموث'}],
            ambig_h=[{'id': 60, 'name': 'Bournemouth', 'ar': 'بورنموث'},
                     {'id': 57911, 'name': 'Bournemouth', 'ar': 'بورنموث'},
                     {'id': 506079, 'name': 'Bournemouth FC', 'ar': 'بورنموث'}])]
        applied, queued, empty, unasked = grow.grow(rows, CENTRE, {})
        self.assertEqual(applied, [])
        self.assertEqual([q['wanted'] for q in queued], ['club_fixtures'])

    def test_the_page_naming_the_club_in_more_words_is_the_same_club(self):
        """«Ajax Amsterdam» on the page, «AFC Ajax» in the search: the page adds the city, the source omits it."""
        rows = [row('k4', 'أياكس أمستردام', 'x', refused_h=[
            {'id': 2953, 'name': 'AFC Ajax', 'ar': 'أياكس'}])]
        CENTRE['k4'] = {'match_key': 'k4', 'channel_provenance': {
            'source_url': 'https://www.ysscores.com/ar/match/6000000/Ajax-Amsterdam-vs-Feyenoord'}}
        applied, queued, _, _ = grow.grow(rows, CENTRE, {})
        self.assertEqual([(e['name_ar'], e['id']) for e in applied], [('أياكس أمستردام', 2953)])
        self.assertEqual(applied[0]['witness']['matched'], 'the page names it in more words')

    def test_a_qualifier_on_the_sources_name_is_a_different_club(self):
        """The other direction is not more detail: «Lajee Celtic» has our word plus another club's."""
        rows = [row('k3', 'سيلتك', 'نيقوسيا',
                    refused_h=[{'id': 1272670, 'name': 'Lajee Celtic', 'ar': 'لاجئ سيلتك'}])]
        applied, queued, _, _ = grow.grow(rows, CENTRE, {})
        self.assertEqual(applied, [])
        self.assertEqual([q['wanted'] for q in queued], ['search_by_latin_name'])

    def test_a_reserve_side_is_not_a_candidate_at_all(self):
        """«AS Monaco» and «AS Monaco Women» are the same two words, so a level difference must not make a good
        name look ambiguous."""
        rows = [row('k5', 'موناكو', 'x', refused_h=[
            {'id': 1653, 'name': 'AS Monaco', 'ar': 'موناكو'},
            {'id': 999, 'name': 'AS Monaco Women', 'ar': 'موناكو', 'gender': 'F'}])]
        CENTRE['k5'] = {'match_key': 'k5', 'channel_provenance': {
            'source_url': 'https://www.ysscores.com/ar/match/6000001/AS-Monaco-vs-Lille'}}
        applied, queued, _, _ = grow.grow(rows, CENTRE, {})
        self.assertEqual([(e['name_ar'], e['id']) for e in applied], [('موناكو', 1653)])


class ThePageAddress(unittest.TestCase):
    def test_the_id_segment_is_not_part_of_the_club_name(self):
        page = grow.page_clubs(CENTRE, 'k3')
        self.assertEqual(page['home'], 'Omonia Nicosia')
        self.assertEqual(page['away'], 'Celtic FC')

    def test_a_row_with_no_page_answers_none(self):
        self.assertIsNone(grow.page_clubs(CENTRE, 'k9'))


if __name__ == '__main__':
    unittest.main()
