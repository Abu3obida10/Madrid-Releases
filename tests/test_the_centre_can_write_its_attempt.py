"""Two things this builder needs to be able to do before any of its numbers mean anything.

It has to be able to write the file at all: it calls write_attempt at the end of main, and at 237c11d33 that name
was not bound in this module, so every rebuild died on a NameError after doing all its work. And a repair that names
a page has to say which zone the page printed the time in, or the row is asked that question by the clock-zone check
and cannot answer.

A static check on the binding is deliberate: the defect was a call site with no import, and running the whole
builder inside a test would write into the repo to prove something a parse can prove.
"""
import ast
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
BUILDER = os.path.join(REPO, 'scripts', 'build_match_center.py')
REPAIRS = os.path.join(REPO, 'data', 'kickoff_record_repairs.json')


def module_source():
    with open(BUILDER, encoding='utf-8') as f:
        return f.read()


class TheCentreCanWriteItsAttempt(unittest.TestCase):

    def test_every_name_main_calls_is_bound_or_imported(self):
        tree = ast.parse(module_source())
        imported = set()
        assigned = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for a in node.names:
                    imported.add(a.asname or a.name)
            elif isinstance(node, (ast.Import,)):
                for a in node.names:
                    imported.add((a.asname or a.name).split('.')[0])
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                assigned.add(node.name)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                assigned.add(node.id)
        called = {n.func.id for n in ast.walk(tree)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        missing = sorted(c for c in called if c == 'write_attempt' and c not in imported and c not in assigned)
        self.assertEqual(missing, [], 'main calls %s and this module never binds it' % missing)

    def test_a_repair_that_names_a_page_says_its_zone(self):
        with open(REPAIRS, encoding='utf-8') as f:
            repairs = json.load(f)['repairs']
        self.assertTrue(repairs)
        for e in repairs:
            self.assertTrue(e.get('source_display_zone'), '%s names a page and no zone' % e['match_key'])
            self.assertTrue(e.get('raw_clock'), '%s has no clock as the page printed it' % e['match_key'])

    def test_the_zone_reaches_the_row(self):
        sys.path.insert(0, os.path.join(REPO, 'scripts'))
        import build_match_center as B
        rows = [{'match_key': 'x|y', 'kickoff_utc': '2026-12-13T20:00:00Z', 'kickoff_sources': None}]
        counts = B.apply_kickoff_record_repairs(rows, {'x|y': {
            'kind': 'own_read', 'url': 'https://example.invalid/p', 'read_at_utc': '2026-12-10T00:00:00Z',
            'value_utc': '2026-12-13T20:00:00Z', 'source_display_zone': 'UTC', 'raw_clock': '20:00'}})
        self.assertEqual(counts['applied'], 1)
        src = rows[0]['kickoff_sources'][0]
        self.assertEqual(src['source_display_zone'], 'UTC')
        self.assertEqual(src['raw_clock'], '20:00')


if __name__ == '__main__':
    unittest.main()
