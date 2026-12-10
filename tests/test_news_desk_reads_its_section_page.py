"""A desk whose section page pairs a publish time with a link is read from those pairs, not from a mirror.

Measured 2026-12-10 06:18Z on https://www.almasryalyoum.com/section/index/8: the page a plain GET returns is 200
and 368331 bytes with 82 article links, and only the `div.time-title` blocks carry a time - `div.timeRed` holding
`dd-mm-yyyy hh:mm` in Cairo wall clock beside the link and its headline. Twelve of those, newest first, 07:51 down
to 01:26. The desk's Google mirror answered 30 rows and all 30 were news.google.com/rss/articles, so the desk kept
none and published nothing while it read as a quiet desk.
"""
import datetime as dt
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_news_ticker as B  # noqa: E402
import news_desk_pages as dp  # noqa: E402

# The blocks verbatim from the page at 06:18Z, with the fourth one the page also carries: a time-title block whose
# time is empty. Its row must not enter, because the only other clock available is the build's.
CAPTURED = """
<div class="time-title">
    <div class="timeRed">
        10-12-2026 07:51
    </div>
    <a class="article-title title3 line-clamp-2" href="/news/details/4434154"
       title="«تقليل عدد الألعاب».. كمال درويش يكشف الحل للخروج من أزمات الزمالك">
        <p>«تقليل عدد الألعاب»..</p>
    </a>
</div>
<div class="time-title">
    <div class="timeRed">
        10-12-2026 07:18
    </div>
    <a class="article-title title3 line-clamp-2" href="/news/details/4434148"
       title="حرس الحدود يلتقي الترسانة في افتتاح الجولة الـ16 بدوري المحترفين">
        <p>حرس الحدود</p>
    </a>
</div>
<div class="time-title">
    <div class="timeRed">
        10-12-2026 06:52
    </div>
    <a class="article-title title3 line-clamp-2" href="/news/details/4434136"
       title="نجم غزل المحلة السابق: لاعبو الزمالك يواجهون ظروفًا صعبة.. ومعتمد جمال يعاني بسبب كثرة الإصابات">
        <p>نجم غزل المحلة</p>
    </a>
</div>
<div class="time-title">
    <div class="timeRed">
    </div>
    <a class="article-title title3 line-clamp-2" href="/news/details/4434000" title="خبر بلا وقت منشور">
        <p>خبر بلا وقت</p>
    </a>
</div>
"""

NOW = dt.datetime(2026, 12, 10, 6, 20, tzinfo=dt.timezone.utc)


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


class TheAlmasryalyoumDeskReadsItsSectionPage(unittest.TestCase):
    def test_the_desk_is_read_from_its_own_section_page(self):
        src = desk('almasryalyoum')
        self.assertEqual(src.get('page_kind'), 'almasryalyoum')
        self.assertEqual(src.get('url'), 'https://www.almasryalyoum.com/section/index/8')
        self.assertNotIn('news.google.com', src['url'], 'the mirror is not a road for this desk and is not kept')

    def test_the_captured_blocks_give_each_row_the_pages_own_cairo_clock(self):
        rows = dp.almasryalyoum(desk('almasryalyoum'), NOW, {}, fetch=lambda url: CAPTURED)
        self.assertEqual([r[0] for r in rows],
                         ['2026-12-10T05:51:00Z', '2026-12-10T05:18:00Z', '2026-12-10T04:52:00Z'])
        self.assertEqual([r[2] for r in rows],
                         ['https://www.almasryalyoum.com/news/details/4434154',
                          'https://www.almasryalyoum.com/news/details/4434148',
                          'https://www.almasryalyoum.com/news/details/4434136'])
        self.assertIn('كمال درويش', rows[0][1])
        self.assertNotIn('<p>', rows[0][1])

    def test_a_block_with_no_time_is_counted_and_left_out(self):
        diag = {}
        rows = dp.almasryalyoum(desk('almasryalyoum'), NOW, diag, fetch=lambda url: CAPTURED)
        self.assertEqual(diag.get('undated'), 1)
        self.assertEqual(diag.get('items'), 4)
        self.assertFalse([r for r in rows if '4434000' in r[2]],
                         'a row with no readable time is dropped, never given the build clock')

    def test_a_page_that_will_not_load_leaves_the_desk_empty_and_never_raises(self):
        diag = {}
        with mock.patch.object(dp, '_get', side_effect=OSError('connection reset')):
            self.assertEqual(dp.read_desk(desk('almasryalyoum'), NOW, diag), [])
        self.assertIn('OSError', diag.get('error', ''))

    def test_the_live_page_that_answers_still_gives_a_dated_row(self):
        """200 with rows is the desk reading. A desk that answers 200 and carries nothing is the page changing
        under the reader, but one quiet run is not proof of it: it turns red on the second run running. A desk
        that cannot be reached from this machine is an outage, not a code change, and it skips."""
        now = dt.datetime.now(dt.timezone.utc)
        diag = {}
        rows = dp.read_desk(desk('almasryalyoum'), now, diag)
        if diag.get('code') != 200:
            self.skipTest('the desk answered %s: %s' % (diag.get('code'), diag.get('error')))
        if not rows:
            if previous_run_rows('almasryalyoum') == 0:
                self.fail('the desk answered 200 and carried nothing on two runs running: %s' % diag)
            self.skipTest('empty on this run: %s' % diag)
        self.assertFalse([r for r in rows if B.is_mirror_link(r[2])])
        for when, title, _url, _video, _summary in rows:
            self.assertRegex(when, r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
            self.assertTrue(title.strip())


if __name__ == '__main__':
    unittest.main()
