"""A whole-paper feed is read on its own tags, and a desk can carry more than one sport tag.

Measured on aawsat's feed 2026-12-12: 56 items tagged رياضة عالمية and 34 رياضة سعودية, against 29 المشرق العربي,
26 الاقتصاد and 24 شؤون إقليمية in the same response. The channel is named sport and its address is the whole
paper, so the word filter alone let four world-news items through - one of them about Cuba.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_news_ticker as news


def feed(*cats):
    items = ''.join('<item><title>خبر %d</title><link>https://a.b/%d</link>'
                    '<pubDate>Sat, 12 Dec 2026 1%d:00:00 +0000</pubDate>%s'
                    '<description>وصف</description></item>'
                    % (i, i, i, ''.join('<category>%s</category>' % c for c in cs))
                    for i, cs in enumerate(cats))
    return '<?xml version="1.0"?><rss><channel>%s</channel></rss>' % items


class SportCategory(unittest.TestCase):
    def test_one_tag_keeps_only_that_tag(self):
        diag = {}
        rows = news.parse_feed(feed(('رياضة',), ('سياسة',)), {'sport_category': 'رياضة'}, diag)
        self.assertEqual(len(rows), 1)
        self.assertEqual(diag.get('category_not_sport'), 1)

    def test_a_desk_with_two_sport_tags_keeps_both(self):
        diag = {}
        rows = news.parse_feed(feed(('رياضة عالمية',), ('رياضة سعودية',), ('الاقتصاد',)),
                               {'sport_category': ('رياضة عالمية', 'رياضة سعودية')}, diag)
        self.assertEqual(len(rows), 2)
        self.assertEqual(diag.get('category_not_sport'), 1)

    def test_an_untagged_row_is_not_sport(self):
        diag = {}
        rows = news.parse_feed(feed((), ('رياضة',)), {'sport_category': ('رياضة',)}, diag)
        self.assertEqual(len(rows), 1)
        self.assertEqual(diag.get('category_not_sport'), 1)

    def test_a_desk_with_no_tag_rule_keeps_everything(self):
        rows = news.parse_feed(feed(('سياسة',), ()), {}, {})
        self.assertEqual(len(rows), 2)


if __name__ == '__main__':
    unittest.main()
