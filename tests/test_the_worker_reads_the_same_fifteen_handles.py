"""The worker reads the same fifteen X profiles the build knows about, from one list.

The worker cannot import the build's `X_HANDLES`, so it carries a copy in `X_WIRE_HANDLES`. A copy that drifts is a
wire that asks fourteen accounts while the strip counts fifteen, and nothing in either file would say so: the build
would name a handle the wire never asked, that row would fall back to x.com, and the build runner would answer 403
for it on every build while the counter said the family was read.

So both lists are read from the two files - the build's from the source, the worker's from the payload with every
pending patch applied - and compared as sets. This is the only thing keeping a copy honest.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_news_ticker as B  # noqa: E402

from tests import pending_worker  # noqa: E402


def worker_handles():
    src = pending_worker.source()
    m = re.search(r'const X_WIRE_HANDLES = \[(.*?)\];', src, re.S)
    if not m:
        raise AssertionError('X_WIRE_HANDLES is not in the worker payload with its pending patches applied')
    return re.findall(r"'([^']+)'", m.group(1))


class TheWorkerReadsTheSameFifteenHandles(unittest.TestCase):

    def test_the_two_lists_are_the_same_handles(self):
        self.assertEqual(sorted(worker_handles()), sorted(B.X_HANDLES))

    def test_the_worker_list_is_not_empty(self):
        # a regex that matched nothing would make the comparison above pass for the wrong reason
        self.assertEqual(len(worker_handles()), 15)

    def test_the_worker_asks_for_the_same_thing_the_parser_reads(self):
        # the round counts `created_at_ms`, which is the marker parse_x_profile splits on: the worker's "carried a
        # post" and the build's "read a post" have to be the same test or one of them reports a read the other
        # cannot make
        src = pending_worker.source()
        self.assertIn('created_at_ms', src)
        self.assertIn('created_at_ms', open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), 'scripts', 'build_news_ticker.py'), encoding='utf-8').read())


if __name__ == '__main__':
    unittest.main()
