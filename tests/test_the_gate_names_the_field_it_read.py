"""The gate prints the field the number came from, beside the number.

Owner 2026-12-18 (parent 11:37 Cairo): «الحارس يقرا نفس الحقل اللي بيسمّيه في الرسالة، ويطبع الختم والعمر من نفس
المصدر. ولو الحقل مش موجود، يقول «مش موجود»». Measured before this: it refused match_details/index.json with
«its source was last read 2026-12-10T06:00:00Z, 6.0 hours ago» while the file carried
source_read_at 2026-12-17T08:04:02Z - a date and an age that cannot both be true, from two different fields.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_layer_freshness as F  # noqa: E402

NOW = dt.datetime(2026, 12, 18, 12, 0, 0, tzinfo=dt.timezone.utc)


class TheGateNamesItsField(unittest.TestCase):
    def judge(self, body):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, 'match_details'))
        layer = os.path.join(d, 'match_details', 'index.json')
        json.dump(body, open(layer, 'w', encoding='utf-8'))
        limits = os.path.join(d, 'limits.json')
        json.dump({'source_read_stale_after_hours': {'match_details/index.json': 3}}, open(limits, 'w'))
        # the key is the layer's path relative to the repo root, so the root is the temp tree here
        was, F.ROOT = F.ROOT, d
        try:
            return F.check(layer, limits, now=NOW)
        finally:
            F.ROOT = was

    def test_a_source_read_stamp_is_named_source_read_at(self):
        ok, msg = self.judge({'source_read_at': '2026-12-18T11:00:00Z'})
        self.assertTrue(ok, msg)
        self.assertIn('source_read_at is 2026-12-18T11:00:00Z', msg)

    def test_a_generated_at_stamp_is_not_called_a_source_read(self):
        ok, msg = self.judge({'generated_at': '2026-12-18T11:00:00Z'})
        self.assertTrue(ok, msg)
        self.assertIn('generated_at is 2026-12-18T11:00:00Z', msg)
        self.assertNotIn('source_read_at is', msg)

    def test_the_age_matches_the_stamp_it_prints(self):
        ok, msg = self.judge({'generated_at': '2026-12-10T06:00:00Z'})
        self.assertFalse(ok)
        self.assertIn('generated_at is 2026-12-10T06:00:00Z', msg)
        self.assertIn('198.0 hours ago', msg)

    def test_a_file_with_no_stamp_says_absent(self):
        ok, msg = self.judge({'rows': []})
        self.assertFalse(ok)
        self.assertIn('absent', msg)


if __name__ == '__main__':
    unittest.main()
