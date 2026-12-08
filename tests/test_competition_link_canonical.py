"""A competition linked only under its alternate spellings leaves its canonical name empty.

Owner 2026-12-08: كأس الكونفدرالية الإفريقية is the canonical name of c365:627 in data/competition_canonical.json,
and it was the one spelling LINK did not carry. It was published unreachable with no rows while its three alternates
(CAF Confederation Cup, كأس الكونفدرالية, كأس الكونفيدرالية) each carried the same 16 - so a screen keyed on the
canonical name, which is the name the feed's own canonical map uses, opened the standings screen to nothing.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as T  # noqa: E402


def canonical():
    return json.load(open(os.path.join(ROOT, 'data', 'competition_canonical.json'), encoding='utf-8'))['competitions']


class CanonicalSpelling(unittest.TestCase):
    def test_every_canonical_name_of_a_linked_competition_is_linked_itself(self):
        linked_ids = {row[1] for row in T.LINK}
        linked_names = {row[0] for row in T.LINK}
        missing = [(c['name_ar'], c.get('c365_id')) for c in canonical()
                   if c.get('c365_id') in linked_ids and c['name_ar'] not in linked_names]
        self.assertEqual(missing, [], 'a competition is linked only under an alternate spelling: %r' % (missing,))

    def test_the_confederation_cup_is_linked_under_its_canonical_name(self):
        ids = {row[0]: row[1] for row in T.LINK}
        self.assertEqual(ids.get('كأس الكونفدرالية الإفريقية'), '627')
