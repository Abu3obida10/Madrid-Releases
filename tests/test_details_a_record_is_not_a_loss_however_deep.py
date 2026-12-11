"""A path inside a build record is not a lost value, at any depth.

`NESTED_META` names `inherited_from` as a record about a carried block, not content. The stop comparison measures the
whole path the document carries, `referee.inherited_from.file`, and the rule matched only the segment it named - so
three rows stopped for a field that was never content: 2026-12-03|15:00|ys:139526|ys:101757,
2026-12-03|18:00|ys:101747|ys:101766 and 2026-12-20|16:00|ys:101745|ys:102049.

Same defect class as a rule written for one shape and measured on another. The rule now follows the record wherever the
record writes: anything under a metadata name is metadata.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as b  # noqa: E402


class ARecordIsNotALossHoweverDeep(unittest.TestCase):
    def test_the_record_itself_is_not_a_loss(self):
        self.assertFalse(b.is_loss('referee.inherited_from'))

    def test_a_path_under_the_record_is_not_a_loss(self):
        self.assertFalse(b.is_loss('referee.inherited_from.file'))
        self.assertFalse(b.is_loss('referee.inherited_from.published_at'))

    def test_the_value_beside_the_record_is_still_a_loss(self):
        self.assertTrue(b.is_loss('referee.name'))
        self.assertTrue(b.is_loss('referee.name_ar'))

    def test_a_declared_not_a_loss_path_covers_what_sits_under_it(self):
        self.assertFalse(b.is_loss('venue.name_latin.source'))


if __name__ == '__main__':
    unittest.main()
