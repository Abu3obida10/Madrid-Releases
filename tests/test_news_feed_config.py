"""The feed list itself: a desk that answers with the wrong pages publishes nothing, however good the filter.

Owner 2026-12-08 (parent): elwatannews answered with thirty general rows every cycle - the fast train, a
corruption committee, a horoscope - and the strict sport filter dropped all thirty, correctly, so the desk
published nothing and its last line on the strip left at 03:46Z. The site serves no RSS of its own, so the
query is the only place the sport can be named. Measured at 02:40Z with the query below: thirty rows and four
to seven that survive the strict filter and the clips, newest inside the last hour.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402
class ElWatanSportQuery(unittest.TestCase):
    """Owner 2026-12-08 (parent): a desk that answers with thirty general rows and publishes nothing, cycle
    after cycle, is a dead desk and not a quiet one.

    elwatannews was reading the newspaper's front page, so every row was dropped by the strict sport filter and
    the desk never published. The site serves no RSS of its own (/rss and /rss/sport are 404), so the query is
    the only place the sport can be named. Measured at 02:40Z: thirty rows, four to seven that survive the
    strict filter and the clips, newest inside the last hour.
    """

    def src(self):
        return [s for s in B.FEEDS if s['name'] == 'elwatannews'][0]

    def test_the_query_names_the_sport_not_the_front_page(self):
        import urllib.parse
        url = self.src()['url']
        query = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(url).query)['q'][0])
        self.assertIn('site:elwatannews.com', query)
        for word in ('الدوري', 'مباراة', 'كرة القدم', 'الأهلي', 'الزمالك'):
            self.assertIn(word, query)

    def test_the_url_is_ascii_so_the_fetch_can_send_it(self):
        self.assertTrue(self.src()['url'].isascii(), self.src()['url'])

    def test_the_desk_still_goes_through_the_sport_filter(self):
        self.assertTrue(self.src()['filter_sport'])
