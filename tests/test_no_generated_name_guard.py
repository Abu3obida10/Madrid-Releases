"""A served document may not carry a name the closed generator wrote.

Pipeline parent 2026-12-11: `translit` was closed on measured evidence (25.9% / 28.3% / 1.8% reproduction) and the
feed builder deletes `name_ar_generated` on every node - yet 268 served documents still carried it because a document
the lane did not rebuild keeps whatever the old generator wrote. The field said «خالد غالال» for Khaled Gallal on
the coaches of an Al Ahly match, two days after the rule closed, and a lane measuring player names reported zero
because it never looked at coaches.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import no_generated_name_guard as G  # noqa: E402


def tree(root, docs):
    for d in ('match_details', 'team_blocks'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    for name, doc in docs.items():
        with open(os.path.join(root, 'match_details', name), 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)


class NoGeneratedName(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_a_name_a_screen_can_reach_fails(self):
        tree(self.tmp, {'a.json': {'coaches': {'home': {'name_ar': None, 'name_ar_generated': 'خالد غالال'}}}})
        scanned, found, parked, generated = G.scan(self.tmp)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][1], '/coaches/home/name_ar_generated')

    def test_a_provenance_record_of_the_old_rule_is_reported_not_judged(self):
        tree(self.tmp, {'a.json': {'referee': {'name_ar': 'سيمون هوبير',
                                               'provenance': {'name_ar_generated': 'سيمون هوبير'}}}})
        scanned, found, parked, generated = G.scan(self.tmp)
        self.assertEqual(found, [])
        self.assertEqual(len(parked), 1)

    def test_a_clean_document_passes(self):
        tree(self.tmp, {'a.json': {'coaches': {'home': {'name_ar': 'خالد جلال'}}}})
        scanned, found, parked, generated = G.scan(self.tmp)
        self.assertEqual((found, parked), ([], []))

    def test_the_guard_exits_one_and_names_the_document(self):
        tree(self.tmp, {'a.json': {'coaches': {'home': {'name_ar_generated': 'خالد غالال'}}}})
        self.assertEqual(G.main(['--root', self.tmp]), 1)

    def test_the_guard_exits_zero_on_a_clean_tree(self):
        tree(self.tmp, {'a.json': {'coaches': {'home': {'name_ar': 'خالد جلال'}}}})
        self.assertEqual(G.main(['--root', self.tmp]), 0)


if __name__ == '__main__':
    unittest.main()
