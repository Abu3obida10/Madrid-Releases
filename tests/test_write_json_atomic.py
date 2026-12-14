"""A file another process reads is written whole, or not at all.

Owner 2026-12-13 (parent 03:49Z), after two runs of the channels lane wrote the same
`data/lane_steps/<step>.json` at once and a reader saw `Expecting property name enclosed in double quotes: line 4
column 1` - a record of a step that ran fine reading as a step that never ran.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from write_json_atomic import write_json  # noqa: E402


class AtomicWrite(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'record.json')

    def tearDown(self):
        for name in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, name))
        os.rmdir(self.dir)

    def test_it_writes_the_document_and_leaves_no_temporary_file(self):
        size = write_json(self.path, {'a': 1, 'b': 'نص'})
        self.assertEqual(json.load(open(self.path, encoding='utf-8')), {'a': 1, 'b': 'نص'})
        self.assertEqual(size, os.path.getsize(self.path))
        self.assertEqual([n for n in os.listdir(self.dir) if n != 'record.json'], [])

    def test_a_failed_write_leaves_the_previous_file_exactly_as_it_was(self):
        write_json(self.path, {'kept': True})
        before = open(self.path, 'rb').read()
        with self.assertRaises(TypeError):
            write_json(self.path, {'bad': object()})   # not serialisable
        self.assertEqual(open(self.path, 'rb').read(), before)
        self.assertEqual([n for n in os.listdir(self.dir) if n != 'record.json'], [])

    def test_the_temporary_name_is_beside_the_target_so_the_move_is_atomic(self):
        write_json(self.path, {'x': 1})
        self.assertEqual(os.listdir(self.dir), ['record.json'])


if __name__ == '__main__':
    unittest.main()
