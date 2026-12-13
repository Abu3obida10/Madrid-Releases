"""A row that reads `not_permitted_source` must not also say which host it was removed from.

Owner 2026-12-13 (parent): the ban is gone, so `value_source_banned_host` on such a row is a claim
about a rule that no longer exists, and the URL it "removed" was never recorded in the first place.
The placeholder stays - the value is missing - and the host name comes off.
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import strip_banned_residue as residue  # noqa: E402


def _row(**extra):
    row = {'source': 'match_details',
           'source_label': 'match_details/2026_11_29_16_00_ys_101745_ys_101667.json',
           'source_url': residue.NOT_PERMITTED_SOURCE,
           'read_at_utc': '2026-12-08T06:33:01Z'}
    row.update(extra)
    return row


class TheResidueComesOffAPlaceholderRow(unittest.TestCase):
    def test_the_three_fields_come_off_a_row_that_reads_the_placeholder(self):
        doc = {'matches': [{'referee_latin_provenance': _row(
            value_source_banned_was=residue.NOT_PERMITTED_SOURCE,
            value_source_banned_host='www.fotmob.com')}]}
        counts = residue.strip(doc)
        node = doc['matches'][0]['referee_latin_provenance']
        self.assertEqual(2, counts['fields'])
        self.assertEqual(1, counts['rows'])
        self.assertNotIn('value_source_banned_host', node)
        self.assertNotIn('value_source_banned_was', node)

    def test_the_placeholder_stays(self):
        doc = {'rows': [_row(banned_domain='www.fotmob.com')]}
        residue.strip(doc)
        self.assertEqual(residue.NOT_PERMITTED_SOURCE, doc['rows'][0]['source_url'])
        self.assertNotIn('banned_domain', doc['rows'][0])

    def test_a_row_that_names_a_page_is_not_touched(self):
        row = _row(source_url='https://www.fotmob.com/match/6028646',
                   value_source_banned_host='www.fotmob.com')
        doc = {'orphans': [{'row': row}]}
        counts = residue.strip(doc)
        self.assertEqual(1, counts['untouched'])
        self.assertEqual(0, counts['rows'])
        self.assertEqual('https://www.fotmob.com/match/6028646', row['source_url'])
        self.assertEqual('www.fotmob.com', row['value_source_banned_host'])

    def test_stripping_twice_is_the_same_as_stripping_once(self):
        doc = {'rows': [_row(value_source_banned_host='www.fotmob.com')]}
        residue.strip(doc)
        after_once = json.dumps(doc, sort_keys=True)
        self.assertEqual(0, residue.strip(doc)['rows'])
        self.assertEqual(after_once, json.dumps(doc, sort_keys=True))


class TheGuardRefusesTheShape(unittest.TestCase):
    def test_the_guard_refuses_a_document_where_the_placeholder_names_a_host(self):
        doc = {'rows': [_row(value_source_banned_host='www.fotmob.com')]}
        with self.assertRaises(residue.ResidueSurvived) as caught:
            residue.assert_no_placeholder_names_a_host(doc, 'match_center.json')
        self.assertIn('match_center.json', str(caught.exception))
        self.assertIn('www.fotmob.com', str(caught.exception))

    def test_the_guard_passes_a_document_that_only_carries_the_placeholder(self):
        doc = {'rows': [_row()]}
        self.assertEqual([], residue.assert_no_placeholder_names_a_host(doc, 'match_center.json'))

    def test_the_guard_says_where_the_first_row_is(self):
        doc = {'matches': [{'a': {'b': _row(value_source_banned_host='www.fotmob.com')}}]}
        hits = residue.find_placeholder_with_host(doc)
        self.assertEqual('/matches[0]/a/b', hits[0]['path'])


class ThePublishedDocumentsCarryNoPlaceholderThatNamesAHost(unittest.TestCase):
    """The guard itself: these files are what is served, so a residue row in one of them is a lie on screen."""

    FILES = ('match_center.json', 'match_stats.json', 'match_details/index.json')

    def test_no_published_document_reads_the_placeholder_and_names_a_host(self):
        for name in self.FILES:
            path = os.path.join(ROOT, name)
            if not os.path.exists(path):
                continue
            with open(path, encoding='utf-8') as handle:
                doc = json.load(handle)
            hits = residue.find_placeholder_with_host(doc)
            self.assertEqual([], hits, '%s carries %d row(s) that read %s and still name a host, '
                                       'first at %s' % (name, len(hits), residue.NOT_PERMITTED_SOURCE,
                                                        hits[0]['path'] if hits else '-'))


if __name__ == '__main__':
    unittest.main()
