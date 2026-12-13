"""A pass may not read a field this build computes later, and the build refuses instead of publishing.

Owner 2026-12-13 (parent): twenty fields on the served centre take their value from the previous published document,
and the score marking read `score_source_state` eleven lines above the pass that computes it. Same code, same live
file, two different starting documents: one build hid 55 numbers, the other hid 6.

Two things are asserted here: a read of a field a later pass computes raises, and a read of a field no pass computes
is counted rather than refused (the row base is the previous published row, on purpose).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import pass_order  # noqa: E402


class AReadBeforeTheWrite(unittest.TestCase):
    def setUp(self):
        pass_order.reset()

    def test_a_pass_that_reads_a_field_computed_later_is_refused(self):
        pass_order.ran('mark', reads_computed=('score_source_state',), writes=('score_verified',))
        pass_order.ran('annotate', reads_computed=('score',), writes=('score_source_state',))
        with self.assertRaises(RuntimeError) as ctx:
            pass_order.refuse_a_read_before_the_write()
        self.assertIn('mark', str(ctx.exception))
        self.assertIn('score_source_state', str(ctx.exception))

    def test_the_same_two_passes_in_the_right_order_pass(self):
        pass_order.ran('read_the_score', writes=('score',))
        pass_order.ran('annotate', reads_computed=('score',), writes=('score_source_state',))
        pass_order.ran('mark', reads_computed=('score_source_state',), writes=('score_verified',))
        refused, from_previous = pass_order.refuse_a_read_before_the_write()
        self.assertEqual([], refused)
        self.assertEqual([], from_previous)

    def test_a_field_no_pass_computes_is_counted_as_a_read_from_the_previous_document(self):
        pass_order.ran('per_row_fill', reads_previous=('channel_ar',), writes=('status',))
        refused, from_previous = pass_order.refuse_a_read_before_the_write()
        self.assertEqual([], refused)
        self.assertEqual([('per_row_fill', 'channel_ar')], from_previous)

    def test_a_pass_that_reads_a_field_nobody_declares_a_writer_for_is_refused(self):
        # declared as this build's own input, and this build never computes it: the value came from the document
        pass_order.ran('mark', reads_computed=('score_source_state',))
        with self.assertRaises(RuntimeError):
            pass_order.refuse_a_read_before_the_write()


if __name__ == '__main__':
    unittest.main()
