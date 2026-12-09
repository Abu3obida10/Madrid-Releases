"""The channel lane indexes the days it needs, and falls back rather than writing an empty day.

Measured 2026-12-09: `/ar/tomorrow_matches` answers 404 and `/ar/fixtures` carries one `data-date`, so no fixture
beyond today could ever be indexed and 43 followed fixtures for the next day were never asked about at all. These
tests hold the two things that make the replacement safe: the date field is built from the date, and a day the
endpoint does not answer falls back to the page the lane read before.
"""
import datetime as dt
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import ys_channel_layer as L  # noqa: E402

BLOCK = ('<div class="matches-wrapper"><a href="https://www.ysscores.com/ar/match/6112520/'
         'Riga-FC-vs-Atalanta-BC" home_name="ريغا" away_name="أتالانتا">x</a></div>')


class TheDateFieldIsBuiltFromTheDate(unittest.TestCase):
    def test_the_format_the_page_carries(self):
        self.assertEqual(L.day_locale(dt.date(2026, 12, 10)), 'December 10,2026')

    def test_a_single_digit_day_keeps_its_digit(self):
        self.assertEqual(L.day_locale(dt.date(2026, 1, 5)), 'January 5,2026')

    def test_every_month_has_its_own_name(self):
        names = {L.day_locale(dt.date(2026, m, 1)).split(' ')[0] for m in range(1, 13)}
        self.assertEqual(len(names), 12)

    def test_the_request_carries_that_field_and_the_ajax_header(self):
        seen = []

        class _Resp:
            def read(self):
                return b'<html></html>'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class _Opener:
            addheaders = None

            def open(self, req, timeout=None):
                seen.append(req)
                return _Resp()

        with mock.patch.object(L.urllib.request, 'build_opener', lambda *a, **k: _Opener()):
            L.fetch_day(dt.date(2026, 12, 10))
        self.assertEqual(len(seen), 2, 'one GET for the cookie, one POST for the day')
        self.assertEqual(seen[1].data, b'get_date=December+10%2C2026')
        self.assertEqual(seen[1].get_header('X-requested-with'), 'XMLHttpRequest')


class TheIndexAsksTheDayEndpoint(unittest.TestCase):
    def test_a_day_the_endpoint_answers_is_indexed(self):
        days = []

        def fake_fetch_day(day):
            days.append(day)
            return BLOCK

        with mock.patch.object(L, 'fetch_day', fake_fetch_day), \
                mock.patch.object(L, 'get', side_effect=AssertionError('the page must not be read')):
            idx = L.ys_index(need_tomorrow=True, gap=0)
        self.assertEqual(len(days), 2)
        self.assertEqual(days[1], days[0] + dt.timedelta(days=1))
        self.assertEqual(idx.get('6112520'), ('ريغا', 'أتالانتا'))

    def test_a_refused_endpoint_falls_back_to_the_listing_page(self):
        paths = []

        def fake_get(url):
            paths.append(url)
            return BLOCK

        with mock.patch.object(L, 'fetch_day', side_effect=RuntimeError('405')), \
                mock.patch.object(L, 'get', fake_get):
            idx = L.ys_index(need_tomorrow=True, gap=0)
        self.assertEqual(len(paths), 2, 'both days fall back, one page each')
        self.assertIn('/ar/today_matches', paths[0])
        self.assertEqual(idx.get('6112520'), ('ريغا', 'أتالانتا'))

    def test_an_empty_answer_is_a_failure_not_an_empty_day(self):
        with mock.patch.object(L, 'fetch_day', lambda day: '<html>no fixtures</html>'), \
                mock.patch.object(L, 'get', lambda url: BLOCK):
            idx = L.ys_index(need_tomorrow=True, gap=0)
        self.assertEqual(idx.get('6112520'), ('ريغا', 'أتالانتا'),
                         'an empty endpoint answer must not shadow the page that does carry the day')

    def test_nothing_answering_is_an_empty_index_and_not_a_crash(self):
        with mock.patch.object(L, 'fetch_day', side_effect=RuntimeError('down')), \
                mock.patch.object(L, 'get', side_effect=RuntimeError('down')):
            self.assertEqual(L.ys_index(need_tomorrow=False, gap=0), {})

    def test_today_alone_does_not_ask_for_tomorrow(self):
        days = []
        with mock.patch.object(L, 'fetch_day', lambda day: (days.append(day), BLOCK)[1]), \
                mock.patch.object(L, 'get', side_effect=AssertionError('no page needed')):
            L.ys_index(need_tomorrow=False, gap=0)
        self.assertEqual(len(days), 1)


if __name__ == '__main__':
    unittest.main()
