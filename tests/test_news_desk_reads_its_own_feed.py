"""A desk that serves its own feed is read from it, not from a Google mirror.

Measured 2026-12-10 05:24Z: shorouknews' mirror answered 30 rows and all 30 were news.google.com/rss/articles,
so the desk kept none and published nothing while it read as a quiet desk. The site's own sport feed answered
200 application/rss+xml with 9 rows, every one carrying a pubDate, 9 of 9 passing the strict sport filter, and
not one mirror link.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402

# Three <item> blocks copied verbatim from https://www.shorouknews.com/sports/rss at 2026-12-10T05:24Z. Real
# markup and not a fixture written by hand: the point of the test is that the parser reads what the site sends.
CAPTURED = """<item><guid isPermaLink="true">https://www.shorouknews.com/news/view.aspx?cdate=10122026&amp;id=09f8c9af-3de3-42d2-af50-b291a66e948d</guid><link>https://www.shorouknews.com/news/view.aspx?cdate=10122026&amp;id=09f8c9af-3de3-42d2-af50-b291a66e948d</link><author>رياضة عالمية</author><title>أتلتيكو مدريد يتعثر أمام أيندهوفن ويكتفي بالتعادل في دوري أبطال أوروبا</title><description>فقد أتلتيكو مدريد نقطتين في مشواره بدوري أبطال أوروبا، بعدما تعادل مع مضيفه أيندهوفن بنتيجة 1-1، في المباراة التي جمعت الفريقين ضمن منافسات البطولة، ليغادر الفريق الإسباني المواجهة بنقطة واحدة.&lt;br/&gt;&lt;br/&gt;وفرض أتلتيكو مدريد تقدمه خلال الشوط الأول، بعدما نجح أليكس جريمالدو في تسجيل هدف المباراة الأول بالدقيقة 20، مستغلًا محاولات فريقه الهجومية، لينتهي النصف الأول من اللقاء بتقدم الفريق الإسباني بهدف دون رد.&lt;br/&gt;&lt;br/&gt;</description><pubDate>Thu, 10 Dec 2026 00:05:12 +0200</pubDate></item>
<item><guid isPermaLink="true">https://www.shorouknews.com/news/view.aspx?cdate=10122026&amp;id=89848dbe-d4cb-4df4-96b1-3f190d55ce48</guid><link>https://www.shorouknews.com/news/view.aspx?cdate=10122026&amp;id=89848dbe-d4cb-4df4-96b1-3f190d55ce48</link><author>رياضة عالمية</author><title>دورتموند يقلب الطاولة على إنتر ميلان ويخطف فوزًا قاتلًا بدوري أبطال أوروبا</title><description>حقق بوروسيا دورتموند انتصارًا ثمينًا على حساب إنتر ميلان بنتيجة 2-1، في مواجهة مثيرة ضمن منافسات دوري أبطال أوروبا، بعدما نجح الفريق الألماني في العودة بالنتيجة وحسم اللقاء بهدف قاتل في الدقائق الأخيرة.&lt;br/&gt;&lt;br/&gt;وبدأت المباراة بتقدم إنتر ميلان في الدقيقة 43، عندما استغل فيديريكو ديماركو تمريرة متقنة من لاوتارو مارتينيز، ليسدد الكرة بنجاح داخل الشباك، مانحًا فريقه الأفضلية قبل نهاية الشوط الأول.&lt;br/&gt;&lt;br/&gt;</description><pubDate>Thu, 10 Dec 2026 00:03:31 +0200</pubDate></item>
<item><guid isPermaLink="true">https://www.shorouknews.com/news/view.aspx?cdate=09122026&amp;id=ef73db70-387c-41bb-a73e-1dbbc4674372</guid><link>https://www.shorouknews.com/news/view.aspx?cdate=09122026&amp;id=ef73db70-387c-41bb-a73e-1dbbc4674372</link><author>رياضة محلية</author><title>ميدو: أتمنى أن يكون حازم إمام رئيسا لنادي الزمالك يوما ما</title><description>كشف أحمد حسام ميدو، نجم الزمالك السابق، عن أمنيته بتولي حازم إمام رئاسة القلعة البيضاء في يوم من الأيام، مؤكدًا أن الثعلب يمتلك تاريخًا كبيرًا داخل النادي.&lt;br/&gt;&lt;br/&gt;وقال ميدو عبر برنامجه أوضة اللبس، إن حازم إمام لا يحب الدخول في المشكلات، موضحًا أن شخصيته تميل إلى الابتعاد عن الصراعات، وهو ما يميزه في التعامل مع مختلف المواقف.&lt;br/&gt;&lt;br/&gt;</description><pubDate>Wed, 09 Dec 2026 23:55:42 +0200</pubDate></item>"""


def desk(name):
    return [s for s in B.FEEDS if s['name'] == name][0]


def previous_run_rows(name):
    """What the last committed build kept from this desk, or None when the log does not reach back that far."""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               'pipeline', 'news_ticker_log.json'), encoding='utf-8') as fh:
            row = (json.load(fh).get('feeds') or {}).get(name) or {}
    except (OSError, ValueError):
        return None
    return row.get('rows')


class TheShoroukDeskReadsTheFeedTheSiteServes(unittest.TestCase):
    def test_the_desk_reads_the_sites_feed_and_not_the_mirror(self):
        src = desk('shorouknews')
        self.assertFalse(B.is_mirror_link(src['url']), src['url'])
        self.assertIn('shorouknews.com', src['url'])

    def test_the_captured_answer_parses_into_rows_that_carry_their_own_time(self):
        rows = B.parse_feed('<rss><channel>' + CAPTURED + '</channel></rss>', desk('shorouknews'), {})
        self.assertGreaterEqual(len(rows), 3)
        for when, title, url, _video, _summary in rows:
            self.assertRegex(when, r'^2026-12-0\dT\d\d:\d\d:\d\dZ$')
            self.assertTrue(title.strip())
            self.assertFalse(B.is_mirror_link(url), url)

    def test_a_row_that_does_not_name_the_sport_is_still_dropped(self):
        self.assertTrue(desk('shorouknews')['filter_sport'])
        self.assertFalse(B.is_sport('أسعار الذهب اليوم في مصر', strict=True))

    def test_the_live_feed_that_answers_is_still_parsed(self):
        """A feed that answers 200 and parses to nothing is the page changing under the parser, but one quiet run
        is not proof of it: it turns red on the second run running. A desk that cannot be reached from this
        machine is an outage, not a code change, so it skips."""
        src = desk('shorouknews')
        diag = {}
        try:
            text, _retried = B.fetch_feed(src, None, diag)
        except Exception as exc:  # noqa: BLE001 - no route to the desk is an outage, not a parser fault
            self.skipTest('the desk could not be reached: %s' % exc)
        if diag.get('code') != 200:
            self.skipTest('the desk answered %s' % diag.get('code'))
        rows = B.parse_feed(text, src, diag)
        if not rows:
            if previous_run_rows('shorouknews') == 0:
                self.fail('the feed answered 200 and carried nothing on two runs running: %s' % diag)
            self.skipTest('empty on this run: %s' % diag)
        self.assertFalse([r for r in rows if B.is_mirror_link(r[2])])


if __name__ == '__main__':
    unittest.main()
