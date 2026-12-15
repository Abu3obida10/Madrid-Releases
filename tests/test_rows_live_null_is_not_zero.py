"""2026-12-15 (parent 20:41 Cairo). `rows_live` on match_live.json is read as
`int(doc.get('rows_live') or 0)`, so a null became a zero - and a zero is the quiet-night pass this gate hands out.
A layer that said nothing about its live window read exactly like a layer with no live rows.

Absence is not zero. A null is refused with the fact that it is missing; a value that is not a count is refused
instead of being coerced. A stated 0 still passes, because a quiet night is a real fact and it says so.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

import check_layer_freshness as gate  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 18, 45, tzinfo=dt.timezone.utc)


class RowsLiveIsACountOrItIsNotAQuietNight(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.limits = os.path.join(self.tmp.name, 'limits.json')
        self.layer = os.path.join(self.tmp.name, 'match_live.json')
        key = os.path.relpath(self.layer, gate.ROOT).replace(os.sep, '/')
        with open(self.limits, 'w', encoding='utf-8') as fh:
            json.dump({'source_read_stale_after_hours': {key: 24}}, fh)

    def _write(self, doc):
        with open(self.layer, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)

    def _check(self):
        return gate.check(self.layer, self.limits, now=NOW)

    def test_a_null_rows_live_is_not_a_quiet_night(self):
        self._write({'rows_live': None, 'data_as_of': '2026-12-15T18:40:00', 'matches': []})
        ok, msg = self._check()
        self.assertFalse(ok, 'a null is not a pass: %s' % msg)
        self.assertIn('null', msg)
        self.assertIn('rows_live', msg)

    def test_a_stated_zero_still_passes_and_says_it_is_a_quiet_night(self):
        self._write({'rows_live': 0, 'data_as_of': '2026-12-15T18:40:00', 'matches': []})
        ok, msg = self._check()
        self.assertTrue(ok, msg)
        self.assertIn('no live window', msg)

    def test_a_value_that_is_not_a_count_is_refused_not_coerced(self):
        self._write({'rows_live': 'many', 'data_as_of': '2026-12-15T18:40:00', 'matches': []})
        ok, msg = self._check()
        self.assertFalse(ok, msg)
        self.assertIn('not a count', msg)

    def test_a_boolean_is_not_a_count(self):
        self._write({'rows_live': True, 'data_as_of': '2026-12-15T18:40:00', 'matches': []})
        ok, msg = self._check()
        self.assertFalse(ok, msg)
        self.assertIn('boolean', msg)

    def test_a_missing_key_is_never_read_as_a_quiet_night(self):
        # the layer sits outside the repo root here, so the writer-naming branch (keyed on the exact relpath) does not
        # fire; what must hold either way is that a missing key is not a pass and is not called a quiet night.
        self._write({'data_as_of': '2026-12-15T18:40:00', 'matches': []})
        ok, msg = self._check()
        self.assertFalse(ok, msg)
        self.assertNotIn('no live window', msg)

    def test_a_live_row_with_no_read_clock_still_fails(self):
        self._write({'rows_live': 2, 'matches': []})
        ok, msg = self._check()
        self.assertFalse(ok, msg)
        self.assertIn('no data_as_of', msg)


if __name__ == '__main__':
    unittest.main()
