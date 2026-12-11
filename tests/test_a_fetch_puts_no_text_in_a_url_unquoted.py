"""A URL built from a name must go through quote_url, or the page 400s and reads like an empty source.

`net_url.py` says it in its own words: the failure "reads like the source refusing to answer". Measured on
2026-12-11: 165 fetch calls outside tests, 61 files using `quote_url`, and the live defect was in two of them
(`championship/%s-goals` by slug). The thirteen files that fetch without `quote_url` were read line by line and
every URL in them carries a number, a date or an API path - safe today, and one edit away from not being.

So this is a detector, not a comment in thirteen files. It flags a fetch whose URL interpolates a variable whose
name says it holds text (name, slug, team, title, query, competition, club, player, coach, referee, venue) and
whose expression carries no `quote_url`. It is deliberately narrow: it is written to catch the case that happened,
and the two cases below prove it can still see one.
"""
import ast
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEARCH_DIRS = ('scripts', 'pipeline', 'feed_gate', 'audit', 'lineups_lane', 'publish')
TEXTISH = re.compile(r'(name|slug|team|title|query|competition|club|player|coach|referee|venue|search)', re.I)
# A constant is a path somebody wrote out, and an id is a number: neither is text that needs quoting. The rule is
# deliberately about a variable whose name says it holds a word a source gave us.
NUMERICISH = re.compile(r'(_ids?|^ids?$|_num|_count|_key|_index)$', re.I)


def _is_text_name(name):
    if not TEXTISH.search(name) or name.isupper() or NUMERICISH.search(name):
        return False
    return True


def _names_in(node):
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            yield sub.id
        elif isinstance(sub, ast.Attribute):
            yield sub.attr


def _quoted(node):
    """True when this expression passes its text through quote_url somewhere."""
    return any((getattr(n.func, 'id', None) or getattr(n.func, 'attr', None)) in ('quote_url', 'quote')
               for n in ast.walk(node) if isinstance(n, ast.Call))


def _quoting_helpers(tree):
    """Module-level functions that percent-encode their own url argument.

    `workflow_lane_guard.py` builds a url at the call site and hands it to its own `get(url, token)`, which wraps it
    in `quote_url` before the Request. Reading only the call site called that a defect. The rule is unchanged - no
    text reaches a url unquoted - so the helper is checked rather than trusted: its body has to quote something.
    """
    helpers = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        args = {a.arg for a in node.args.args}
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call) and (getattr(sub.func, 'id', None) or
                                              getattr(sub.func, 'attr', None)) == 'quote_url':
                if any(isinstance(a, ast.Name) and a.id in args for a in sub.args):
                    helpers.add(node.name)
    return helpers


def unquoted_text_urls(source, tree):
    """Every (line, why) where a fetch interpolates text without quote_url."""
    found = []
    quotes_inside = _quoting_helpers(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        fname = getattr(func, 'id', None) or getattr(func, 'attr', None)
        if fname not in ('Request', 'urlopen', 'get', 'post'):
            continue
        # a bare `get` is also dict.get: only a call whose argument is a URL is a fetch
        first = node.args[0] if node.args else None
        looks_like_url = (isinstance(first, ast.Constant) and isinstance(first.value, str)
                          and 'http' in first.value) or isinstance(first, (ast.BinOp, ast.JoinedStr))
        if fname in ('get', 'post'):
            # `row.get(...)` is a dict; the module's own `get(url)` is a fetch
            if not isinstance(func, ast.Name) or not looks_like_url:
                continue
        if isinstance(func, ast.Name) and func.id in quotes_inside:
            continue
        for arg in node.args:
            if _quoted(arg):
                continue
            risky = []
            for sub in ast.walk(arg):
                if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Mod):
                    risky.extend(n for n in _names_in(sub) if _is_text_name(n))
                if isinstance(sub, ast.JoinedStr):
                    risky.extend(n for n in _names_in(sub) if _is_text_name(n))
            if risky:
                found.append((node.lineno, sorted(set(risky))))
                break
    return found


class TheDetectorSeesTheCaseThatHappened(unittest.TestCase):
    def test_a_slug_in_an_f_string_is_caught(self):
        src = 'Request(f"https://x/championship/{slug}-goals")\n'
        self.assertEqual([(1, ['slug'])], unquoted_text_urls(src, ast.parse(src)))

    def test_a_name_in_percent_formatting_is_caught(self):
        src = 'urlopen("https://x/team/%s" % team_name)\n'
        self.assertEqual([(1, ['team_name'])], unquoted_text_urls(src, ast.parse(src)))

    def test_quote_url_clears_it(self):
        src = 'Request("https://x/championship/%s" % quote_url(slug))\n'
        self.assertEqual([], unquoted_text_urls(src, ast.parse(src)))

    def test_a_helper_that_quotes_its_own_url_clears_the_call_site(self):
        src = ('def get(url, token):\n'
               '    return Request(quote_url(url))\n'
               'get("https://x/workflows/%s" % filename, token)\n')
        self.assertEqual([], unquoted_text_urls(src, ast.parse(src)))

    def test_a_helper_that_does_not_quote_is_still_flagged(self):
        src = ('def get(url, token):\n'
               '    return Request(url)\n'
               'get("https://x/workflows/%s" % filename, token)\n')
        self.assertEqual([(3, ['filename'])], unquoted_text_urls(src, ast.parse(src)))

    def test_a_number_in_the_url_is_not_flagged(self):
        src = 'Request(f"https://x/game/?gameId={page_id}")\n'
        self.assertEqual([], unquoted_text_urls(src, ast.parse(src)))


class TheTreeIsCleanToday(unittest.TestCase):
    def test_no_fetch_interpolates_text_without_quote_url(self):
        bad = []
        for top in SEARCH_DIRS:
            base = os.path.join(ROOT, top)
            for dirpath, _dirs, files in os.walk(base):
                for name in files:
                    if not name.endswith('.py'):
                        continue
                    path = os.path.join(dirpath, name)
                    try:
                        source = open(path, encoding='utf-8').read()
                        tree = ast.parse(source)
                    except (OSError, SyntaxError):
                        continue
                    for line, names in unquoted_text_urls(source, tree):
                        bad.append('%s:%d %s' % (os.path.relpath(path, ROOT), line, ','.join(names)))
        self.assertEqual([], bad,
                         'a fetch builds its URL from text without quote_url, so a name with a space or an '
                         'accent turns into a 400 that reads like the source having nothing:\n' + '\n'.join(bad))


if __name__ == '__main__':
    unittest.main()
