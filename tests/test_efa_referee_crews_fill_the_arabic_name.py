"""The FA's matchday announcement puts the Arabic referee on the fixture it names, and on nothing else.

Owner 2026-12-14 (parent): the served centre said `not_appointed_yet` on Al Ahly x Petrol Asyut while the FA's
referees committee had published that crew the night before. The ysscores page the lane reads carries no referee
for that fixture, so the fix is a second source, and the source cannot be fetched by a script (efa.eg answers 403
to a plain client). What is tested here is the apply: a row matches on the Cairo date, an Egyptian competition and
both team names, the name lands with the announcement's page and date behind it, and a name that cannot be placed
unambiguously is not written at all.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import apply_efa_referee_crews as E

CREWS = [
    {'date_cairo': '2026-12-14', 'home_ar': 'سموحة', 'away_ar': 'الزمالك', 'referee_ar': 'محمد معروف',
     'source': 'youm7.com', 'source_url': 'https://www.youm7.com/story/x',
     'read_at_utc': '2026-12-14T10:16:52Z'},
    {'date_cairo': '2026-12-14', 'home_ar': 'زد إف سي', 'away_ar': 'بتروجت', 'referee_ar': 'محمود بسيوني',
     'source': 'youm7.com', 'source_url': 'https://www.youm7.com/story/x',
     'read_at_utc': '2026-12-14T10:16:52Z'},
    {'date_cairo': '2026-12-14', 'home_ar': 'الأهلي', 'away_ar': 'بترول أسيوط', 'referee_ar': 'إبراهيم محمد',
     'source': 'youm7.com', 'source_url': 'https://www.youm7.com/story/x',
     'read_at_utc': '2026-12-14T10:16:52Z'},
]


def row(**kw):
    base = {'match_key': '2026-12-14|18:00|ys:1|ys:2', 'kickoff_utc': '2026-12-14T18:00:00Z',
            'competition_ar': 'الدوري المصري', 'status': 'not_started',
            'referee_ar_absent': 'not_read', 'referee_ar_absent_reason': 'source_carried_nothing'}
    base.update(kw)
    return base


class TheFaCrewReachesItsFixture(unittest.TestCase):

    def test_the_name_lands_with_the_page_and_the_date_behind_it(self):
        r = row(home_ar='سموحة', away_ar='الزمالك')
        self.assertEqual(E.apply(r, CREWS), 1)
        self.assertEqual(r['referee_ar'], 'محمد معروف')
        self.assertEqual(r['referee_ar_provenance']['source'], 'youm7.com')
        self.assertEqual(r['referee_ar_provenance']['source_url'], 'https://www.youm7.com/story/x')
        self.assertTrue(r['referee_ar_provenance']['read_at_utc'])

    def test_the_reason_for_the_absence_goes_with_the_absence(self):
        r = row(home_ar='الأهلي المصري', away_ar='بترول أسيوط')
        E.apply(r, CREWS)
        self.assertEqual(r['referee_ar'], 'إبراهيم محمد')
        self.assertNotIn('referee_ar_absent', r)
        self.assertNotIn('referee_ar_absent_reason', r)

    def test_a_shorter_centre_name_matches_the_sources_longer_one(self):
        # the FA writes «زد إف سي» and the centre writes «زد»; the fold alone would never join them
        r = row(home_ar='زد', away_ar='السويس بتروجت')
        self.assertEqual(E.apply(r, CREWS), 1)
        self.assertEqual(r['referee_ar'], 'محمود بسيوني')

    def test_a_letter_inside_the_word_does_not_break_the_join(self):
        # the FA writes «بتروجت», the centre writes «السويس بتروجيت»; no fold joins those two words
        r = row(home_ar='زد', away_ar='السويس بتروجيت')
        self.assertEqual(E.apply(r, CREWS), 1)
        self.assertEqual(r['referee_ar'], 'محمود بسيوني')

    def test_a_name_already_on_the_row_is_never_replaced(self):
        r = row(home_ar='سموحة', away_ar='الزمالك', referee_ar='حكم آخر')
        self.assertEqual(E.apply(r, CREWS), 0)
        self.assertEqual(r['referee_ar'], 'حكم آخر')

    def test_a_fixture_on_another_day_takes_nothing(self):
        r = row(home_ar='سموحة', away_ar='الزمالك', kickoff_utc='2026-12-15T18:00:00Z')
        self.assertEqual(E.apply(r, CREWS), 0)
        self.assertFalse(r.get('referee_ar'))

    def test_a_non_egyptian_competition_takes_nothing(self):
        r = row(home_ar='سموحة', away_ar='الزمالك', competition_ar='الدوري الإيطالي')
        self.assertEqual(E.apply(r, CREWS), 0)

    def test_two_crew_rows_for_one_fixture_write_nothing(self):
        # ambiguity is refused, not resolved by the order the rows happen to arrive in
        two = CREWS + [dict(CREWS[2], referee_ar='حكم تاني')]
        r = row(home_ar='الأهلي', away_ar='بترول أسيوط')
        self.assertEqual(E.apply(r, two), 0)
        self.assertFalse(r.get('referee_ar'))

    def test_a_pair_printed_the_other_way_round_still_matches(self):
        # the announcement said «الزمالك وسموحة» for the fixture the centre draws as «سموحة × الزمالك»: both names
        # still have to match, so the order is not what identifies the fixture
        r = row(home_ar='الزمالك', away_ar='سموحة')
        self.assertEqual(E.apply(r, CREWS), 1)
        self.assertEqual(r['referee_ar'], 'محمد معروف')

    def test_one_matching_team_is_not_a_match(self):
        r = row(home_ar='الزمالك', away_ar='الإسماعيلي')
        self.assertEqual(E.apply(r, CREWS), 0)

    def test_a_story_printed_the_night_before_still_finds_the_fixture(self):
        # a crew is announced the night before, so the record may carry the day the story was printed instead of
        # the fixture's own date - and that window is one day, not an open one
        crews = [{'article_date_cairo': '2026-12-13', 'home_ar': 'سموحة', 'away_ar': 'الزمالك',
                  'referee_ar': 'محمد معروف', 'source': 'youm7.com',
                  'source_url': 'https://www.youm7.com/story/x', 'read_at_utc': '2026-12-14T10:16:52Z'}]
        on_the_day = row(home_ar='سموحة', away_ar='الزمالك')
        self.assertEqual(E.apply(on_the_day, crews), 1)
        two_days_later = row(home_ar='سموحة', away_ar='الزمالك', kickoff_utc='2026-12-15T18:00:00Z')
        self.assertEqual(E.apply(two_days_later, crews), 0)

    def test_a_saudi_ahly_on_the_same_day_takes_nothing(self):
        # «الأهلي السعودي» contains the word «الأهلي», so the fold alone would join it to the Egyptian crew row;
        # the competition guard is what keeps a Saudi fixture from being given an Egyptian referee
        r = row(home_ar='الأهلي السعودي', away_ar='بترول أسيوط', competition_ar='دوري روشن السعودي')
        self.assertEqual(E.apply(r, CREWS), 0)

    def test_a_crew_row_without_an_arabic_name_is_dropped_at_load(self):
        import json
        import tempfile
        doc = {'schema': E.SCHEMA, 'crew': [
            {'date_cairo': '2026-12-14', 'home_ar': 'سموحة', 'away_ar': 'الزمالك', 'referee_ar': 'Mohamed Maarouf'},
            {'date_cairo': '2026-12-14', 'home_ar': 'سموحة', 'away_ar': 'الزمالك', 'referee_ar': 'محمد معروف'},
        ]}
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
            path = fh.name
        try:
            self.assertEqual([c['referee_ar'] for c in E.load(path)], ['محمد معروف'])
        finally:
            os.unlink(path)


if __name__ == '__main__':
    unittest.main()


class ANameIsAttributedToThePageThatPrintedIt(unittest.TestCase):
    """The value is never changed to fix an attribution; the attribution is what moves.

    Owner 2026-12-15 00:00: ten rows published the right referee with `youm7.com` behind it because the record that
    filled them carried no `source` and the applier had a default. A name attributed to a page that never printed it
    is as unusable as a name nobody can check, so the applier repairs the provenance and leaves the name alone.
    """

    RECORD = [{'match_key': '2026-12-15|15:00|ys:1|ys:2', 'referee_ar': 'محمد الغازي', 'source': 'ysscores',
               'source_url': 'https://www.ysscores.com/ar/match/5996786/x', 'read_at_utc': '2026-12-14T22:00:00Z'}]

    def test_the_same_name_from_another_page_gets_its_source_corrected(self):
        r = row(match_key='2026-12-15|15:00|ys:1|ys:2', kickoff_utc='2026-12-15T15:00:00Z',
                competition_ar='الدوري المصري', home_ar='الجونة', away_ar='أبو قير للأسمدة',
                referee_ar='محمد الغازي',
                referee_ar_provenance={'source': 'youm7.com', 'source_url': 'https://www.youm7.com/story/x'})
        self.assertEqual(E.apply(r, self.RECORD), 0)
        self.assertEqual(r['referee_ar'], 'محمد الغازي')
        self.assertEqual(r['referee_ar_provenance']['source'], 'ysscores')
        self.assertEqual(r['referee_ar_provenance']['source_repaired_from'], 'youm7.com')

    def test_a_record_with_no_source_publishes_nothing(self):
        rec = [{'match_key': '2026-12-15|15:00|ys:1|ys:2', 'referee_ar': 'محمد الغازي', 'read_at_utc': None}]
        r = row(match_key='2026-12-15|15:00|ys:1|ys:2', kickoff_utc='2026-12-15T15:00:00Z',
                competition_ar='الدوري المصري', home_ar='الجونة', away_ar='أبو قير للأسمدة')
        self.assertEqual(E.apply(r, rec), 0)
        self.assertFalse(r.get('referee_ar'))
