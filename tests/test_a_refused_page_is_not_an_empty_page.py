"""A refused page is a read failure, not a day with no matches.

Owner 2026-12-19 13:12 EET (parent): «`parse_state: empty_page` على صفحة `403 Forbidden` معناها إن القارئ بيفسّر
الحجب على إنه «يوم مفيهاش مباريات». الصفر ده بيقول حاجتين مختلفتين.»

Measured today: config-h answered `403 Forbidden` (nginx) on live-feed.net/tv-guide and the reader returned
`empty_page` - "a real zero". A blocked site would have been published as a day with no matches. The reader now names
three zeros, and only one of them is a result:
  page_refused  the site refused us (403/429/5xx, Access Denied, Too Many Requests) -> read failure
  page_unread   the page rendered no text at all (network/timeout)                -> read failure
  page_empty    HTTP 200 and genuinely no fixtures                               -> a real zero, written
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WRITER = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'lf_write.py')
READER = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'lf_js_logo.txt')


def run_writer(payload):
    d = tempfile.mkdtemp()
    raw = os.path.join(d, 'raw.json')
    out = os.path.join(d, 'out.json')
    with open(raw, 'w', encoding='utf-8') as fh:
        json.dump({'structured': payload}, fh, ensure_ascii=False)
    p = subprocess.run([sys.executable, WRITER, raw, out], capture_output=True, text=True)
    return p.returncode, (p.stdout or '') + (p.stderr or ''), os.path.exists(out)


class ARefusedPageIsNotAnEmptyPage(unittest.TestCase):
    def test_a_403_page_is_a_read_failure_and_writes_nothing(self):
        code, out, written = run_writer({'parse_state': 'page_refused', 'count': 0, 'candidates': {'li_fixture': 0},
                                         'matches': [], 'page_head': '403 forbidden nginx'})
        self.assertEqual(code, 2)
        self.assertFalse(written, 'a refused page must not be written as a feed')
        self.assertIn('read_failed', out)
        self.assertIn('page_refused', out)

    def test_a_page_that_did_not_render_is_a_read_failure(self):
        code, out, written = run_writer({'parse_state': 'page_unread', 'count': 0, 'matches': []})
        self.assertEqual(code, 2)
        self.assertFalse(written)
        self.assertIn('read_failed', out)

    def test_a_real_zero_is_still_written(self):
        code, out, written = run_writer({'parse_state': 'page_empty', 'count': 0, 'matches': [],
                                         'candidates': {'li_fixture': 0}})
        self.assertEqual(code, 0)
        self.assertTrue(written, 'a 200 page with no fixtures is a result and must be written')

    def test_the_reader_names_the_refusal_instead_of_calling_it_empty(self):
        src = open(READER, encoding='utf-8').read()
        self.assertIn("parse_state: 'page_refused'", src)
        self.assertIn("parse_state: 'page_unread'", src)
        self.assertIn('403 forbidden', src.lower())
        # the empty branch must no longer be the first answer for a page with no elements
        self.assertLess(src.index("parse_state: 'page_refused'"), src.index("parse_state: 'page_empty'"))


if __name__ == '__main__':
    unittest.main()
