#!/usr/bin/env python3
"""A url that carries text is percent-encoded before it reaches the network.

Owner 2026-12-09 (parent 19:05): seven fixtures failed to read twice and were filed as a source that does not
cover them. The source answered every time - `urllib.request.Request` raised `UnicodeEncodeError` while it
encoded the request line, because the slug carried a diacritic (Poznań, Beşiktaş, Lillestrøm, Nordsjælland,
Mjällby, Žalgiris, União). Every script with a fetch helper had the same shape: `Request(url)` with the caller's
url untouched. These tests hold the helper and the rule.
"""
import ast
import os
import sys
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), 'scripts')
sys.path.insert(0, SCRIPTS)

from net_url import quote_url  # noqa: E402

# the seven links that failed on 2026-12-09, verbatim
FAILED = [
    'https://www.ysscores.com/ar/match/6112273/Real-Sociedad-vs-SC-União-Torreense',
    'https://www.ysscores.com/ar/match/6112319/Lech-Poznań-vs-Ferencvárosi-TC',
    'https://www.ysscores.com/ar/match/6112381/Levski-Sofia-vs-Lillestrøm-SK',
    'https://www.ysscores.com/ar/match/6112245/Bayer-04-Leverkusen-vs-Beşiktaş-JK',
    'https://www.ysscores.com/ar/match/6112525/HNK-Hajduk-Split-vs-FC-Nordsjælland',
    'https://www.ysscores.com/ar/match/6112547/Mjällby-AIF-vs-Pafos-FC',
    'https://www.ysscores.com/ar/match/6112555/KF-Egnatia-vs-FK-Kauno-Žalgiris',
]

NAMES = {'url', 'u', 'loc', 'URL', 'SEARCH_URL', 'LIVE_CENTER'}


class QuoteUrl(unittest.TestCase):
    def test_every_link_that_failed_becomes_ascii(self):
        for u in FAILED:
            got = quote_url(u)
            got.encode('ascii')  # this is the line that used to raise inside urllib
            self.assertEqual(urllib.parse.unquote(got), u)

    def test_the_id_and_the_path_survive(self):
        got = quote_url(FAILED[1])
        self.assertTrue(got.startswith('https://www.ysscores.com/ar/match/6112319/'))
        self.assertIn('Lech-Pozna%C5%84', got)

    def test_an_arabic_slug_is_encoded_too(self):
        got = quote_url('https://example.test/ar/team/103017/السويس-بتروجيت')
        got.encode('ascii')
        self.assertEqual(urllib.parse.unquote(got).endswith('السويس-بتروجيت'), True)

    def test_an_already_encoded_url_is_not_encoded_twice(self):
        once = quote_url(FAILED[1])
        self.assertEqual(quote_url(once), once)

    def test_a_plain_url_is_unchanged(self):
        u = 'https://webws.365scores.com/web/game/?gameId=4884295&appTypeId=5'
        self.assertEqual(quote_url(u), u)

    def test_none_and_empty_pass_through(self):
        self.assertIsNone(quote_url(None))
        self.assertEqual(quote_url(''), '')


class EveryFetchIsQuoted(unittest.TestCase):
    """No script may hand a caller's url to the network unencoded."""

    def test_no_fetch_call_takes_a_bare_url(self):
        offenders = []
        for fn in sorted(os.listdir(SCRIPTS)):
            if not fn.endswith('.py') or fn == 'net_url.py':
                continue
            src = open(os.path.join(SCRIPTS, fn), encoding='utf-8').read()
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                f = node.func
                name = (f.attr if isinstance(f, ast.Attribute) else f.id) if isinstance(
                    f, (ast.Attribute, ast.Name)) else None
                if name not in ('Request', 'urlopen'):
                    continue
                a0 = node.args[0]
                if isinstance(a0, ast.Call):
                    continue  # Request(quote_url(x)) or urlopen(Request(quote_url(x)))
                if isinstance(a0, ast.Name) and a0.id in NAMES:
                    offenders.append('%s:%d %s(%s)' % (fn, node.lineno, name, a0.id))
        self.assertEqual(offenders, [], 'unencoded url handed to the network: %s' % offenders)

    def test_every_script_that_fetches_imports_the_helper(self):
        missing = []
        for fn in sorted(os.listdir(SCRIPTS)):
            if not fn.endswith('.py') or fn == 'net_url.py':
                continue
            src = open(os.path.join(SCRIPTS, fn), encoding='utf-8').read()
            if 'urllib.request.Request(' not in src and 'urllib.request.urlopen(' not in src:
                continue
            if 'quote_url' not in src:
                missing.append(fn)
        self.assertEqual(missing, [], 'fetches a url with no quoting helper: %s' % missing)


if __name__ == '__main__':
    unittest.main()
