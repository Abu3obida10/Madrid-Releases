"""No desk owns more than a tenth of the strip, and every club the owner follows is counted.

2026-12-11 (parent): «٤٤ من ١٤٥ من ٣ قنوات (٣٠٪)... عايز أوسع توزيع - كل قناة تحت ١٠٪» and «عدّاد لكل نادي
متابَع: club_news_24h - الأهلي · ريال مدريد · يونايتد». The share was 10% of MAX_ITEMS (240), so a desk could hold
24 lines - 16.5% of a 145-line strip - while the ceiling said 10%; measured that evening, one channel held 16 of 145.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_news_ticker as B  # noqa: E402


class TheStripIsSpread(unittest.TestCase):

    def test_no_desk_holds_more_than_a_tenth_of_the_strip(self):
        pool = [{'id': str(i), 'source': ('big' if i < 16 else 'desk%d' % (i % 20))} for i in range(145)]
        items = B.apply_source_share(pool, min(B.MAX_ITEMS, len(pool)))
        biggest = max(sum(1 for it in items if it['source'] == s)
                      for s in {it['source'] for it in items})
        self.assertEqual(len(items), 143, 'two lines of the wide desk stand aside, the strip is still 143')
        self.assertLess(biggest / len(items), 0.10, 'a tenth of the strip, not a tenth of the ceiling')

    def test_a_thin_night_still_fills_instead_of_showing_holes(self):
        # the raise exists for this case and only this case: one desk, twenty lines, no other desk to take a slot
        pool = [{'id': str(i), 'source': 'only_desk'} for i in range(20)]
        items = B.apply_source_share(pool, 20)
        self.assertEqual(len(items), 20)


class EachClubIsCounted(unittest.TestCase):

    def test_a_club_in_the_headline_and_a_club_in_a_body_are_two_numbers(self):
        items = [{'title_ar': 'الأهلي يخطف نقطة', 'body_ar': ''},
                 {'title_ar': 'مباراة اليوم', 'body_ar': 'قال مدرب الأهلي إن الفريق جاهز'},
                 {'title_ar': 'ريال مدريد يفوز', 'body_ar': ''}]
        counts = B.club_news_counts(items)
        self.assertEqual(counts['ahly'], {'headline': 1, 'body_only': 1, 'total': 2})
        self.assertEqual(counts['real_madrid']['headline'], 1)
        self.assertEqual(counts['man_utd']['total'], 0)

    def test_manchester_city_is_not_manchester_united(self):
        # measured on the served file: both rows a loose «مانشستر» caught were مانشستر سيتي
        items = [{'title_ar': 'مانشستر سيتي يبيع ريان آيت نوري', 'body_ar': ''},
                 {'title_ar': 'مانشستر يونايتد يخوض مباريات تحضيرية', 'body_ar': ''}]
        self.assertEqual(B.club_news_counts(items)['man_utd']['headline'], 1)


if __name__ == '__main__':
    unittest.main()
