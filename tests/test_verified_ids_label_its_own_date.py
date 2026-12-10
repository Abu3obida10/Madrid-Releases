"""A verified id's label prints the date that id was checked, not the day the file was written.

2026-12-10: `build_competition_tables.py` printed one date for every entry in
data/competition_ids_verified.json - 2026-12-07, the date the file was first written. Fifteen of the entries record
their own date and all fifteen differ from it (nine 2026-12-08, six 2026-12-10); the other nineteen record none. So
the label was wrong for every entry that was checked after the file was created, and a reader had no way to tell
which date was a check and which was an inheritance.

The label now prints the date the entry carries, and names the file as its source when that is the only date there
is. These tests hold that: an entry's own date has to appear, and a borrowed date has to say it is borrowed.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as B  # noqa: E402

VERIFIED = os.path.join(ROOT, 'data', 'competition_ids_verified.json')


def doc():
    with open(VERIFIED, encoding='utf-8') as fh:
        return json.load(fh)


def labels():
    return {row[0]: row[3] for row in B.LINK}


class TheLabelCarriesItsOwnDate(unittest.TestCase):
    def setUp(self):
        self.doc = doc()
        self.file_date = str(self.doc.get('verified_at') or '')[:10]
        self.labels = labels()

    def test_an_entry_with_its_own_date_prints_that_date(self):
        with_own = [e for e in self.doc['entries'] if e.get('verified_at')]
        self.assertGreater(len(with_own), 0)
        for entry in with_own:
            own = str(entry['verified_at'])[:10]
            self.assertTrue(self.labels[entry['feed_name']].startswith('verified %s:' % own),
                            (entry['feed_name'], self.labels[entry['feed_name']][:60]))

    def test_an_entry_with_no_date_says_the_date_is_the_files(self):
        without = [e for e in self.doc['entries'] if not e.get('verified_at')]
        for entry in without:
            self.assertIn('(file date)', self.labels[entry['feed_name']], entry['feed_name'])

    def test_no_entry_checked_after_the_file_was_written_prints_the_file_date_as_its_own(self):
        later = [e for e in self.doc['entries']
                 if e.get('verified_at') and str(e['verified_at'])[:10] != self.file_date]
        self.assertGreater(len(later), 0)
        for entry in later:
            self.assertFalse(self.labels[entry['feed_name']].startswith('verified %s: ' % self.file_date),
                             (entry['feed_name'], self.labels[entry['feed_name']][:60]))


if __name__ == '__main__':
    unittest.main()
