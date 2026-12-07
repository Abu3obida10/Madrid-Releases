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
            # the data carries the whole title: no ellipsis added here, however long the post is
            self.assertFalse(it['title_ar'].endswith('…'))
            self.assertGreater(len(it['title_ar']), 110)
            self.assertTrue(it['id'])

    def test_item_carries_no_source_name(self):
        items, log = B.build(posts(('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري')), NOW)
        self.assertEqual(sorted(items[0]), ['id', 'published_at', 'title_ar'])
        self.assertEqual(log[0]['channel'], 'chan')


if __name__ == '__main__':
    unittest.main()

class ServedSourceHealth(unittest.TestCase):
    """The app reads news.json and nothing else: the source health has to be in there.

    Owner 2026-12-07 (parent): a status file under health/ is unreachable to the app, because the worker serves root
    names only. So the served ticker file carries the health of its own sources, and a channel that failed is named
    with its error rather than only thinning the strip.
    """

    def setUp(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'news.json')
        with open(path, encoding='utf-8') as f:
            self.doc = json.load(f)

    def test_the_served_file_carries_source_health(self):
        h = self.doc.get('source_health') or {}
        for field in ('checked_at', 'ok', 'channels_read', 'channels_total', 'failed'):
            self.assertIn(field, h)
        self.assertIsInstance(h['failed'], list)
        self.assertEqual(h['ok'], not h['failed'])

    def test_every_source_is_named_and_a_failure_carries_its_reason(self):
        sources = self.doc.get('sources')
        self.assertIsInstance(sources, list)
        self.assertTrue(sources, 'the served file must say which sources it read')
        for s in sources:
            self.assertTrue(s.get('name'))
            self.assertTrue(str(s.get('url') or '').startswith('https://t.me/s/'))
            if not s.get('ok'):
                self.assertTrue(str(s.get('error') or '').strip(), s.get('name'))

    def test_the_counts_agree_with_the_list(self):
        h = self.doc['source_health']
        self.assertEqual(len(self.doc['sources']), h['channels_total'])
        self.assertEqual(h['channels_read'], sum(1 for s in self.doc['sources'] if s.get('ok')))
        self.assertEqual(h['failed'], sorted(s['name'] for s in self.doc['sources'] if not s.get('ok')))

