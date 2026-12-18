"""match_h2h.json carries generated_utc, the field the app measures its age by.

Owner 2026-12-17 (parent 10:45 Cairo): the guards lane ran on main for the first time and said it plainly -
`match_h2h.json is read by the app and carries no generated_utc, so the screen cannot measure its age`. 446 fixtures
were on the screen with an age nothing could measure.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_h2h as h2h  # noqa: E402


class TheH2HFileCarriesItsBuildStamp(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HERE, 'scripts', 'build_match_h2h.py'), encoding='utf-8') as f:
            self.src = f.read()

    def test_the_write_stamps_generated_utc(self):
        # Owner 2026-12-18: this read the source and looked for the call inside the `if write:` block, so a refactor
        # that moved the write into one function failed a test about the file's bytes. It measures the file now: the
        # writer is called, and the document it leaves behind either carries the stamp the app measures or it does not.
        with tempfile.TemporaryDirectory() as tmp:
            old = h2h.ROOT
            h2h.ROOT = tmp
            try:
                h2h.save({'schema': 1, 'counts': {}, 'fixtures': []})
                with open(os.path.join(tmp, h2h.OUT), encoding='utf-8') as f:
                    written = json.load(f)
            finally:
                h2h.ROOT = old
        stamp = written.get('generated_utc')
        self.assertIsInstance(stamp, str)
        self.assertRegex(stamp, r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$',
                         'the h2h write path stamps generated_utc')

    def test_the_stamp_is_derived_not_typed(self):
        self.assertNotIn("doc['generated_utc'] =", self.src, 'never typed by hand')


if __name__ == '__main__':
    unittest.main()
