#!/usr/bin/env python3
"""A guard handler around a file read says WARN, and the list of exceptions is a decision, not a hole.

parent instructed, 2026-12-17: a guard that cannot read its input warns and continues. The rule was applied to 63
handlers by hand; this holds it, so the next silent handler fails here instead of in a lane.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_read_failures_say_warn as G  # noqa: E402


class TheRuleHolds(unittest.TestCase):
    def test_no_guard_carries_on_silently(self):
        found = G.survey()
        self.assertEqual([], found, 'handlers that carry on without saying so: %r' % found[:5])

    def test_every_declared_judge_still_exists(self):
        for (name, line) in G.JUDGES:
            path = os.path.join(ROOT, 'scripts', name)
            self.assertTrue(os.path.exists(path), name)
            self.assertIn(line, G.handler_lines(path), '%s:%d is not a handler any more' % (name, line))

    def test_the_scan_sees_handlers_at_all(self):
        self.assertGreaterEqual(len(G.handler_lines(os.path.join(ROOT, 'scripts', 'centre_guard.py'))), 3)


class TheGuardIsMeasuredOnItsOwnDefect(unittest.TestCase):
    def write(self, body):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'a_guard.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(body)
        return path

    def test_a_silent_handler_is_refused(self):
        path = self.write('def main():\n'
                          '    try:\n'
                          '        open("x").read()\n'
                          '    except OSError:\n'
                          '        return []\n')
        self.assertEqual([('main', 4)], G.silent_handlers(path, 'a_guard.py'))

    def test_a_warned_handler_is_not_refused(self):
        path = self.write('def main():\n'
                          '    try:\n'
                          '        open("x").read()\n'
                          '    except OSError:\n'
                          '        print("WARN a_guard: an input could not be read")\n'
                          '        return []\n')
        self.assertEqual([], G.silent_handlers(path, 'a_guard.py'))

    def test_a_re_raising_handler_is_not_refused(self):
        path = self.write('def main():\n'
                          '    try:\n'
                          '        open("x").read()\n'
                          '    except OSError:\n'
                          '        raise\n')
        self.assertEqual([], G.silent_handlers(path, 'a_guard.py'))


if __name__ == '__main__':
    unittest.main()
