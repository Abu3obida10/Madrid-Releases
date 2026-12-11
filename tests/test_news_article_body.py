"""A feed row is a headline; the article behind it is the story.

Owner 2026-12-08 (parent): «الخبر ينزل كامل». Measured on the served file at 10:19Z: 109 of 167 items carried no
`body_ar`, and all 58 that did came from a Telegram channel, because only the channel loop ever set one.

The contract these tests hold:
  * a desk whose article container we know is read, and the story is stored in `body_ar`;
  * the headline the container repeats at its top is not stored twice - the strip prints it above the body;
  * a desk we do not know the container for is counted, never attempted: a guessed selector would put the site's
    menu and related links on the strip as the story;
  * the Google-News eight are counted as `unknown_desk`, so the number that cannot be fetched is a number and not
    a silence;
  * a story is stored whole: the ceiling sits above the longest real page body measured, and a body no longer
    than its own headline is not stored at all.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402

TITLE = 'أعضاء الزمالك يتوافدون على النادى للمشاركة فى الجمعية العمومية.. صور'
P1 = 'توافد أعضاء الجمعية العمومية لنادي الزمالك على مقر النادي، اليوم الثلاثاء، للمشاركة في أعمال الجمعية العمومية العادية، والإدلاء بأصواتهم في الانتخابات.'
P2 = 'وكانت اللجنة المشرفة على الجمعية العمومية أعلنت فتح باب التسجيل في التاسعة صباحا، على أن يستمر حتى السابعة مساء، وسط تنظيم لإجراءات التصويت.'

YOUM7 = '<html><body><div class="articleHeader">%s</div><div id="articleBody"><p>%s</p><p>%s</p></div></body></html>' % (
    TITLE, P1, P2)
AWSAT = '<html><div class="entry-article-inner"><p>%s</p><p>%s</p></div></html>' % (TITLE, P1)
GOOGLE = 'https://news.google.com/rss/articles/CBMiABC?oc=5'
# 2026-12-10: filgoal's article page, in the shape it answered that day - a `main_body` wrapper, then
# `class="article"`, then the byline in the first `class="details"` and the story in the second. The two
# `details` divs are why the outer div is the marker: the byline is a short line under ARTICLE_PARA_MIN and the
# story follows it in the same container.
# 2026-12-11: btolat's article page in the shape it answered that day - the picture block, then the story.
BTOLAT = ('<html><body><div class="article-image-top"><img src="x.jpg"/></div>'
          '<div class="article-body"><p>%s</p><p>%s</p></div></body></html>' % (P1, P2))

FILGOAL = ('<html><body><div class="main_body "><div class="article">'
           '<h1>%s</h1><p>الخميس، 10 ديسمبر 2026 - 11:44</p>'
           '<div class="details"><p>كتب : محرر رياضي</p></div>'
           '<div class="details"><p>%s</p><p>%s</p></div>'
           '</div></div></body></html>' % (TITLE, P1, P2))


def with_page(page):
    """article_body() reads through B.get; the page is handed in, so no test reaches the network."""
    return lambda url: page


class ArticleBodyTest(unittest.TestCase):
    def setUp(self):
        self._get = B.get

    def tearDown(self):
        B.get = self._get

    def test_the_story_behind_a_youm7_headline_is_stored(self):
        B.get = with_page(YOUM7)
        c = {}
        body = B.article_body('https://www.youm7.com/story/2026/12/8/x/7647507', TITLE, c)
        self.assertIn(P1, body)
        self.assertIn(P2, body)
        self.assertEqual(c.get('with_body', 0), 0)  # the caller counts it, not the reader
        self.assertNotIn('errors', c)

    def test_the_story_behind_a_filgoal_headline_is_stored(self):
        # the container is the outer `class="article"` div, so the byline and the date line sit inside the window
        # the reader scans: both are shorter than ARTICLE_PARA_MIN, which is what keeps them off the strip
        B.get = with_page(FILGOAL)
        body = B.article_body('https://www.filgoal.com/articles/543798', TITLE)
        self.assertIn(P1, body)
        self.assertIn(P2, body)
        self.assertNotIn('كتب', body)
        self.assertNotIn('11:44', body)

    def test_the_story_behind_a_btolat_headline_is_stored(self):
        # the desk the served file carried two bodyless rows from at 00:56Z; the pages answered 200 with the
        # story from its first sentence, so the missing piece was the marker, not the page
        B.get = with_page(BTOLAT)
        body = B.article_body('https://www.btolat.com/news/417695', TITLE)
        self.assertIn(P1, body)
        self.assertIn(P2, body)

    def test_a_style_block_is_not_read_as_the_story(self):
        # measured on a real almasryalyoum page: a CSS block sat inside the container and would have been served
        css = '.title{font-size: 25px;padding-right:6px;line-height: 40px;border-right: solid 7px #CC0F0F;}'
        page = ('<html><div id="articleBody"><p>%s</p><style>%s</style><p>%s</p></div></html>'
                % (P1, css, P2))
        B.get = with_page(page)
        body = B.article_body('https://www.youm7.com/story/2026/12/8/x/1', TITLE)
        self.assertIn(P1, body)
        self.assertIn(P2, body)
        self.assertNotIn('font-size', body)
        self.assertNotIn('#CC0F0F', body)

    def test_the_headline_the_container_repeats_is_not_stored_twice(self):
        B.get = with_page(AWSAT)
        body = B.article_body('https://aawsat.com/node/5350401', TITLE)
        self.assertIn(P1, body)
        self.assertFalse(body.startswith(TITLE), body[:80])

    def test_a_desk_we_do_not_know_the_container_for_is_counted_not_read(self):
        def boom(url):
            raise AssertionError('an unknown desk must not be fetched at all')
        B.get = boom
        c = {}
        self.assertIsNone(B.article_body(GOOGLE, TITLE, c))
        self.assertEqual(c.get('unknown_desk'), 1)

    def test_a_page_that_moved_its_container_is_counted(self):
        B.get = with_page('<html><div class="somewhere-else"><p>%s</p></div></html>' % P1)
        c = {}
        self.assertIsNone(B.article_body('https://www.youm7.com/story/2026/12/8/x/1', TITLE, c))
        self.assertEqual(c.get('no_container'), 1)

    def test_a_body_no_longer_than_its_own_headline_is_not_a_body(self):
        B.get = with_page('<html><div id="articleBody"><p>%s</p></div></html>' % TITLE)
        c = {}
        self.assertIsNone(B.article_body('https://www.youm7.com/story/2026/12/8/x/1', TITLE, c))
        self.assertEqual(c.get('too_short'), 1)

    def test_a_story_longer_than_the_old_ceiling_is_stored_whole(self):
        # 2026-12-11 (parent): measured on the served file at 00:56Z - 7 of the 24 bodies were exactly 900
        # characters, and those same pages held 953 to 6830. A two-thousand-character story is an ordinary
        # kooora or elwatan piece, so this is the case that has to come back whole.
        story = ' '.join([P1] * 6)
        self.assertGreater(len(story), 900)
        B.get = with_page('<html><div id="articleBody"><p>%s</p></div></html>' % story)
        body = B.article_body('https://www.youm7.com/story/2026/12/8/x/1', TITLE)
        self.assertEqual(body, story)

    def test_only_a_runaway_page_hits_the_ceiling(self):
        # the ceiling is a guard against a page that never ends, not a length the reader should ever meet
        long_para = ' '.join([P1] * 60)
        self.assertGreater(len(long_para), B.ARTICLE_BODY_MAX)
        B.get = with_page('<html><div id="articleBody"><p>%s</p></div></html>' % long_para)
        body = B.article_body('https://www.youm7.com/story/2026/12/8/x/1', TITLE)
        self.assertEqual(len(body), B.ARTICLE_BODY_MAX)

    def test_a_short_paragraph_is_a_credit_not_the_story(self):
        B.get = with_page('<html><div id="articleBody"><p>صورة أرشيفية</p><p>%s</p></div></html>' % P1)
        body = B.article_body('https://www.youm7.com/story/2026/12/8/x/1', TITLE)
        self.assertEqual(body, P1)

    def test_an_arabic_link_is_quoted_before_it_is_fetched(self):
        # the real shape of a youm7 link, and the reason the first build after this landed read
        # articles {attempted: 10, errors: 10}: urllib refuses a non-ASCII URL outright, so no request was made
        url = 'https://www.youm7.com/story/2026/12/8/\u0645\u0649-\u062c\u0645\u0639\u0629-\u0623\u0641\u0636\u0644/7647507'
        seen = []

        def capture(u):
            seen.append(u)
            return YOUM7

        B.get = capture
        body = B.article_body(url, TITLE)
        self.assertIn(P1, body)
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].isascii(), seen[0])
        self.assertIn('%D9%85', seen[0])

    def test_the_seven_desks_we_read_are_the_ones_with_a_publisher_link(self):
        hosts = [h for h, _ in B.ARTICLE_CONTAINERS]
        # 2026-12-09: c53 (sitemap body) added the three desks whose publisher list the build reads. The set is the
        # three original containers plus those three, and nothing else.
        # 2026-12-09 (Owner, parent): aljazeera.net left the set by policy, not by measurement - see the note on
        # ARTICLE_CONTAINERS. Five hosts are read for a body, and the patch's own aljazeera test is the guard that
        # it stays out.
        # 2026-12-10: filgoal joined on measurement - 11 of its 11 bodyless rows on the served file gave a story
        # (493 to 2259 characters) behind `class="article"`, and its robots.txt allows /articles/. Six hosts now.
        # 2026-12-10: masrawy joined on the same measurement - feed 10 items through quote_url, article page 200
        # with `class="article-body-wrap"` holding 16 paragraphs. Seven hosts now.
        # 2026-12-11: btolat joined on the same measurement - both of its bodyless rows on the served file
        # answered 200 with the story from the first sentence (2018 and 2339 characters). Eight hosts now.
        # 2026-12-11: almasryalyoum joined on the same measurement - 12 of its rows on the served file carried
        # `body_kind: none` while the page held the story in `class="article-details"` (page 4435348: 19
        # paragraphs, 2903 Arabic characters, read 15:30Z). Nine hosts now.
        self.assertEqual(sorted(hosts), ['aawsat.com', 'almasryalyoum.com', 'almountakhab.com', 'btolat.com',
                                         'elwatannews.com', 'filgoal.com', 'kooora.com', 'masrawy.com',
                                         'youm7.com'])
        self.assertNotIn('aljazeera.net', hosts)


class ArticleInTheBuildTest(unittest.TestCase):
    """The build stores the body on the row, and says how many it tried - the same rule as the graphic."""

    NOW = B.dt.datetime(2026, 12, 8, 11, 0, tzinfo=B.dt.timezone.utc)

    def setUp(self):
        self._get = B.get
        B.get = with_page(YOUM7)

    def tearDown(self):
        B.get = self._get

    def _feeds(self, url):
        at = '2026-12-08T10:30:00Z'
        return [{'name': 'youm7_sport', 'publish': True, 'filter_sport': False,
                 'rows': [(at, TITLE, url, False)]}]

    def test_a_publisher_link_gets_a_body(self):
        # 2026-12-10: build() collects the candidates and the pass spends the budget, so the two calls below are
        # the pair the caller makes. The rule this test pins is unchanged: one publisher link, one body, counted.
        articles = {}
        cands = []
        items, _ = B.build({}, self.NOW, feeds=self._feeds('https://www.youm7.com/story/2026/12/8/x/7647507'),
                           articles=articles, body_candidates=cands)
        B.fill_bodies_newest_first(cands, articles)
        self.assertEqual(len(items), 1)
        self.assertIn(P1, items[0]['body_ar'])
        self.assertEqual(articles.get('attempted'), 1)
        self.assertEqual(articles.get('with_body'), 1)

    def test_a_google_link_is_not_published_at_all(self):
        # 2026-12-09: a mirror row is not news on this screen - the story is one browser away and not
        # one request away, so the row is dropped and counted in the build report instead of shipped as a
        # headline nobody can open. This replaces the earlier expectation that it published with no body.
        articles = {}
        stats = {}
        items, _ = B.build({}, self.NOW, stats=stats, feeds=self._feeds(GOOGLE), articles=articles)
        self.assertEqual(items, [])
        self.assertEqual((stats.get('reasons') or {}).get('mirror_link'), 1)
        self.assertEqual(articles.get('unknown_desk', 0), 0)

    def test_no_caller_no_fetch(self):
        items, _ = B.build({}, self.NOW, feeds=self._feeds('https://www.youm7.com/story/2026/12/8/x/7647507'))
        self.assertEqual(len(items), 1)
        self.assertNotIn('body_ar', items[0])

    def test_the_cap_stops_the_fetch_past_the_ceiling(self):
        # 2026-12-10: the budget is the work in the window capped at ARTICLE_BUDGET_CEILING, not a flat ten. The
        # rule this test pins is unchanged - a build never fetches past the cap - and the cap moved to 24.
        at = '2026-12-08T10:30:00Z'
        rows = [(at, '%s %d' % (TITLE, i), 'https://www.youm7.com/story/2026/12/8/x/%d' % i, False)
                for i in range(B.ARTICLE_BUDGET_CEILING + 3)]
        articles = {}
        cands = []
        items, _ = B.build({}, self.NOW, feeds=[{'name': 'youm7_sport', 'publish': True,
                                                'filter_sport': False, 'rows': rows}], articles=articles,
                           body_candidates=cands)
        B.fill_bodies_newest_first(cands, articles, in_window=items)
        self.assertEqual(articles.get('attempted'), B.ARTICLE_BUDGET_CEILING)
        self.assertEqual(sum(1 for it in items if it.get('body_ar')), B.ARTICLE_BUDGET_CEILING)


class ArticlesAreReportedTest(unittest.TestCase):
    def test_the_health_block_carries_the_article_numbers(self):
        stats = {'articles': {'attempted': 9, 'with_body': 7, 'unknown_desk': 12}}
        block = B.source_health_block(B.dt.datetime(2026, 12, 8, 11, 45, tzinfo=B.dt.timezone.utc),
                                      {}, {}, [], {}, {}, stats)
        self.assertEqual(block['articles'], {'attempted': 9, 'with_body': 7, 'unknown_desk': 12})

    def test_an_empty_counter_is_still_a_field(self):
        block = B.source_health_block(B.dt.datetime(2026, 12, 8, 11, 45, tzinfo=B.dt.timezone.utc),
                                      {}, {}, [], {}, {}, {})
        self.assertEqual(block['articles'], {})


if __name__ == '__main__':
    unittest.main()
