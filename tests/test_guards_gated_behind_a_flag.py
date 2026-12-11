#!/usr/bin/env python3
"""A guard whose failure depends on a flag nothing passes is a guard that is off.

2026-12-11 (parent): check_every_lineup_file_is_indexed.py ended `if args.enforce and <problem>: return 1` and nothing
passes --enforce to it, so it printed its own failure and returned success for its whole life.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import guards_gated_behind_a_flag as G  # noqa: E402


class TheNumber(unittest.TestCase):
    def test_a_gate_never_switched_on_is_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            sd = os.path.join(tmp, 'scripts')
            os.makedirs(sd)
            with open(os.path.join(sd, 'a_guard.py'), 'w') as fh:
                fh.write('import argparse\np=argparse.ArgumentParser()\n'
                         'p.add_argument("--enforce", action="store_true")\n'
                         'args=p.parse_args()\nif args.enforce and 1:\n    raise SystemExit(1)\n')
            rows = G.gated(sd, {'.github/workflows/g.yml': '        scripts/a_guard.py\n'})
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['invoked_with_flag'], 0)

    def test_a_gate_that_is_switched_on_is_not_counted_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            sd = os.path.join(tmp, 'scripts')
            os.makedirs(sd)
            with open(os.path.join(sd, 'b_guard.py'), 'w') as fh:
                fh.write('import argparse\np=argparse.ArgumentParser()\n'
                         'p.add_argument("--strict", action="store_true")\n'
                         'args=p.parse_args()\nif args.strict and 1:\n    raise SystemExit(1)\n')
            rows = G.gated(sd, {'.github/workflows/g.yml': '        scripts/b_guard.py --strict\n'})
            self.assertEqual(rows[0]['invoked_with_flag'], 1)

    def test_a_script_with_no_gate_is_not_a_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            sd = os.path.join(tmp, 'scripts')
            os.makedirs(sd)
            with open(os.path.join(sd, 'plain.py'), 'w') as fh:
                fh.write('print("hi")\n')
            self.assertEqual(G.gated(sd, {}), [])


if __name__ == '__main__':
    unittest.main()
