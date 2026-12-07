#!/usr/bin/env python3
"""A patched published file must not keep the last full build's stamp.

2026-12-07: five files carried a frozen updated_at after being patched, and twice that cost a wrong conclusion about
whether what was being read was current. These tests pin the behaviour: the applier stamps the write, the helper
never invents the field on a document that does not carry it, and the value is an ISO Z instant.
"""
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import publish_stamp
from scripts import apply_team_id_correction

ISO_Z = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')


class PublishStampTest(unittest.TestCase):
    def test_touch_moves_the_stamp_to_an_iso_z_instant(self):
        doc = {'updated_at': '2026-12-07T05:34:37Z', 'matches': []}
        got = publish_stamp.touch(doc)
        self.assertTrue(ISO_Z.match(doc['updated_at']), doc['updated_at'])
        self.assertNotEqual(doc['updated_at'], '2026-12-07T05:34:37Z')
        self.assertEqual(got, doc['updated_at'])

    def test_touch_does_not_invent_the_field(self):
        doc = {'rows': []}
        self.assertIsNone(publish_stamp.touch(doc))
        self.assertNotIn('updated_at', doc)

    def test_the_applier_writes_a_fresh_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_channels.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump({'updated_at': '2026-12-07T05:34:37Z', 'matches': [{'a': 1}]}, fh)
            doc = json.load(open(path, encoding='utf-8'))
            doc['matches'].append({'a': 2})
            apply_team_id_correction.dump(path, doc)
            written = json.load(open(path, encoding='utf-8'))
            self.assertNotEqual(written['updated_at'], '2026-12-07T05:34:37Z')
            self.assertTrue(ISO_Z.match(written['updated_at']), written['updated_at'])
            self.assertEqual(len(written['matches']), 2)


if __name__ == '__main__':
    unittest.main()
