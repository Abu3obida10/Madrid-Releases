"""A page that parses to nothing says what came back, in facts, and never pastes the body.

Owner 2026-12-16 20:57 (parent): the auditor read elgoal at 18:46Z and got 110 rows over 7 days, while CI read the
same page and parsed zero. The source answers, so the difference is the environment, and the run has to say which
environment it was in: status, size, content type, and whether the markup carries a challenge. It records those and
stops - nothing here tries to pass a challenge or a login.
"""
import importlib.util
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('elgoal', os.path.join(ROOT, 'scripts', 'fetch_elgoal_weekly.py'))
eg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eg)


class TheRunSaysWhatCameBack(unittest.TestCase):
    def _said(self, html, page_path=None, resp=None):
        eg.LAST_RESPONSE.clear()
        if resp:
            eg.LAST_RESPONSE.update(resp)
        buf = io.StringIO()
        old = sys.stderr
        sys.stderr = buf
        try:
            eg.say_why_it_parsed_to_nothing(html, page_path)
        finally:
            sys.stderr = old
        return buf.getvalue()

    def test_it_names_the_status_the_size_and_the_type(self):
        said = self._said('<html></html>', None, {'status': 200, 'content_type': 'text/html', 'bytes': 1234})
        self.assertIn('http_status=200', said)
        self.assertIn('content_type=text/html', said)
        self.assertIn('bytes=1234', said)

    def test_it_names_a_challenge_when_the_markup_carries_one(self):
        said = self._said('<title>Just a moment</title><div class="cf-challenge"></div>')
        self.assertIn('block_markers=', said)
        self.assertIn('cf-challenge', said)
        self.assertNotIn('block_markers=none', said)

    def test_it_says_none_when_there_is_no_marker(self):
        self.assertIn('block_markers=none', self._said('<html><body>nothing here</body></html>'))

    def test_it_never_prints_the_body(self):
        secret = 'PAYLOAD-THAT-MUST-NOT-BE-PRINTED'
        said = self._said('<html><body>%s</body></html>' % secret, None, {'status': 200})
        self.assertNotIn(secret, said)

    def test_it_says_a_local_page_file_was_the_source(self):
        said = self._said('<html></html>', '/tmp/page.html')
        self.assertIn('a local --page file', said)
        self.assertIn('http_status=not fetched', said)


if __name__ == '__main__':
    unittest.main()
