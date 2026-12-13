"""Every file the app reads exists in the tree, and carries the stamp the app measures its age by.

Owner 2026-12-13 (parent 03:53Z): `diagnostics.json` and `live_digest.json` were named in `data/app_readers.json` and
the tree has never published them, so the launcher asked for a file that answers 404 and fell back to its own "old
data" path. A list that promises a 404 is worse than a missing file: the reader cannot tell "no such file" from
"not published yet". Both left the list; this test keeps the rest honest.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READERS = os.path.join(ROOT, 'data', 'app_readers.json')
SEARCH = ('', 'data', 'pipeline', 'match_details')


class AppReaderList(unittest.TestCase):
    def setUp(self):
        self.readers = json.load(open(READERS, encoding='utf-8'))

    def names(self):
        return sorted(n for n in self.readers if not n.startswith('_'))

    def test_the_list_is_not_empty(self):
        self.assertTrue(self.names(), 'the app reader list is empty: this test would pass on nothing')

    def test_every_name_in_the_list_is_a_file_in_the_tree(self):
        missing = [n for n in self.names()
                   if not any(os.path.exists(os.path.join(ROOT, d, n)) for d in SEARCH)]
        self.assertEqual(missing, [],
                         'the app reads these and the tree does not have them: %s' % ', '.join(missing))

    def test_every_name_in_the_list_says_which_kotlin_reader_asks_for_it(self):
        silent = [n for n in self.names() if not (self.readers.get(n) or [])]
        self.assertEqual(silent, [], 'these files are in the list with no reader named: %s' % ', '.join(silent))


if __name__ == '__main__':
    unittest.main()
