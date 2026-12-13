"""The last thing either lane does to match_channels.json is the normaliser that keeps one spelling per channel.

Owner 2026-12-13 (parent): the existing test measures the result - a published file with no key carrying two
spellings - and that is the right assertion for the data. It cannot see the order, and the order is what broke:
`channel_display.one_spelling()` was called in the middle of the build, in `build_broadcasts.py`, and every step
after it could put the second spelling back. The published file had 0 such keys and a file rebuilt in the lane had 2
(`stcv`/`STC TV`, `الكأس 3`/`الكاس3`).

The result depends on today's data. The order is a property of the workflow, so this test reads the workflows.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LANES = ('.github/workflows/match-channels-file.yml', '.github/workflows/refresh-channels-30.yml')

# Steps that write match_channels.json. The normaliser has to come after every one of them.
WRITERS = ('channel_merge.py', 'merge_channel_fill.py', 'build_broadcasts.py', 'channels_side_order.py',
           'apply_kickoff_contract.py', 'refresh_channels.py', 'channel_listing_layer.py')


class TheLastWriterIsTheNormaliser(unittest.TestCase):

    def _lines(self, rel):
        with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
            return fh.read().splitlines()

    def test_both_lanes_run_the_normaliser(self):
        for rel in LANES:
            lines = self._lines(rel)
            hits = [i for i, ln in enumerate(lines) if 'one_spelling_last.py' in ln]
            self.assertGreaterEqual(len(hits), 1, '%s: the normaliser never runs' % rel)

    def test_the_normaliser_comes_after_every_writer(self):
        for rel in LANES:
            lines = self._lines(rel)
            # the LAST one: a lane with a second pass over the writers needs the normaliser after that pass too.
            at = [i for i, ln in enumerate(lines) if 'one_spelling_last.py' in ln][-1]
            for i, ln in enumerate(lines):
                if i <= at or ln.lstrip().startswith('#'):
                    continue
                for writer in WRITERS:
                    self.assertNotIn(writer, ln,
                                     '%s line %d runs %s after the normaliser, so it can put a second spelling '
                                     'back on a file this lane is about to commit' % (rel, i + 1, writer))

    def test_the_normaliser_writes_and_refuses_a_file_that_still_has_two(self):
        # The step is only useful if it writes when it rewrites and fails when it cannot finish the job.
        path = os.path.join(ROOT, 'scripts', 'one_spelling_last.py')
        src = open(path, encoding='utf-8').read()
        self.assertIn("if a.write and stats.get('pairs_rewritten')", src)
        self.assertIn('return 1', src)
        for rel in LANES:
            self.assertIn('one_spelling_last.py --write',
                          open(os.path.join(ROOT, rel), encoding='utf-8').read(),
                          '%s runs the normaliser without --write, so it reports and changes nothing' % rel)


if __name__ == '__main__':
    unittest.main()
