"""A page that named a commentator has its name written.

Pipeline parent 2026-12-11: `2026-12-11|19:30|ys:9790|ys:10189` had its page read, the page named نور الدين آيت علي,
and the row published no commentator - the read was recorded and the name stayed in the store. A name with a page, a
time and a source behind it is a read, not an invention, so the row takes the name and the witness together. A name
with no witness is still refused.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cm = _load('cm_named_page', 'channel_merge.py')

class TheNameThePagePrinted(unittest.TestCase):
    def test_a_read_name_is_written_with_its_witness(self):
        rows = [{'match_key': 'k'}]
        box = {'k': {'state': 'named', 'commentator_ar': 'نور الدين آيت علي',
                     'read_at_utc': '2026-12-11T04:57:33Z'}}
        took = cm.write_commentator_from_the_page(rows, box)
        self.assertEqual(rows[0]['commentator_ar'], 'نور الدين آيت علي')
        self.assertIn('2026-12-11T04:57:33Z', rows[0]['commentator_ar_source'])
        self.assertEqual(rows[0]['commentator_read_at_utc'], '2026-12-11T04:57:33Z')
        self.assertEqual(len(took), 1)
        # and the state follows the name it now carries, not a guess
        cm.write_commentator_state(rows, {}, box)
        self.assertEqual(rows[0]['commentator_state'], 'announced')

    def test_a_row_that_already_carries_a_name_is_left_alone(self):
        rows = [{'match_key': 'k', 'commentator_ar': 'محمد بركات', 'commentator_ar_source': 'ysscores'}]
        box = {'k': {'state': 'named', 'commentator_ar': 'نور الدين آيت علي', 'read_at_utc': '2026-12-11T04:57:33Z'}}
        self.assertEqual(cm.write_commentator_from_the_page(rows, box), [])
        self.assertEqual(rows[0]['commentator_ar'], 'محمد بركات')

    def test_a_box_that_named_nobody_writes_no_name(self):
        rows = [{'match_key': 'k'}]
        self.assertEqual(cm.write_commentator_from_the_page(
            rows, {'k': {'state': 'not_announced_yet', 'commentator_ar': None,
                         'read_at_utc': '2026-12-11T04:57:33Z'}}), [])
        self.assertNotIn('commentator_ar', rows[0])


