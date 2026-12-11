"""A desk whose own address refuses the runner is read at its declared backup, and still counts as failed.

Measured 2026-12-11 11:04Z: masrawy's own feed answers 200 from outside the runner and 403 from inside it. The desk
went dark on the strip, the served row said `state: failed`, and the status file said `sources_failed: 0` with the
desk counted as "not carried" - a choice, which is the one thing a block is not. Both halves are pinned here: the
backup road that keeps the desk on the strip, and the counter that keeps the block visible while it lasts.
"""
import os
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_news_ticker as T  # noqa: E402

# Two rows of the real Bing News answer for site:masrawy.com, measured 2026-12-11 11:10Z. The link is a tracker
# whose `url` parameter carries the publisher's own page; the second row is another outlet's story, which a search
# for one desk answers with as well.
BING = """<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>masrawy</title>
<item><title>غزل المحلة يعترض على الأخطاء التحكيمية أمام الأهلي</title>
<link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;aid=&amp;tid=6b1bda062ee54d76b6a0578&amp;url=https%3a%2f%2fwww.masrawy.com%2fnews%2fnews_sport%2fdetails%2f2026%2f12%2f10%2f3092405%2fx</link>
<pubDate>Thu, 10 Dec 2026 13:20:00 GMT</pubDate></item>
<item><title>مواعيد مباريات الدوري السعودي اليوم</title>
<link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fwww.youm7.com%2fstory%2f1</link>
<pubDate>Fri, 11 Dec 2026 02:01:00 GMT</pubDate></item>
</channel></rss>"""

MASRAWY = next(f for f in T.FEEDS if f['name'] == 'masrawy')


class ABlockedDeskIsReadAtItsBackup(unittest.TestCase):

    def test_the_desk_declares_a_backup_on_another_host(self):
        alts = MASRAWY.get('alternates') or []
        self.assertTrue(alts, 'every external source carries a documented backup')
        host = urllib.parse.urlparse(alts[0]['url']).hostname or ''
        self.assertNotIn('masrawy', host, 'a backup on the same host does not survive an egress block')
        self.assertEqual(alts[0].get('link_param'), 'url')

    def test_a_blocked_desk_is_refused_and_not_a_decision(self):
        # a 403 from the runner is an event, so it is a failure; "not carried" is a choice and nothing can lift it
        self.assertNotIn('not_carried_on', MASRAWY)

    def test_a_tracker_link_is_replaced_by_the_page_it_carries(self):
        rows = T._alternate_rows(T.parse_feed(BING, MASRAWY, {}), MASRAWY['alternates'][0], MASRAWY)
        links = [r[2] for r in rows]
        self.assertEqual(len(rows), 1, 'the other outlet\'s story is not this desk')
        self.assertTrue(links[0].startswith('https://www.masrawy.com/news/news_sport/details/'), links[0])
        self.assertNotIn('bing.com', links[0])

    def test_the_backup_is_read_when_the_primary_cannot_be(self):
        real = T.fetch_feed
        T.fetch_feed = lambda src, now=None, diag=None: (BING, False)
        try:
            rows, served_by, tries = T.try_alternates(MASRAWY, [], None)
        finally:
            T.fetch_feed = real
        self.assertEqual(served_by, MASRAWY['alternates'][0]['url'])
        self.assertEqual(len(rows), 1)
        self.assertEqual(tries[0]['rows'], 1, 'the row says what the backup carried for this desk')

    def test_a_desk_blocked_at_its_own_address_counts_as_failed(self):
        # the strip was served by the backup and the road we meant to use was not: both facts, one verdict
        served_by_backup = {'ok': True, 'blocked_primary': True, 'error': 'blocked: HTTP Error 403: Forbidden'}
        self.assertTrue(T.feed_failed('masrawy', served_by_backup))
        self.assertTrue(T.feed_failed('masrawy', {'ok': False, 'error': 'blocked: HTTP Error 403: Forbidden'}))
        # a desk that was read is not a failure, whatever else its row carries
        self.assertFalse(T.feed_failed('masrawy', {'ok': True, 'rows': 12}))

    def test_a_desk_excluded_by_a_measured_decision_is_not_a_failure(self):
        # the other half of the rule: a site that refuses every address is a choice, recorded with the code that
        # excluded it, and a choice is the one thing a block is not
        T.FEEDS_BY_NAME['a_site_that_refuses'] = {'name': 'a_site_that_refuses', 'not_carried_on': (403,),
                                                  'not_carried_why': 'the site refuses every address'}
        try:
            self.assertFalse(T.feed_failed('a_site_that_refuses', {'ok': False, 'status_code': 403}))
            self.assertTrue(T.feed_failed('a_site_that_refuses', {'ok': False, 'status_code': 500}))
        finally:
            T.FEEDS_BY_NAME.pop('a_site_that_refuses', None)


if __name__ == '__main__':
    unittest.main()
