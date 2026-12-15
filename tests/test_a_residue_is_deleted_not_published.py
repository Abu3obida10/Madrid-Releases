"""A published document carries no trace of a policy that no longer exists.

Owner 2026-12-15 11:40 Cairo (parent): no host is banned - the user's own rule (13 Dec 00:13) authorises every
source - and the published files still said otherwise: `value_source_banned_host`, `value_source_banned_was` and the
literal `not_permitted_source` rode along on rows whose values were already restored. 601 rows recorded the
placeholder itself as the value that had been removed, so no URL could be rebuilt from them and they kept both the
placeholder and the note.

The rule pinned here: the residue is deleted in every case, and a field whose whole value is the placeholder is
deleted rather than published as a word. What the file says about a source is either a value or nothing.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_guard as pg  # noqa: E402

MARKERS = ('value_source_banned_host', 'value_source_banned_was', 'not_permitted_source')


def carries_a_marker(doc):
    return any(m in json.dumps(doc, ensure_ascii=False) for m in MARKERS)


class AResidueIsDeletedNotPublished(unittest.TestCase):
    def test_a_row_that_recorded_the_placeholder_as_the_removed_value_keeps_neither(self):
        doc = {'stats': {'source_url': 'not_permitted_source',
                         'value_source_banned_host': 'www.fotmob.com',
                         'value_source_banned_was': 'not_permitted_source'}}
        out = pg.restore_banned_source_urls(doc)
        self.assertEqual(1, out['unrestorable'])
        self.assertFalse(carries_a_marker(doc))

    def test_a_field_that_is_only_the_placeholder_is_deleted(self):
        doc = {'venue': {'source_url': 'not_permitted_source'}}
        pg.restore_banned_source_urls(doc)
        self.assertEqual({}, doc['venue'])

    def test_a_real_url_in_the_evidence_is_put_back(self):
        doc = {'referee': {'source_url': 'not_permitted_source',
                           'value_source_banned_host': 'www.fotmob.com',
                           'value_source_banned_was': 'https://www.fotmob.com/match/5795558'}}
        out = pg.restore_banned_source_urls(doc)
        self.assertEqual(1, out['restored'])
        self.assertEqual('https://www.fotmob.com/match/5795558', doc['referee']['source_url'])
        self.assertFalse(carries_a_marker(doc))

    def test_a_row_that_already_names_a_page_loses_only_the_note(self):
        doc = {'h2h': {'source_url': 'https://example.test/x',
                       'value_source_banned_host': 'www.fotmob.com',
                       'value_source_banned_was': 'https://www.fotmob.com/match/1'}}
        out = pg.restore_banned_source_urls(doc)
        self.assertEqual(1, out['kept'])
        self.assertEqual('https://example.test/x', doc['h2h']['source_url'])
        self.assertFalse(carries_a_marker(doc))

    def test_no_marker_survives_a_nested_document(self):
        doc = {'matches': [{'home': {'players': {'stars': [{'photo': 'p', 'source_url': 'not_permitted_source',
                                                             'value_source_banned_host': 'www.fotmob.com',
                                                             'value_source_banned_was': 'not_permitted_source'}]}}}]}
        pg.restore_banned_source_urls(doc)
        self.assertFalse(carries_a_marker(doc))


if __name__ == '__main__':
    unittest.main()
