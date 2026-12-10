"""A null photo has to mean the source has none.

60 of 679 scorer rows published photo null while 365 was sending id and
imageVersion for every named athlete in the same competition. Those rows reach the file through a carrier that
carries no athlete id. The pass that fills them may only fill a row whose athlete it can identify - name and club,
or a name that appears once - and must leave everything else null.
"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as B


def payload(athletes, comps=None):
    """A 365 athlete table shaped the way the endpoint answers."""
    tables = [{'name': 'الأهداف', 'rows': [
        {'entity': {'id': aid, 'name': name, 'imageVersion': iv, 'competitorId': cid}, 'stats': []}
        for (name, aid, iv, cid) in athletes]}]
    return tables, (comps or {}), 'https://example/url'


class OnlyAnIdentifiedAthleteIsFilled(unittest.TestCase):
    def test_a_row_with_name_and_club_gets_the_photo_the_source_carries(self):
        doc = {'competitions': {'champ': {
            'competition_id': 1,
            'scorers': [{'player_ar': 'ويل لانكشير', 'team_ar': 'ميدلزبره', 'photo': None}]}}}
        fetch = lambda cid: payload([('ويل لانكشير', 177214, 11, 115)], {115: 'ميدلزبره'})
        n = B.fill_missing_photos(doc, fetcher=fetch)
        row = doc['competitions']['champ']['scorers'][0]
        self.assertEqual(n, 1)
        self.assertEqual(row['photo'], B.ATHLETE_365 % 177214)
        self.assertIn('photo_source', row)
        self.assertNotIn('player_365_id', row)

    def test_a_name_that_appears_twice_at_another_club_is_not_guessed(self):
        doc = {'competitions': {'x': {'competition_id': 1,
                                     'scorers': [{'player_ar': 'أحمد', 'team_ar': 'نادي غير موجود', 'photo': None}]}}}
        fetch = lambda cid: payload([('أحمد', 11, 3, 1), ('أحمد', 12, 4, 2)], {1: 'الأهلي', 2: 'الزمالك'})
        self.assertEqual(B.fill_missing_photos(doc, fetcher=fetch), 0)
        self.assertIsNone(doc['competitions']['x']['scorers'][0]['photo'])

    def test_a_name_that_appears_once_is_enough_when_the_club_spelling_differs(self):
        doc = {'competitions': {'x': {'competition_id': 1,
                                     'scorers': [{'player_ar': 'موفوكينج', 'team_ar': 'South Africa', 'photo': None}]}}}
        fetch = lambda cid: payload([('موفوكينج', 999, 5, 7)], {7: 'جنوب أفريقيا'})
        self.assertEqual(B.fill_missing_photos(doc, fetcher=fetch), 1)

    def test_an_athlete_the_source_has_no_image_for_stays_null(self):
        doc = {'competitions': {'x': {'competition_id': 1,
                                     'scorers': [{'player_ar': 'لاعب', 'team_ar': 'فريق', 'photo': None}]}}}
        fetch = lambda cid: payload([('لاعب', 55, None, 1)], {1: 'فريق'})
        self.assertEqual(B.fill_missing_photos(doc, fetcher=fetch), 0)
        self.assertIsNone(doc['competitions']['x']['scorers'][0]['photo'])

    def test_a_row_that_already_has_a_photo_is_left_alone(self):
        doc = {'competitions': {'x': {'competition_id': 1,
                                     'scorers': [{'player_ar': 'لاعب', 'team_ar': 'فريق', 'photo': 'https://a/b'}]}}}
        fetch = lambda cid: payload([('لاعب', 55, 1, 1)], {1: 'فريق'})
        self.assertEqual(B.fill_missing_photos(doc, fetcher=fetch), 0)
        self.assertEqual(doc['competitions']['x']['scorers'][0]['photo'], 'https://a/b')

    def test_a_failed_fetch_fills_nothing_and_raises_nothing(self):
        doc = {'competitions': {'x': {'competition_id': 1,
                                     'scorers': [{'player_ar': 'لاعب', 'team_ar': 'فريق', 'photo': None}]}}}
        def boom(cid):
            raise RuntimeError('network down')
        self.assertEqual(B.fill_missing_photos(doc, fetcher=boom), 0)
        self.assertIsNone(doc['competitions']['x']['scorers'][0]['photo'])

    def test_an_entry_with_no_competition_id_is_skipped(self):
        doc = {'competitions': {'x': {'scorers': [{'player_ar': 'لاعب', 'team_ar': 'فريق', 'photo': None}]}}}
        def boom(cid):
            raise AssertionError('must not fetch without an id')
        self.assertEqual(B.fill_missing_photos(doc, fetcher=boom), 0)

    def test_the_id_is_taken_from_canonical_id_when_competition_id_is_missing(self):
        doc = {'competitions': {'champ': {'competition_id': None, 'canonical_id': 'c365:1',
                                         'scorers': [{'player_ar': 'ويل لانكشير', 'team_ar': 'ميدلزبره',
                                                      'photo': None}]}}}
        asked = []

        def fetch(cid):
            asked.append(cid)
            return payload([('ويل لانكشير', 177214, 11, 115)], {115: 'ميدلزبره'})

        self.assertEqual(B.fill_missing_photos(doc, fetcher=fetch), 1)
        self.assertEqual(asked, ['1'])
        self.assertEqual(doc['competitions']['champ']['scorers'][0]['photo'], B.ATHLETE_365 % 177214)

    def test_a_canonical_id_that_is_not_a_365_id_is_not_used_as_one(self):
        doc = {'competitions': {'x': {'competition_id': None, 'canonical_id': 'name:كأس شيء',
                                     'scorers': [{'player_ar': 'لاعب', 'team_ar': 'فريق', 'photo': None}]}}}

        def boom(cid):
            raise AssertionError('must not fetch with a name id')

        self.assertEqual(B.fill_missing_photos(doc, fetcher=boom), 0)


if __name__ == '__main__':
    unittest.main()
