"""match_scorers.json publishes when its lane last looked, not a stamp from three days ago.

2026-12-15 (parent 18:51 Cairo). The served match_scorers.json carried:

    last_read_at  2026-12-12T15:45:37Z     <- three days old
    updated       2026-12-15T00:05:07Z     <- its last successful run

`feed_stamp.save_feed` writes `last_read_at` only when the caller passes `read_at`, and `write_feed` in
build_match_scorers.py did not pass one. So the field never moved: it is not evidence that the lane stopped reading,
it is a marker the lane stopped writing. That distinction matters - one is a stalled lane, the other is a file that
cannot say whether its lane is alive.

What this holds: the write carries a read clock, it is the run's start rather than the write instant (a run can spend
42 minutes reaching its rows, and the write instant would claim the newest read happened at the end), and the file
still moves its content marker only when the content changed.
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TheScorersLanePublishesWhenItLastLooked(unittest.TestCase):
    def setUp(self):
        self.bms = load('build_match_scorers_under_test', 'scripts/build_match_scorers.py')
        # write_feed does `import feed_stamp` itself, so the patch has to land on the module the import returns
        import feed_stamp
        self.feed_stamp = feed_stamp

    def test_the_run_start_is_defined_once_at_import(self):
        self.assertTrue(hasattr(self.bms, 'RUN_STARTED_UTC'),
                        'the lane carries the instant its run began reading')
        self.assertRegex(self.bms.RUN_STARTED_UTC, r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

    def test_write_feed_passes_the_read_clock(self):
        seen = {}
        real = self.feed_stamp.save_feed

        def capture(path, doc, **kw):
            seen.update(kw)
            seen['path'] = path
            return False, None

        self.feed_stamp.save_feed = capture
        try:
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, 'match_scorers.json')
                with io.open(path, 'w', encoding='utf-8') as fh:
                    json.dump({'rows': []}, fh)
                self.bms.write_feed({'schema': 3, 'rows': []}, path=path)
        finally:
            self.feed_stamp.save_feed = real
        self.assertIn('read_at', seen, 'the write carries a read clock')
        self.assertEqual(seen['read_at'], self.bms.RUN_STARTED_UTC,
                         'and it is the instant the run began reading, not the instant of the write')
        self.assertIn('scope', seen, 'the scope record is still passed, so the file still moves with its record')

    def test_the_content_marker_is_still_the_only_thing_that_moves_on_a_change(self):
        # the read clock must not be able to make a quiet run look like a content change
        doc = {'schema': 3, 'rows': []}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'match_scorers.json')
            with io.open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh)
            changed, _was, marker = self.bms.write_feed(dict(doc), path=path)
        self.assertFalse(changed, 'a write with the same body is not a content change')
        self.assertTrue(marker, 'and the file still carries a marker')


if __name__ == '__main__':
    unittest.main()
