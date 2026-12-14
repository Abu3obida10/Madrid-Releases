"""A count that nothing stops on is a guard that is off, and the guard that says so must see both shapes.

Three cases, and they are the whole contract: a count that is read passes, a count nobody reads fails, and a
registry with nothing in it fails - because a guard with no entries passes everything and looks green doing it.
"""
import os
import shutil
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import check_count_is_read as G  # noqa: E402


def write(directory, name, body):
    with open(os.path.join(directory, name), 'w', encoding='utf-8') as f:
        f.write(textwrap.dedent(body))


class ACountIsRead(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def guard(self):
        return G.main(['--directory', self.dir])

    def test_a_count_a_caller_stops_on_passes(self):
        write(self.dir, 'counter.py', '''
            def check(rows):
                return len(rows)
        ''')
        write(self.dir, 'caller.py', '''
            import counter


            def main():
                bad = counter.check([])
                if bad:
                    return 1
                return 0
        ''')
        self.assertEqual(self.guard(), 0)

    def test_a_count_nobody_reads_fails(self):
        write(self.dir, 'counter.py', '''
            def check(rows):
                return len(rows)
        ''')
        write(self.dir, 'caller.py', '''
            import counter


            def main():
                summary = {}
                summary['bad'] = counter.check([])
                print(summary)
                return 0
        ''')
        self.assertEqual(self.guard(), 1)

    def test_a_registry_with_nothing_in_it_fails(self):
        write(self.dir, 'counter.py', '''
            def check(rows):
                return len(rows)
        ''')
        write(self.dir, 'caller.py', '''
            import counter


            def main():
                bad = counter.check([])
                if bad:
                    return 1
                return 0
        ''')
        saved = G.REGISTRY
        G.REGISTRY = []
        try:
            # an empty registry cannot vouch for a count, so the count reads as unrecorded
            self.assertEqual(self.guard(), 1)
        finally:
            G.REGISTRY = saved


if __name__ == '__main__':
    unittest.main()
