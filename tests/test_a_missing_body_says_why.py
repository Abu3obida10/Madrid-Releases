"""A row that shows a headline instead of a story says why it has no story.

2026-12-11 (parent): ««عنوان وبس» مش حالة مقبولة من غير سبب». The served file carried 31 rows with
`body_kind: none` and nothing else - 13 of them a page that held the story (12 almasryalyoum + 1 almountakhab,
742 to 2100 characters each once the reader knew where to look), 9 a desk that answers 403 (yallakora), and 9 a
Telegram post that never carried more than its headline. The first group is a body we lost; the other two are a
body that does not exist, and the file now says which is which on the row itself.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_news_ticker as B  # noqa: E402


class AMissingBodySaysWhy(unittest.TestCase):

    def label(self, items, probe=None):
        B.label_body_kind(items, {'publisher_probe': probe or {}})
        return items

    def test_a_refused_desk_is_named_by_its_code(self):
        items = self.label([{'source': 'yallakora', 'url': 'https://www.yallakora.com/x', 'title_ar': 'خبر'}],
                           {'yallakora': {'code': 403, 'article_unreachable': True}})
        self.assertEqual(items[0]['body_kind'], 'none')
        self.assertEqual(items[0]['body_absent'], 'source_refused_403')

    def test_a_post_that_carried_only_its_headline_says_so(self):
        items = self.label([{'source': 'Arsenal_Arabic_Channel',
                             'url': 'https://t.me/Arsenal_Arabic_Channel/123', 'title_ar': 'خبر'}])
        self.assertEqual(items[0]['body_absent'], 'preview_has_title_only')

    def test_an_article_no_pass_has_reached_says_not_read(self):
        items = self.label([{'source': 'almasryalyoum',
                             'url': 'https://www.almasryalyoum.com/news/details/1', 'title_ar': 'خبر'}])
        self.assertEqual(items[0]['body_absent'], 'not_read')

    def test_a_body_that_was_read_carries_no_absence(self):
        items = self.label([{'source': 'almasryalyoum', 'url': 'https://www.almasryalyoum.com/news/details/1',
                             'title_ar': 'خبر', 'body_ar': 'نص الخبر كامل كما نشر'}])
        self.assertEqual(items[0]['body_kind'], 'article')
        self.assertNotIn('body_absent', items[0])

    def test_the_backfill_writes_the_readers_reason_on_the_row(self):
        def reader(url, title, counters, why):
            why['reason'] = 'page_has_no_story'
            return None
        items = [{'source': 'youm7_sport', 'url': 'https://www.youm7.com/story/1', 'title_ar': 'خبر'}]
        B.backfill_bodies(items, {}, fetch=reader, limit=5)
        self.assertEqual(items[0]['body_absent'], 'page_has_no_story')

    def test_the_desk_that_was_unreadable_is_readable_now(self):
        # the map is the fact the build acts on: almasryalyoum had no container, so 12 stories stayed headlines
        self.assertEqual(B.article_container('https://www.almasryalyoum.com/news/details/4435348'),
                         'class="article-details')


if __name__ == '__main__':
    unittest.main()
