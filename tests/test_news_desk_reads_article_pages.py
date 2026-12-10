"""A desk whose site lists its articles but dates none of them on the list is read from the articles themselves.

Measured 2026-12-10 05:24Z: filgoal's front page answered 200 with 27 article links and no time of day anywhere on
it, and its Google mirror answered 30 rows of which all 30 were news.google.com/rss/articles, so the desk kept
none. Each article page carries its own datePublished. The sitemap is no road either: every section of it ends at
2025-12-30 while the front page was carrying article 543777 published that morning.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_news_ticker as B  # noqa: E402
import news_desk_pages as dp  # noqa: E402

# Verbatim from https://www.filgoal.com/ at 2026-12-10T05:22Z: the front page's own article links, repeated
# twice each as the site writes them. The ids are what the reader sorts and opens.
HOME = """<a href="/articles/543773/لم-يكن-منصفا-في-قراراته-الزمالك-يتقدم-بشكوى-ضد-أمين-عمر-وأحمد-الغندور">x</a>
<a href="/articles/543773/لم-يكن-منصفا-في-قراراته-الزمالك-يتقدم-بشكوى-ضد-أمين-عمر-وأحمد-الغندور">x</a>
<a href="/articles/543776/أبطال-أوروبا-دورتموند-يحقق-فوزا-قاتلا-ضد-إنتر-وتعقد-حسابات-التأهل-قبل-النهاية-بجولتين">x</a>
<a href="/articles/543777/مورينيو-تمكنا-من-استغلال-اندفاع-دفاع-أرسنال-وقدمنا-مباراة-استثنائية">x</a>"""

# Verbatim from the article pages the same minute: the <title> and the datePublished the page publishes.
ARTICLES = {
    '543777': '<title>FilGoal | أخبار | مورينيو: تمكنا من استغلال اندفاع دفاع أرسنال.. وقدمنا مباراة استثنائية</title>'
              '"datePublished": "2026-12-10T00:38:00+02:00"',
    '543776': '<title>FilGoal | أخبار | أبطال أوروبا - دورتموند يحقق فوزا قاتلا ضد إنتر.. وتعقد حسابات التأهل قبل النهاية بجولتين</title>'
              '"datePublished": "2026-12-10T00:35:00+02:00"',
    # an article page that publishes no date at all: its row must not enter, because a time guessed from the front
    # page would put an old story on the screen as new
    '543773': '<title>FilGoal | أخبار | الزمالك يتقدم بشكوى ضد أمين عمر وأحمد الغندور</title>',
}


def desk(name):
    return [s for s in B.FEEDS if s['name'] == name][0]


def previous_run_rows(name):
    """What the last committed build kept from this desk, or None when the log does not reach back that far."""
    try:
        with open(os.path.join(ROOT, 'pipeline', 'news_ticker_log.json'), encoding='utf-8') as fh:
            row = (json.load(fh).get('feeds') or {}).get(name) or {}
    except (OSError, ValueError):
        return None
    return row.get('rows')


class TheFilGoalDeskReadsItsArticlePages(unittest.TestCase):
    def test_the_desk_is_read_from_its_own_front_page(self):
        src = desk('filgoal')
        self.assertEqual(src.get('page_kind'), 'filgoal')
        self.assertEqual(src.get('url'), 'https://www.filgoal.com/')
        self.assertNotIn('news.google.com', src['url'], 'the mirror is not a road for this desk and is not kept')

    def test_the_captured_pages_give_rows_their_own_time_and_drop_the_undated_one(self):
        def fetch(url):
            if 'articles/' in url:
                return ARTICLES[url.rsplit('/', 1)[-1]]
            return HOME

        import datetime as dt
        now = dt.datetime(2026, 12, 10, 5, 26, tzinfo=dt.timezone.utc)
        diag = {}
        rows = dp.filgoal(desk('filgoal'), now, diag, fetch=fetch)
        self.assertEqual([r[0] for r in rows], ['2026-12-09T22:38:00Z', '2026-12-09T22:35:00Z'])
        self.assertEqual([r[2] for r in rows],
                         ['https://www.filgoal.com/articles/543777', 'https://www.filgoal.com/articles/543776'])
        self.assertEqual(diag.get('undated'), 1, 'the page that carries no date must be counted, not guessed')
        for _when, title, url, _video, _summary in rows:
            self.assertTrue(title.strip())
            self.assertNotIn('FilGoal |', title)
            self.assertFalse(B.is_mirror_link(url), url)

    def test_a_page_that_will_not_load_leaves_the_desk_empty_and_never_raises(self):
        import datetime as dt
        from unittest import mock

        now = dt.datetime(2026, 12, 10, 5, 26, tzinfo=dt.timezone.utc)
        diag = {}
        with mock.patch.object(dp, '_get', side_effect=OSError('connection reset')):
            self.assertEqual(dp.read_desk(desk('filgoal'), now, diag), [])
        self.assertIn('OSError', diag.get('error', ''))

    def test_the_live_pages_that_answer_still_give_a_dated_row(self):
        """200 with rows is the desk reading. A desk that answers 200 and carries nothing is the page changing
        under the reader, but one quiet run is not proof of it: it turns red on the second run running. A desk
        that cannot be reached from this machine is an outage, not a code change, and it skips."""
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc)
        diag = {}
        rows = dp.read_desk(desk('filgoal'), now, diag)
        if diag.get('code') != 200:
            self.skipTest('the desk answered %s: %s' % (diag.get('code'), diag.get('error')))
        if not rows:
            if previous_run_rows('filgoal') == 0:
                self.fail('the desk answered 200 and carried nothing on two runs running: %s' % diag)
            self.skipTest('empty on this run: %s' % diag)
        self.assertFalse([r for r in rows if B.is_mirror_link(r[2])])
        for when, _title, _url, _video, _summary in rows:
            self.assertRegex(when, r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')


if __name__ == '__main__':
    unittest.main()
