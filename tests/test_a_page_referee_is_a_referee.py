"""The referee the ysscores page states, on a centre row that has none.

Owner 2026-12-12 (parent): «حكم صفحة ys يتسمح له يغذّي المركز — بوقت قراءته هو + نفس حد الطزاجة الواحد. الحكم اللي
جاي من الصفحة مايتكتبش لو عمر قرايته عدّى الحد — وميتكتبش null فوق قيمة موجودة.»

Measured on the served centre at tip 6b0e159 (806 rows): 164 rows said `named_in_latin_only` and 348 `not_read`
while a page this build had already read named a referee in Arabic on 29 of them. What stands between the page and
the cell is one threshold, and it has to be the same one the row's own `values.referee.value_state` is judged by.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

NAME = 'ماثيو كورليت'


def read_ago(hours):
    return (dt.datetime.utcnow() - dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')


def page(hours_ago=1, name=NAME, url='https://www.ysscores.com/ar/match/5837000/x'):
    p = {'referee': name, 'read_at_utc': read_ago(hours_ago), 'read_url': url, 'page_id': '5837000',
         'page_source': 'live'}
    return {k: v for k, v in p.items() if v}


class ThePageFillsAnEmptyReferee(unittest.TestCase):
    def test_a_fresh_read_fills_the_cell_with_the_page_and_its_read_time(self):
        rec = {}
        self.assertEqual(B.apply_ys_page_referee(rec, page()), (1, 0))
        self.assertEqual(rec['referee_ar'], NAME)
        prov = rec['referee_ar_provenance']
        self.assertEqual(prov['source'], 'ysscores_page')
        self.assertEqual(prov['name_source'], 'source')
        self.assertTrue(prov['source_url'] and prov['read_at_utc'])

    def test_the_absent_state_goes_with_the_fill(self):
        rec = {'referee_ar_absent': B.REFEREE_LATIN_ONLY}
        B.apply_ys_page_referee(rec, page())
        self.assertNotIn('referee_ar_absent', rec)


class TheThresholdIsTheOneThreshold(unittest.TestCase):
    def test_a_read_older_than_the_threshold_is_refused_and_counted(self):
        rec = {}
        filled, refused = B.apply_ys_page_referee(rec, page(hours_ago=B.VALUE_FRESH_HOURS + 1))
        self.assertEqual((filled, refused), (0, 1))
        self.assertNotIn('referee_ar', rec)

    def test_a_read_inside_the_threshold_is_published(self):
        rec = {}
        self.assertEqual(B.apply_ys_page_referee(rec, page(hours_ago=B.VALUE_FRESH_HOURS - 1)), (1, 0))

    def test_the_bound_is_the_same_number_the_value_age_is_judged_by(self):
        self.assertEqual(B.VALUE_FRESH_HOURS, 24)


class NothingIsWrittenOverWhatTheRowHolds(unittest.TestCase):
    def test_a_name_the_row_already_publishes_is_never_replaced(self):
        rec = {'referee_ar': 'حكم آخر', 'referee_ar_provenance': {'source_url': 'u', 'read_at_utc': read_ago(2)}}
        self.assertEqual(B.apply_ys_page_referee(rec, page()), (0, 0))
        self.assertEqual(rec['referee_ar'], 'حكم آخر')

    def test_a_witnessed_name_is_not_touched_even_by_a_stale_page(self):
        rec = {'referee_ar': 'حكم آخر', 'referee_ar_provenance': {'source_url': 'u', 'read_at_utc': read_ago(2)}}
        self.assertEqual(B.apply_ys_page_referee(rec, page(hours_ago=100)), (0, 0))
        self.assertEqual(rec['referee_ar'], 'حكم آخر')

    def test_an_unwitnessed_name_is_left_alone_when_the_page_is_stale(self):
        rec = {'referee_ar': 'حكم آخر'}
        self.assertEqual(B.apply_ys_page_referee(rec, page(hours_ago=100)), (0, 1))
        self.assertEqual(rec['referee_ar'], 'حكم آخر')


class ANameNobodyCanReCheckIsOutranked(unittest.TestCase):
    """The row's name with no page and no read time is removed by the settle below the page loop - so a fill that
    treated it as a value to protect blocked the page's name and then left the cell empty. Measured on the local
    build at 6b0e159: 9 rows had exactly that, and every one of them ended the build with no referee at all."""

    def test_an_unwitnessed_name_is_replaced_and_kept_on_the_row(self):
        rec = {'referee_ar': 'حكم بلا صفحة', 'referee_ar_provenance': {'source': 'match_channels'}}
        self.assertEqual(B.apply_ys_page_referee(rec, page()), (1, 0))
        self.assertEqual(rec['referee_ar'], NAME)
        self.assertEqual(rec['referee_dropped']['value'], 'حكم بلا صفحة')
        self.assertEqual(rec['referee_dropped']['named_by'], 'match_channels')

    def test_a_generated_spelling_is_outranked_the_same_way(self):
        rec = {'referee_ar': 'ماثيو كورليت', 'referee_ar_provenance': {'source': 'venue_ref',
                                                                      'name_source': 'generated',
                                                                      'source_url': 'u', 'read_at_utc': read_ago(2)}}
        self.assertEqual(B.apply_ys_page_referee(rec, page(name='عمر العلي')), (1, 0))
        self.assertEqual(rec['referee_ar'], 'عمر العلي')

    def test_the_same_name_is_not_recorded_as_replaced(self):
        rec = {'referee_ar': NAME, 'referee_ar_provenance': {'source': 'match_channels'}}
        self.assertEqual(B.apply_ys_page_referee(rec, page()), (1, 0))
        self.assertNotIn('referee_dropped', rec)


class APageThatWitnessesNothingFillsNothing(unittest.TestCase):
    def test_no_url_is_no_witness(self):
        self.assertEqual(B.apply_ys_page_referee({}, page(url=None)), (0, 0))

    def test_no_read_time_is_no_witness(self):
        self.assertEqual(B.apply_ys_page_referee({}, {'referee': NAME, 'read_url': 'u'}), (0, 0))

    def test_a_latin_name_is_not_an_arabic_name(self):
        self.assertEqual(B.apply_ys_page_referee({}, page(name='Matthew Corlett')), (0, 0))

    def test_a_page_with_no_referee_fills_nothing_and_refuses_nothing(self):
        self.assertEqual(B.apply_ys_page_referee({}, page(name=None)), (0, 0))

    def test_a_placeholder_is_not_a_name(self):
        self.assertEqual(B.apply_ys_page_referee({}, page(name='—')), (0, 0))


if __name__ == '__main__':
    unittest.main()
