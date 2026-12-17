"""match_h2h.json carries generated_utc, the field the app measures its age by.

Owner 2026-12-17 (parent 10:45 Cairo): the guards lane ran on main for the first time and said it plainly -
`match_h2h.json is read by the app and carries no generated_utc, so the screen cannot measure its age`. 446 fixtures
were on the screen with an age nothing could measure.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))


class TheH2HFileCarriesItsBuildStamp(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HERE, 'scripts', 'build_match_h2h.py'), encoding='utf-8') as f:
            self.src = f.read()

    def test_the_write_stamps_generated_utc(self):
        i = self.src.index("if write:")
        self.assertIn('feed_stamp.stamp_generated(doc)', self.src[i:i + 800],
                      'the h2h write path stamps generated_utc')

    def test_the_stamp_is_derived_not_typed(self):
        self.assertNotIn("doc['generated_utc'] =", self.src, 'never typed by hand')


if __name__ == '__main__':
    unittest.main()
