"""The Arabic/English spelling merge in build_broadcasts: one channel stays one row, nothing is lost."""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('bb', os.path.join(ROOT, 'scripts', 'build_broadcasts.py'))
bb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bb)


def merge(broadcasts, ids):
    out, by_id = [], {}
    for b in broadcasts:
        cid = ids.get(bb.norm(b['channel']))
        base = (bb.norm(b['platform']), cid) if cid else None
        if base and base in by_id:
            cur = out[by_id[base]]
            same = (not cur['commentator_ar'] or not b['commentator_ar']
                    or bb.norm(cur['commentator_ar']) == bb.norm(b['commentator_ar']))
            if same:
                if not cur['commentator_ar'] and b['commentator_ar']:
                    cur['commentator_ar'] = b['commentator_ar']
                if bb.is_arabic(b['channel']) and not bb.is_arabic(cur['channel']):
                    cur['channel'] = b['channel']
                continue
        if base:
            by_id[base] = len(out)
        out.append(dict(b))
    return out


class Spellings(unittest.TestCase):
    def setUp(self):
        self.ids = bb.channel_ids()

    def test_arabic_and_english_are_one_row(self):
        rows = [{'platform': 'beIN', 'channel': 'beIN SPORTS 1', 'commentator_ar': None},
                {'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator_ar': 'خليل البلوشي'}]
        out = merge(rows, self.ids)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['channel'], 'بي إن سبورت 1')
        self.assertEqual(out[0]['commentator_ar'], 'خليل البلوشي')

    def test_two_commentators_stay_two_rows(self):
        rows = [{'platform': 'beIN', 'channel': 'beIN SPORTS 1', 'commentator_ar': 'أ'},
                {'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator_ar': 'ب'}]
        self.assertEqual(len(merge(rows, self.ids)), 2)

    def test_turkish_feed_is_not_the_qatari_channel(self):
        rows = [{'platform': 'beIN', 'channel': 'beIN Sports HD 1 TR', 'commentator_ar': None},
                {'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator_ar': None}]
        self.assertEqual(len(merge(rows, self.ids)), 2)

    def test_stc_and_starzplay_are_not_merged(self):
        rows = [{'platform': 'STC', 'channel': 'STC TV', 'commentator_ar': 'أحمد الحامد'},
                {'platform': 'Starz Play', 'channel': 'StarzPlay', 'commentator_ar': 'علي دراج'}]
        self.assertEqual(len(merge(rows, self.ids)), 2)

    def test_kickoff_is_never_touched(self):
        row = {'match_key': 'k', 'kickoff_utc': '2026-12-06T14:00:00Z',
               'pairs': [{'platform': 'beIN', 'channel': 'beIN SPORTS 1', 'commentator': None},
                         {'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': 'خليل البلوشي'}]}
        before = row['kickoff_utc']
        merge([dict(p, commentator_ar=p['commentator']) for p in row['pairs']], self.ids)
        self.assertEqual(row['kickoff_utc'], before)


class CommentatorSource(unittest.TestCase):
    """Where a pair's commentator name came from: the pair's own record decides, and nothing is invented.

    Owner 2026-12-07: fill the provenance from the fields that already record it, and leave a pair empty
    rather than inferring a source it did not come from.
    """

    def test_one_recorded_source_is_the_source(self):
        p = {'channel': 'بي إن سبورت 1', 'commentator': 'أحمد عبده', 'commentator_sources': ['btolat (list)']}
        self.assertEqual(bb.commentator_source_of(p), 'btolat (list)')

    def test_two_recorded_sources_stay_empty(self):
        p = {'commentator': 'هشام فرحات',
             'commentator_sources': ['btolat (list)', 'almasryalyoum.com/news/details/4428253']}
        self.assertIsNone(bb.commentator_source_of(p))

    def test_evidence_key_names_the_source_when_it_shows_this_name(self):
        p = {'commentator': 'راشد الدوسري',
             'commentator_evidence': {'btolat': {'name': 'راشد الدوسري', 'url': 'https://www.btolat.com/match-score'}}}
        self.assertEqual(bb.commentator_source_of(p), 'btolat')

    def test_evidence_of_a_different_name_is_not_this_name_source(self):
        p = {'commentator': 'حسن العيدروس',
             'commentator_evidence': {'btolat': {'name': 'راشد الدوسري', 'url': 'https://www.btolat.com/match-score'}}}
        self.assertIsNone(bb.commentator_source_of(p))

    def test_the_rows_own_sources_never_fill_the_commentator_source(self):
        # a row's sources record where its channel came from; on the live file a row whose sources are
        # btolat carries a name read off the ysscores page, so reading them would name the wrong source.
        p = {'commentator': 'أحمد سوكو', 'sources': ['btolat (list)'], 'source_label': 'btolat (list)'}
        self.assertIsNone(bb.commentator_source_of(p))

    def test_no_commentator_means_no_source(self):
        self.assertIsNone(bb.commentator_source_of({'commentator': None, 'commentator_sources': ['btolat']}))
        self.assertIsNone(bb.commentator_source_of({'commentator': '  ', 'commentator_sources': ['btolat']}))

    def test_fill_writes_the_field_and_leaves_the_name_alone(self):
        rows = [{'pairs': [
            {'channel': 'A', 'commentator': 'أحمد عبده', 'commentator_sources': ['btolat (list)']},
            {'channel': 'B', 'commentator': 'هشام فرحات', 'commentator_sources': ['btolat', 'almasryalyoum']},
            {'channel': 'C', 'commentator': None, 'commentator_sources': ['btolat']},
            {'channel': 'D', 'commentator': 'حفيظ دراجي', 'sources': ['btolat (list)']},
        ]}]
        self.assertEqual(bb.fill_commentator_sources(rows), 1)
        a, b, c, d = rows[0]['pairs']
        self.assertEqual(a['commentator_source'], 'btolat')
        self.assertNotIn('commentator_source', b)
        self.assertNotIn('commentator_source', c)
        self.assertNotIn('commentator_source', d)
        self.assertEqual([a['commentator'], b['commentator'], c['commentator'], d['commentator']],
                         ['أحمد عبده', 'هشام فرحات', None, 'حفيظ دراجي'])

    def test_an_existing_value_is_kept(self):
        rows = [{'pairs': [{'commentator': 'أحمد سوكو', 'sources': ['btolat (list)'],
                            'commentator_source': 'ysscores'}]}]
        self.assertEqual(bb.fill_commentator_sources(rows), 0)
        self.assertEqual(rows[0]['pairs'][0]['commentator_source'], 'ysscores')

    def test_a_rerun_adds_nothing(self):
        rows = [{'pairs': [{'commentator': 'أحمد عبده', 'commentator_sources': ['btolat (list)']}]}]
        self.assertEqual(bb.fill_commentator_sources(rows), 1)
        self.assertEqual(bb.fill_commentator_sources(rows), 0)


class ShortSource(unittest.TestCase):
    """The field carries the comparable key, and a string with no short form keeps its own words."""

    def test_a_parenthetical_note_is_not_part_of_the_key(self):
        self.assertEqual(bb.short_source('btolat (list)'), 'btolat')
        self.assertEqual(bb.short_source('btolat (commentator)'), 'btolat')
        self.assertEqual(bb.short_source('matches_today2 (image supplied by user)'), 'matches_today2')

    def test_a_url_becomes_the_site(self):
        self.assertEqual(bb.short_source('ysscores.com/ar/match/77289926/x (read 2026-12-05 02:48 Cairo)'), 'ysscores')
        self.assertEqual(bb.short_source('goal.com/ar Dec 5 daily table bltcc155 (read 2026-12-04 23:23)'), 'goal')
        self.assertEqual(bb.short_source('btolat.com/news/416980 (read 2026-12-03 10:21 Cairo)'), 'btolat')

    def test_a_bare_name_is_lowered_not_rewritten(self):
        self.assertEqual(bb.short_source('YSscores'), 'ysscores')
        self.assertEqual(bb.short_source('d_s29'), 'd_s29')
        self.assertEqual(bb.short_source('offsideahdaff'), 'offsideahdaff')

    def test_two_sources_in_one_label_stay_raw(self):
        raw = 'YSscores + matches_today2 (image supplied by user, read 2026-12-01 01:58)'
        self.assertEqual(bb.short_source(raw), raw)

    def test_a_name_with_no_short_form_stays_raw(self):
        raw = 'يلا شوت (صفحة الماتش)'
        self.assertEqual(bb.short_source(raw), raw)

    def test_empty_is_none(self):
        self.assertIsNone(bb.short_source(''))
        self.assertIsNone(bb.short_source(None))

    def test_an_existing_value_is_shortened_and_keeps_its_source(self):
        rows = [{'pairs': [{'commentator': 'أحمد سوكو', 'commentator_sources': ['btolat (list)'],
                            'commentator_source': 'btolat.com/news/416980 (read 2026-12-03 10:21 Cairo)'}]}]
        bb.fill_commentator_sources(rows)
        self.assertEqual(rows[0]['pairs'][0]['commentator_source'], 'btolat')
        self.assertEqual(rows[0]['pairs'][0]['commentator_sources'], ['btolat (list)'])


if __name__ == '__main__':
    unittest.main()
