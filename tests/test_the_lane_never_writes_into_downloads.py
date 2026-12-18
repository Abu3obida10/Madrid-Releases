#!/usr/bin/env python3
"""The channels lane's own files live in the tree, never in /downloads.

Measured 2026-12-18 on refresh-channels-30 run 50348249830, step "The frequency feed the layer reads":
PermissionError [Errno 13] on /downloads at build_upcoming.py:890, and the handler that records the absence raised
NameError because sys was never imported, so the log lost the reason the run failed.
"""

import unittest
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'build_upcoming.py')


class TheLaneNeverWritesIntoDownloads(unittest.TestCase):
    def test_it(self):
        text = open(SRC, encoding='utf-8').read()
        tree = ast.parse(text)
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    imports.add((a.asname or a.name).split('.')[0])
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    imports.add(a.asname or a.name)
        self.assertIn('sys', imports, 'the module prints to sys.stderr but never imports sys')
        for lineno, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if s.startswith('#') or s.startswith('"') or s.startswith("'"):
                continue
            self.assertFalse(s.startswith('pf=') and '/downloads' in s,
                             'the counters path is hardcoded under /downloads at line %d' % lineno)
