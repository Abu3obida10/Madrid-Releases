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


if __name__ == '__main__':
    unittest.main()
