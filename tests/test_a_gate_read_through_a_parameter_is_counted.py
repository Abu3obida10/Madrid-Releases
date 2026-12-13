#!/usr/bin/env python3
"""A gate read through a parameter is still a gate, and a declared flag nothing reads is not one.

2026-12-13 (parent): the counter said `3 (of 3)` and missed field_set_guard.py, whose flag is read as
`compare(..., strict=a.strict)` rather than `if args.strict`. It also had no way to tell a guard that is running
from a leftover flag: check_every_lineup_file_is_indexed.py declares `--enforce` and no longer reads it, and counting
that as a switch that is off is a false alarm about a guard that exits 1 today.

The exit code is the measurement, so these tests read the exit code - never the printed text, and never through a
pipe, which is the mistake that produced the false alarm in the first place.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import guards_gated_behind_a_flag as G  # noqa: E402

PARAM_READ = ('import argparse\n'
              'def compare(strict=False):\n'
              '    return 1 if strict else 0\n'
              'p=argparse.ArgumentParser()\n'
              'p.add_argument("--strict", action="store_true")\n'
              'a=p.parse_args()\n'
              'raise SystemExit(compare(strict=a.strict))\n')

DEAD_FLAG = ('import argparse\n'
             'p=argparse.ArgumentParser()\n'
             'p.add_argument("--enforce", action="store_true")\n'
             'a=p.parse_args()\n'
             'raise SystemExit(1)\n')


def _guard(tmp, name, body):
    sd = os.path.join(tmp, 'scripts')
    os.makedirs(sd, exist_ok=True)
    with open(os.path.join(sd, name), 'w') as fh:
        fh.write(body)
    return sd


class TheReadShape(unittest.TestCase):
    def test_a_gate_read_through_a_parameter_is_a_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            sd = _guard(tmp, 'field_like.py', PARAM_READ)
            rows = G.gated(sd, {'.github/workflows/g.yml': '        scripts/field_like.py --current x\n'})
            self.assertEqual([r['kind'] for r in rows], ['gate'])
            self.assertEqual(rows[0]['invoked_with_flag'], 0)

    def test_a_declared_flag_nothing_reads_is_dead_not_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            sd = _guard(tmp, 'leftover.py', DEAD_FLAG)
            rows = G.gated(sd, {'.github/workflows/g.yml': '        scripts/leftover.py\n'})
            self.assertEqual([r['kind'] for r in rows], ['dead'])


class TheExitCode(unittest.TestCase):
    def test_the_exit_code_matches_the_rows(self):
        """A counter that prints a number and returns 0 is a report, not a guard."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = G.main([])
        off = [r for r in G.gated() if r['kind'] == 'gate' and not r['invoked_with_flag']]
        self.assertEqual(code, 1 if off else 0, 'the exit code disagrees with the rows it printed')


if __name__ == '__main__':
    unittest.main()
