import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402

NOW = B.dt.datetime(2026, 12, 7, 0, 0, tzinfo=B.dt.timezone.utc)


def posts(*rows):
    return {'chan': list(rows)}


class TickerTests(unittest.TestCase):
    def test_old_posts_are_dropped(self):
        items, _ = B.build(posts(
            ('2026-12-04T10:00:00Z', 'مباراة الأهلي والزمالك في الدوري المصري'),
            ('2026-12-06T20:00:00Z', 'مباراة ريال مدريد وبرشلونة في الليغا')), NOW)
        self.assertEqual([i['title_ar'] for i in items],
                         ['مباراة ريال مدريد وبرشلونة في الليغا'])

    def test_non_sport_posts_are_dropped(self):
        items, _ = B.build(posts(
            ('2026-12-06T20:00:00Z', 'افتتاح معرض الكتاب في القاهرة'),
            ('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري')), NOW)
        self.assertEqual(len(items), 1)
        self.assertIn('الدوري', items[0]['title_ar'])

    def test_duplicate_headline_is_one_item(self):
        items, _ = B.build(posts(
            ('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري'),
            ('2026-12-06T19:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري')), NOW)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['published_at'], '2026-12-06T20:00:00Z')

    def test_newest_first_and_short(self):
        items, _ = B.build(posts(
            ('2026-12-06T18:00:00Z', 'مباراة قديمة ' + 'طويل ' * 60),
            ('2026-12-06T21:00:00Z', 'مباراة حديثة ' + 'طويل ' * 60)), NOW)
        self.assertEqual(len(items), 2)
        self.assertGreater(items[0]['published_at'], items[1]['published_at'])
        for it in items:
            self.assertLessEqual(len(it['title_ar']), B.MAX_TITLE + 1)
            self.assertTrue(it['id'])

    def test_item_carries_no_source_name(self):
        items, log = B.build(posts(('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري')), NOW)
        self.assertEqual(sorted(items[0]), ['id', 'published_at', 'title_ar'])
        self.assertEqual(log[0]['channel'], 'chan')


if __name__ == '__main__':
    unittest.main()
