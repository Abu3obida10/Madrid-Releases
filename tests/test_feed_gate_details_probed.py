"""2026-12-08 (parent): `probed` now means "read in this cycle", so the details gate must not read a carried row
as a row no page was ever read for. The question the metric asks is answered by `probed_ever`."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


class CarriedIsNotNeverRead(unittest.TestCase):
    def metric(self, rows):
        res = {'metrics': {}, 'sets': {}, 'warnings': [], 'errors': []}
        V.check_match_details(res, rows, {})
        return {k: v['count'] for k, v in res['metrics'].items()}

    def row(self, **kw):
        base = {'has': {'venue': True}, 'absent': {}, 'status': 'finished'}
        base.update(kw)
        return base

    def test_a_carried_row_is_not_counted_as_never_read(self):
        rows = [('k1', self.row(probed=False, probed_ever=True))]
        self.assertEqual(0, self.metric(rows)['not_probed'])

    def test_a_row_no_page_was_ever_read_for_is_still_counted(self):
        rows = [('k1', self.row(probed=False, probed_ever=False))]
        self.assertEqual(1, self.metric(rows)['not_probed'])

    def test_a_file_without_probed_ever_reads_the_old_field(self):
        rows = [('k1', self.row(probed=True))]
        self.assertEqual(0, self.metric(rows)['not_probed'])
