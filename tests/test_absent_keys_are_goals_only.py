#!/usr/bin/env python3
"""`absent` on a centre row belongs to the goals block, and to nothing else.

A row says why it has no goal list by naming the field it is missing. The reader in the app maps those keys back to
"this side has no goals yet", so a key that means something else - a referee that was not read, a round with no page,
a stadium name that was not published - is read as a missing goal list and the screen draws a short list instead of
the field it could not find. Three of those landed in one night (round, referee, stadium) and every one of them
passed the suite, because nothing said which keys this dict may hold.

The state of every other field has its own key on the row: `referee_ar_absent`, `round_ar_absent`,
`stadium_ar_absent`, `name_ar_absent`. This test holds the line: a write to `absent` under any other name fails here,
with the file, the line and the key, before it can reach a row.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

GOALS_KEYS = {
    'goals',
    'goals.home',
    'goals.away',
    'goals_incomplete',
    'goals_incomplete.home',
    'goals_incomplete.away',
}

# The centre row only. The details document has its own `absent`, keyed by field name (venue.name_latin and so on),
# and the app never reads that one as a goal list. The centre row is the contract this test holds.
WRITERS = [os.path.join(ROOT, 'scripts', 'build_match_center.py')]

SET_ABSENT = re.compile(r"_set_absent\(\s*[A-Za-z_][A-Za-z0-9_]*\s*,\s*(.+?)\s*,")
DIRECT = re.compile(r"\babsent\[(.+?)\]\s*=")


def _literal(expr):
    """The key an expression writes, when it is a literal, or a literal prefix followed by a side."""
    expr = expr.strip()
    m = re.match(r"^['\"]([^'\"]*)['\"]$", expr)
    if m:
        return m.group(1)
    m = re.match(r"^['\"]([^'\"]*)['\"]\s*\+", expr)
    if m:
        return m.group(1) + '*'
    return None


def keys_written(path):
    with open(path, encoding='utf-8') as fh:
        source = fh.read()
    found = []
    for pattern in (SET_ABSENT, DIRECT):
        for m in pattern.finditer(source):
            key = _literal(m.group(1))
            if key is not None:
                found.append((key, source[:m.start()].count('\n') + 1))
    return found


def allowed(key):
    if key.endswith('*'):
        return any(k.startswith(key[:-1]) and k in GOALS_KEYS for k in GOALS_KEYS)
    return key in GOALS_KEYS


class AbsentKeysAreGoalsOnly(unittest.TestCase):
    def test_every_write_to_absent_names_a_goals_key(self):
        bad = []
        for path in WRITERS:
            for key, line in keys_written(path):
                if not allowed(key):
                    bad.append('%s:%d absent[%s]' % (os.path.basename(path), line, key))
        self.assertEqual(bad, [],
                         'these writes put a non-goals key under `absent`, and the app reads every key there as a '
                         'missing goal list: %s' % '; '.join(bad))

    def test_the_three_keys_that_escaped_stay_out(self):
        for path in WRITERS:
            with open(path, encoding='utf-8') as fh:
                source = fh.read()
            for key in ('referee', 'round', 'stadium'):
                self.assertNotIn("absent['%s']" % key, source,
                                 '%s still writes absent[%s]' % (os.path.basename(path), key))
                self.assertNotIn('absent["%s"]' % key, source,
                                 '%s still writes absent[%s]' % (os.path.basename(path), key))

    def test_the_scan_sees_the_writes_that_exist(self):
        # a scan that finds nothing proves nothing: the goals writer is there, and it is the shape this test reads
        keys = [k for path in WRITERS for k, _line in keys_written(path)]
        self.assertIn('goals', keys)
        self.assertGreaterEqual(len(keys), 5)


if __name__ == '__main__':
    unittest.main()
