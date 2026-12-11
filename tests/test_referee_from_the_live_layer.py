"""The referee the lane already read is the referee the document publishes.

The channel lane GETs the ysscores match page every cycle and reads الحكم off it. The feed read a file that was
derived from that lane once and has not moved since, so a page the lane opened this morning was invisible to the
document. These tests pin the join: the live row fills the field when nothing else named a referee, only when the
lane matched both team names exactly, and the citation is the row's own page and read time.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as bf  # noqa: E402

KEY = '2026-12-10|17:45|ys:1957|ys:9826'


def layer_row(**kw):
    row = {'match_key': KEY, 'ys_match_id': '6112340',
           'url': 'https://www.ysscores.com/ar/match/6112340/x',
           'referee': 'محمد الحكيم', 'match_score': 2.0,
           'fetched_at': '2026-12-10T09:40:35Z'}
    row.update(kw)
    return row


def build(**kw):
    return bf.build_referee(kw.get('rec', {'match_key': KEY}), kw.get('lu') or {}, kw.get('vr') or {},
                            kw.get('fg') or {}, kw.get('yp') or {}, kw.get('ymid') or '6112340',
                            kw.get('ys_read'), kw.get('layer'))


class TheLiveRowFillsTheField(unittest.TestCase):
    def test_a_page_read_this_cycle_names_the_referee_the_document_publishes(self):
        ref = build(layer=layer_row())
        self.assertEqual(ref.get('name_ar'), 'محمد الحكيم')
        self.assertEqual(ref.get('name_ar_source'), 'source')
        self.assertEqual(ref.get('name_ar_via'), 'channel_ys_layer.json')

    def test_the_citation_is_the_rows_own_page_and_read_time(self):
        ref = build(layer=layer_row())
        prov = ref['provenance']['name_ar']
        self.assertEqual(prov['source_url'], 'https://www.ysscores.com/ar/match/6112340/x')
        self.assertEqual(prov['read_at_utc'], '2026-12-10T09:40:35Z')
        self.assertEqual(ref['sources'][0]['source_url'], 'https://www.ysscores.com/ar/match/6112340/x')

    def test_a_read_outside_the_freshness_window_is_not_published(self):
        # 5e6c5870e: a referee is appointed hours before kickoff, so a stale read can name a referee that has since
        # changed. The bound is the centre's own VALUE_FRESH_HOURS (24) measured against this key's kickoff, so a
        # read two days out is refused and one inside the window is published; this pins the refused side.
        self.assertIsNone(build(layer=layer_row(fetched_at='2026-12-08T20:40:35Z')))

    def test_a_close_name_join_is_refused(self):
        self.assertIsNone(build(layer=layer_row(match_score=1.47)))

    def test_a_row_with_no_score_is_refused(self):
        self.assertIsNone(build(layer=layer_row(match_score=None)))

    def test_a_row_that_named_no_referee_says_nothing(self):
        self.assertIsNone(build(layer=layer_row(referee=None)))

    def test_the_live_row_beats_the_file_built_from_an_older_read(self):
        # both are ysscores; the file was derived from this lane once and the row was read this cycle
        ref = build(yp={'referee': 'اسم من الملف القديم'}, layer=layer_row())
        self.assertEqual(ref.get('name_ar'), 'محمد الحكيم')
        self.assertEqual(ref.get('name_ar_via'), 'channel_ys_layer.json')

    def test_a_name_the_centre_already_publishes_is_not_replaced(self):
        # the centre publishes the name with the page it was read off; the lane read the same page and states the
        # same name, and the row is not rewritten to say the lane found it
        rec = {'match_key': KEY, 'referee_ar': 'اسم من المركز',
               'referee_ar_provenance': {'source_url': 'https://www.ysscores.com/ar/match/6112340/x',
                                         'read_at_utc': '2026-12-09T17:03:49Z'}}
        ref = build(rec=rec, layer=layer_row())
        self.assertEqual(ref.get('name_ar'), 'اسم من المركز')
        self.assertNotIn('name_ar_via', ref)

    def test_a_referee_the_match_page_itself_named_is_not_replaced(self):
        lu = {'referee': {'name': 'Andrew Madley', 'name_ar': 'أندرو مادلي', 'name_ar_source': 'source'},
              'source_url': 'https://www.fotmob.com/match/1', 'read_at_utc': '2026-12-09T18:00:00Z'}
        ref = build(lu=lu, layer=layer_row())
        self.assertEqual(ref.get('name_ar'), 'أندرو مادلي')
        self.assertNotIn('name_ar_via', ref)


if __name__ == '__main__':
    unittest.main()
