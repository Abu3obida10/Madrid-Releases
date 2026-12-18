"""The half that was missing: something has to go and read the page.

Owner 2026-12-10 (parent): elgoal_weekly.py parses, matches and applies, and build_match_center.py calls it on
every build - and nothing fetched the page, so the snapshot stood at 2026-12-09T22:16:00Z while the centre reported
success. The writer is tested here: a fetch that cannot happen marks the snapshot with its own attempt count
instead of leaving yesterday's read looking like today's.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fetch_elgoal_weekly as F  # noqa: E402

PAGE = '\n'.join([
    '# معلقين مباريات اليوم 2026-12-10',
    '| المباراة | القناة | المعلق | القاهرة |',
    '| أندرلخت × هوفنهايم | beIN Xtra 2 | منتصر الأزهري | 19:45 |',
])


ROWS = [{'date': '2026-12-10', 'cairo_time': '19:45', 'competition_ar': 'الدوري الأوروبي',
         'home_ar': 'أندرلخت', 'away_ar': 'هوفنهايم', 'channel_ar': 'beIN Xtra 2',
         'commentator_ar': 'منتصر الأزهري'}]


class AFetchThatHappens(unittest.TestCase):
    def test_the_rows_the_page_states_are_written_with_the_time_they_were_read(self):
        with mock.patch.object(F.elgoal_weekly, 'parse_page', return_value=list(ROWS)):
            doc = F.build_doc(PAGE, {'rule': 'the rule the file already carried'}, at='2026-12-10T12:00:00Z')
        self.assertEqual('2026-12-10T12:00:00Z', doc['read_at_utc'])
        self.assertEqual(['2026-12-10'], doc['covers_dates'])
        self.assertTrue(doc['rows'])
        self.assertEqual('the rule the file already carried', doc['rule'])
        self.assertNotIn('fetch_failed', doc)

    def test_a_successful_fetch_clears_an_older_failure(self):
        with mock.patch.object(F.elgoal_weekly, 'parse_page', return_value=list(ROWS)):
            doc = F.build_doc(PAGE, {'fetch_failed': {'at': '2026-12-09T00:00:00Z', 'attempts': 4}},
                              at='2026-12-10T12:00:00Z')
        self.assertNotIn('fetch_failed', doc)


class AFetchThatDoesNotHappen(unittest.TestCase):
    def test_the_snapshot_keeps_its_rows_and_says_how_old_they_are(self):
        prev = {'read_at_utc': '2026-12-09T22:16:00Z', 'rows': [{'home_ar': 'أ'}]}
        doc = F.fail(prev, RuntimeError('timed out'), at='2026-12-10T12:00:00Z')
        self.assertEqual('2026-12-09T22:16:00Z', doc['read_at_utc'])
        self.assertEqual(1, len(doc['rows']))
        self.assertEqual(1, doc['fetch_failed']['attempts'])
        self.assertIn('timed out', doc['fetch_failed']['error'])
        self.assertTrue(doc['fetch_failed']['note'])

    def test_every_attempt_is_counted(self):
        prev = {'read_at_utc': '2026-12-09T22:16:00Z', 'fetch_failed': {'attempts': 2}}
        doc = F.fail(prev, RuntimeError('403'), at='2026-12-10T12:00:00Z')
        self.assertEqual(3, doc['fetch_failed']['attempts'])

    def test_a_page_that_parsed_to_nothing_is_a_failure_not_an_empty_week(self):
        with mock.patch.object(F.elgoal_weekly, 'parse_page', return_value=[]):
            with mock.patch.object(F, 'get', return_value='<html>nothing</html>'):
                with mock.patch.object(F, 'SNAPSHOT', os.path.join(tempfile.mkdtemp(), 'e.json')):
                    self.assertEqual(1, F.main([]))


class AShortBodySaysWhatItIs(unittest.TestCase):
    """2026-12-18 (parent 09:36 EET): the runner got a 20 byte answer from elgoal at 00:19:57Z while the same code
    read 227,854 bytes and 56 rows from a laptop at 07:34Z. The report said `http_status=not fetched` and nothing
    else, so the one question worth asking - which server answered, from which edge, with what - had no answer.

    The rule against logging the body was written to stop a page being copied into a log. Under a kilobyte there is
    no page, and the facts that separate a block from a proxy from a truncated response are the ones it carries.
    """

    def test_a_short_body_records_its_headers_and_its_first_line(self):
        class Resp:
            status = 200
            headers = {'Content-Type': 'text/plain', 'Server': 'cloudflare', 'CF-RAY': '8b1c2d3e4f5a6b7c-CAI'}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def getcode(self):
                return 200

            def read(self):
                return b'Too Many Requests\r\n'

        with mock.patch.object(F.urllib.request, 'urlopen', lambda req, timeout=None: Resp()):
            html = F.get(F.SOURCE_URL)
        self.assertEqual(html, 'Too Many Requests\r\n')
        self.assertEqual(F.LAST_RESPONSE['server'], 'cloudflare')
        self.assertEqual(F.LAST_RESPONSE['cf_ray'], '8b1c2d3e4f5a6b7c-CAI')
        self.assertEqual(F.LAST_RESPONSE['bytes'], 19)
        self.assertIn('Too Many Requests', F.LAST_RESPONSE['head'])

    def test_the_report_prints_them(self):
        import contextlib
        import io as _io
        F.LAST_RESPONSE.clear()
        F.LAST_RESPONSE.update({'status': 200, 'content_type': 'text/plain', 'bytes': 19,
                                'server': 'cloudflare', 'cf_ray': 'abc-CAI', 'head': 'Too Many Requests'})
        err = _io.StringIO()
        with contextlib.redirect_stderr(err):
            F.say_why_it_parsed_to_nothing('Too Many Requests\r\n')
        out = err.getvalue()
        self.assertIn('short_body', out)
        self.assertIn('server=cloudflare', out)
        self.assertIn('cf_ray=abc-CAI', out)
        self.assertIn('Too Many Requests', out)

    def test_a_full_page_keeps_its_body_out_of_the_report(self):
        import contextlib
        import io as _io
        F.LAST_RESPONSE.clear()
        F.LAST_RESPONSE.update({'status': 200, 'content_type': 'text/html', 'bytes': 227854,
                                'server': 'nginx', 'cf_ray': None, 'head': '<!doctype html>'})
        err = _io.StringIO()
        with contextlib.redirect_stderr(err):
            F.say_why_it_parsed_to_nothing('<html>' + 'x' * 5000)
        self.assertNotIn('short_body', err.getvalue(), 'a body that could be a page is not quoted')

    def test_a_response_without_headers_is_still_readable(self):
        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def getcode(self):
                return 200

            def read(self):
                return b'ok'

        with mock.patch.object(F.urllib.request, 'urlopen', lambda req, timeout=None: Resp()):
            self.assertEqual('ok', F.get(F.SOURCE_URL))


if __name__ == '__main__':
    unittest.main()


class TheUrlReachesTheNetworkAsAscii(unittest.TestCase):
    """The page's path is Arabic, and a url that is not percent-encoded never reaches the network.

    Measured 2026-12-12: this file's fetch raised `UnicodeEncodeError: 'ascii' codec can't encode characters in
    position 5-10` on every run since it landed, the snapshot stood at 2026-12-09T22:16:00Z, and the failure read
    like a source that had nothing to say. `Request(url)` encodes the request line as ascii before connecting.
    """

    def test_the_source_url_is_not_ascii_before_it_is_quoted(self):
        # the defect, stated: if this ever stops raising, the test below is no longer testing the fix
        with self.assertRaises(UnicodeEncodeError):
            F.SOURCE_URL.encode('ascii')

    def test_the_request_carries_a_url_the_network_can_send(self):
        seen = {}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return '<html>صفحة</html>'.encode('utf-8')

        def fake_urlopen(req, timeout=None):
            seen['url'] = req.full_url
            return Resp()

        with mock.patch.object(F.urllib.request, 'urlopen', fake_urlopen):
            page = F.get(F.SOURCE_URL)

        self.assertIn('صفحة', page)                     # the body still decodes as utf-8
        seen['url'].encode('ascii')                     # and the url is sendable
        self.assertIn('%D9%85%D8%B9%D9%84%D9%82', seen['url'])  # «معلق» percent-encoded
