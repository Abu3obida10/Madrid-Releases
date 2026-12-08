"""The serve check has to fail on the shape that fooled a lane: 200 with an 11-byte junk body.

The data worker answers every path outside /v1/file/ with 200 and "madrid-live". A check that only
asks "did it answer" passes on that. These tests serve exactly that body from a local HTTP server and
assert the checker fails, then serve real JSON and assert it passes.
"""
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'check_served.py')


class Handler(BaseHTTPRequestHandler):
    mode = 'junk'

    def log_message(self, *a):
        pass

    def do_GET(self):                                            # noqa: N802 - http.server API
        if self.mode == 'junk':
            body, code = b'madrid-live', 200
            ctype = 'application/json; charset=utf-8'
        elif self.path.endswith('__serve_check_absent__.json') and self.mode == 'not_published':
            body, code, ctype = b'{"ok":false,"error":"not_published"}', 404, 'application/json'
        elif self.path.endswith('__serve_check_absent__.json') and self.mode == 'not_a_refusal':
            body, code, ctype = b'{"ok":true,"error":"fine"}', 404, 'application/json'
        elif self.path.endswith('__serve_check_absent__.json'):
            body, code, ctype = b'{"ok":false,"error":"unknown_file"}', 404, 'application/json'
        else:
            body, code = json.dumps({'fixtures': ['x' * 2000]}).encode(), 200
            ctype = 'application/json; charset=utf-8'
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class CheckServedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.base = 'http://127.0.0.1:%d/v1/file/' % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def run_check(self, mode):
        Handler.mode = mode
        return subprocess.run([sys.executable, SCRIPT, '--base', self.base,
                               '--paths', 'a.json,b.json'], capture_output=True, text=True)

    def test_a_catch_all_answering_200_with_junk_fails(self):
        r = self.run_check('junk')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('a.json', r.stdout)
        self.assertIn('below the', r.stdout)
        self.assertIn('expected 404', r.stdout)

    def test_a_worker_serving_real_json_passes(self):
        r = self.run_check('good')
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_a_missing_path_answering_not_published_also_passes(self):
        # The worker picks between unknown_file and not_published per request for the same absent URL (measured 6
        # and 2 across eight reads). The proof that no catch-all is in front is the 404, so both bodies pass, and
        # the check says which one answered.
        r = self.run_check('not_published')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('404 with error not_published', r.stdout)

    def test_a_404_that_is_not_a_refusal_fails(self):
        r = self.run_check('not_a_refusal')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('not a refusal', r.stdout)


if __name__ == '__main__':
    unittest.main()
