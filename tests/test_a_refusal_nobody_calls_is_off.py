"""A refusal that nothing calls is a refusal that is off, and the guard that says so must see both shapes.

Three cases, and they are the whole contract: a refusal with a call site passes, a refusal nobody calls fails, and
a registry entry naming a function that is not in the code fails - a stale registry is a guard judging a name that
stopped existing.
"""
import os
import shutil
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import check_a_refusal_is_called as G  # noqa: E402


def write(directory, name, body):
    with open(os.path.join(directory, name), 'w', encoding='utf-8') as f:
        f.write(textwrap.dedent(body))


class ARefusalIsCalled(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.saved = G.REGISTRY

    def tearDown(self):
        G.REGISTRY = self.saved

    def guard(self):
        return G.main(['--directory', self.dir])

    def test_a_refusal_a_caller_reaches_passes(self):
        write(self.dir, 'gate.py', '''
            def refuse_a_bad_row(row):
                raise SystemExit('no')
        ''')
        write(self.dir, 'builder.py', '''
            import gate


            def build(rows):
                for r in rows:
                    gate.refuse_a_bad_row(r)
        ''')
        G.REGISTRY = [('gate', 'refuse_a_bad_row', 'builder.build', 'the write')]
        self.assertEqual(self.guard(), 0)

    def test_a_refusal_nobody_calls_fails(self):
        write(self.dir, 'gate.py', '''
            def refuse_a_bad_row(row):
                raise SystemExit('no')
        ''')
        write(self.dir, 'builder.py', '''
            import gate


            def build(rows):
                return len(rows)
        ''')
        G.REGISTRY = [('gate', 'refuse_a_bad_row', 'builder.build', 'the write')]
        self.assertEqual(self.guard(), 1)

    def test_a_registry_naming_a_missing_function_fails(self):
        write(self.dir, 'gate.py', '''
            def refuse_a_bad_row(row):
                raise SystemExit('no')
        ''')
        write(self.dir, 'builder.py', '''
            import gate


            def build(rows):
                gate.refuse_a_bad_row(rows)
        ''')
        G.REGISTRY = [('gate', 'refuse_a_refusal_that_was_renamed', 'builder.build', 'the write')]
        self.assertEqual(self.guard(), 1)


if __name__ == '__main__':
    unittest.main()
