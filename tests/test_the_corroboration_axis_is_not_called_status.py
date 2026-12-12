"""§4.1b: the axis that says how well a kickoff time is corroborated is not called `status`.

Owner decision 2026-12-11: `match_channels.matches[].status` becomes `kickoff_time_sources`, with its values from the
§4 dictionary. `status` is the lifecycle's name in the dictionary, so a guard applying the dictionary to that field
refused 779 correct rows - the field name was the defect, not the data.
"""
import glob
import os
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
WRITERS = ('fill_channels_from_centre.py', 'fixture_layer_merge.py', 'ys_channel_layer.py')


class TheAxis(unittest.TestCase):
    def test_the_writers_emit_the_new_field_name(self):
        for name in WRITERS:
            with open(os.path.join(ROOT, 'scripts', name), encoding='utf-8') as fh:
                text = fh.read()
            self.assertIn('kickoff_time_sources', text, '%s does not write kickoff_time_sources' % name)
            for pattern in ("'status':", "row['status'] ="):
                self.assertNotIn(pattern, text, '%s still writes %r' % (name, pattern))

    def test_the_centre_reads_the_new_name_and_still_reads_the_old_one(self):
        # one cycle of compatibility: a row served from a file built before the rename carries the label under
        # `status`, and a reader that only knows the new name would stop translating those rows without a word.
        with open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn("rec.get('kickoff_time_sources') or rec.get('status')", text)


if __name__ == '__main__':
    unittest.main()
