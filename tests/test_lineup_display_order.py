"""The display-order guard: band by band, not player by player.

Owner 2026-12-09 (parent 00:19Z): "قارن فهرس الشريحة (`rows[].from`) مش مركز اللاعب" and "حارس بيولّع على تخطيط
سليم أسوأ من مفيش حارس". The side that fired the old guard is copied here field for field from the published
expected_lineups.json generated 2026-12-09T21:44:23Z: 2026-12-09|19:00|ys:8370|ys:8315, away, أتلتيك بلباو.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import lineup_order  # noqa: E402

# أتلتيك بلباو, 4-2-3-1, exactly as published: y = 0/25/50/75/100, five bands, the fourth labelled MF and holding
# FW, MF, FW. The old guard called this side unsorted because it compared position ranks across the whole eleven.
BILBAO = {
    'formation': '4-2-3-1',
    'rows': [
        {'position': 'GK', 'label_ar': 'حارس مرمى', 'count': 1, 'from': 0, 'to': 1},
        {'position': 'DF', 'label_ar': 'الدفاع', 'count': 4, 'from': 1, 'to': 5},
        {'position': 'MF', 'label_ar': 'الوسط', 'count': 2, 'from': 5, 'to': 7},
        {'position': 'MF', 'label_ar': 'الوسط', 'count': 3, 'from': 7, 'to': 10},
        {'position': 'FW', 'label_ar': 'الهجوم', 'count': 1, 'from': 10, 'to': 11},
    ],
    'starters': [
        {'position': 'GK', 'y': 0}, {'position': 'DF', 'y': 25}, {'position': 'DF', 'y': 25},
        {'position': 'DF', 'y': 25}, {'position': 'DF', 'y': 25}, {'position': 'MF', 'y': 50},
        {'position': 'MF', 'y': 50}, {'position': 'FW', 'y': 75}, {'position': 'MF', 'y': 75},
        {'position': 'FW', 'y': 75}, {'position': 'FW', 'y': 100},
    ],
}


def side(**kw):
    s = json.loads(json.dumps(BILBAO))
    s.update(kw)
    return s


class TheSideThatFired(unittest.TestCase):
    def test_the_4_2_3_1_that_fired_is_not_a_defect(self):
        self.assertEqual(lineup_order.display_order_defects(side()), [])

    def test_the_bands_come_from_rows_first(self):
        bands, source = lineup_order.bands_of(side())
        self.assertEqual(source, 'rows')
        self.assertEqual([(f, t) for f, t, _ in bands], [(0, 1), (1, 5), (5, 7), (7, 10), (10, 11)])

    def test_without_rows_the_formation_supplies_the_bands(self):
        s = side()
        s.pop('rows')
        bands, source = lineup_order.bands_of(s)
        self.assertEqual(source, 'formation')
        self.assertEqual([t - f for f, t, _ in bands], [1, 4, 2, 3, 1])
        self.assertEqual(lineup_order.display_order_defects(s), [])

    def test_with_neither_rows_nor_formation_the_positions_are_all_there_is(self):
        """The fallback is weaker on purpose: with no band sizes a FW before an MF is out of order. The limit is
        stated rather than hidden, because a guard that silently returns nothing is worse than one that says why."""
        s = side()
        s.pop('rows')
        s.pop('formation')
        bands, source = lineup_order.bands_of(s)
        self.assertEqual(source, 'positions')
        self.assertTrue(lineup_order.display_order_defects(s))


class TheDefectsItStillCatches(unittest.TestCase):
    def test_a_goalkeeper_last(self):
        s = side()
        s['starters'] = s['starters'][1:] + s['starters'][:1]
        s['rows'] = [
            {'position': 'DF', 'count': 4, 'from': 0, 'to': 4},
            {'position': 'MF', 'count': 4, 'from': 4, 'to': 8},
            {'position': 'FW', 'count': 2, 'from': 8, 'to': 10},
            {'position': 'GK', 'count': 1, 'from': 10, 'to': 11},
        ]
        why = lineup_order.display_order_defects(s)
        self.assertTrue(any('goalkeeper band is band 3' in x for x in why), why)

    def test_rows_that_do_not_tile_the_eleven(self):
        s = side()
        s['rows'] = s['rows'][:4] + [{'position': 'FW', 'count': 2, 'from': 10, 'to': 12}]
        self.assertTrue(lineup_order.display_order_defects(s))

    def test_a_midfield_band_behind_a_forward_band(self):
        s = side()
        s['rows'] = [
            {'position': 'GK', 'count': 1, 'from': 0, 'to': 1},
            {'position': 'DF', 'count': 4, 'from': 1, 'to': 5},
            {'position': 'MF', 'count': 2, 'from': 5, 'to': 7},
            {'position': 'FW', 'count': 3, 'from': 7, 'to': 10},
            {'position': 'MF', 'count': 1, 'from': 10, 'to': 11},
        ]
        why = lineup_order.display_order_defects(s)
        self.assertTrue(any('band 4 is MF after FW' in x for x in why), why)

    def test_a_goalkeeper_inside_an_outfield_band(self):
        s = side()
        s['starters'][3]['position'] = 'GK'
        why = lineup_order.display_order_defects(s)
        self.assertTrue(any('sits in band 1' in x for x in why), why)

    def test_the_published_file_is_clean_or_says_which_side_is_not(self):
        """On the real published document the guard must return nothing. If it returns something, the test names the
        side instead of failing with a count, so the next reader knows where to look."""
        path = os.path.join(HERE, '..', 'expected_lineups.json')
        if not os.path.exists(path):
            self.skipTest('no published expected_lineups.json in this checkout')
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        bad = []
        for f in doc.get('fixtures') or []:
            for s in ('home', 'away'):
                b = f.get(s) or {}
                if len(b.get('starters') or []) != 11:
                    continue
                for why in lineup_order.display_order_defects(b):
                    bad.append((f.get('match_key'), s, why))
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
