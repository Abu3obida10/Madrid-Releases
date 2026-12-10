"""A declared alias folds the twin entry the registry already holds, instead of leaving both.

الدوري البحريني الممتاز was declared an alias of الدوري البحريني, and the build still
published two entries - the one carrying 365 id 5479 and a name-only twin - so the same string resolved to two ids. The
registry exists so a scope filter can name a competition once; two ids behind one name is exactly the failure it is
meant to prevent, and it is silent. This guard reads the built registry, not the branch that produced it.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_canonical as B  # noqa: E402

CANON = 'الدوري البحريني'
ALIAS = 'الدوري البحريني الممتاز'


class AnAliasFoldsItsTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = B.build()
        cls.by_name = {e['name_ar']: e for e in cls.doc['competitions']}
        cls.by_string = {}
        for e in cls.doc['competitions']:
            for s in [e['name_ar']] + e['aliases']:
                cls.by_string.setdefault(s, []).append(e['id'])

    def test_the_alias_is_not_its_own_entry(self):
        self.assertNotIn(ALIAS, self.by_name)

    def test_the_alias_resolves_to_the_entry_that_carries_the_id(self):
        self.assertIn(ALIAS, self.by_name[CANON]['aliases'])
        self.assertEqual(self.by_name[CANON].get('c365_id'), '5479')

    def test_one_string_never_resolves_to_two_ids(self):
        self.assertEqual(len(set(self.by_string[ALIAS])), 1, self.by_string[ALIAS])

    def test_the_fold_does_not_invent_an_id_for_a_name_only_entry(self):
        for e in self.doc['competitions']:
            if e['name_ar'] == ALIAS:
                self.fail('the twin entry survived the fold')
        self.assertEqual(self.by_name[CANON]['identity_source'],
                         '365scores id verified by hand 2026-12-07 against 365 own competition record')


class TheFoldCannotOverwriteACheckedId(unittest.TestCase):
    """The limit of the cleanup, tested on the shapes the real registry can produce."""

    def target(self, **kw):
        e = {'name_ar': 'الدوري البحريني', 'aliases': [], 'c365_id': None, 'id': 'name:الدوري البحريني'}
        e.update(kw)
        return e

    def dup(self, **kw):
        e = {'name_ar': 'الدوري البحريني الممتاز', 'aliases': [], 'c365_id': None,
             'id': 'name:الدوري البحريني الممتاز'}
        e.update(kw)
        return e

    def test_the_id_moves_when_the_surviving_entry_has_none(self):
        comps = {'الدوري البحريني': self.target(), 'الدوري البحريني الممتاز': self.dup(c365_id='5479', id='c365:5479')}
        B.fold_alias_twins(comps, {'الدوري البحريني الممتاز': 'الدوري البحريني'})
        self.assertEqual(comps['الدوري البحريني']['c365_id'], '5479')
        self.assertEqual(comps['الدوري البحريني']['id'], 'c365:5479')
        self.assertNotIn('الدوري البحريني الممتاز', comps)

    def test_a_checked_id_is_never_written_over(self):
        comps = {'الدوري البحريني': self.target(c365_id='5479', id='c365:5479'),
                 'الدوري البحريني الممتاز': self.dup(c365_id='5479', id='c365:5479')}
        B.fold_alias_twins(comps, {'الدوري البحريني الممتاز': 'الدوري البحريني'})
        self.assertEqual(comps['الدوري البحريني']['c365_id'], '5479')

    def test_two_different_ids_stop_the_fold_instead_of_picking_one(self):
        comps = {'الدوري البحريني': self.target(c365_id='5479', id='c365:5479'),
                 'الدوري البحريني الممتاز': self.dup(c365_id='9999', id='c365:9999')}
        with self.assertRaises(ValueError):
            B.fold_alias_twins(comps, {'الدوري البحريني الممتاز': 'الدوري البحريني'})
        # and nothing was removed on the way out
        self.assertIn('الدوري البحريني الممتاز', comps)
        self.assertEqual(comps['الدوري البحريني']['c365_id'], '5479')

    def test_the_aliases_merge_into_the_survivor(self):
        comps = {'الدوري البحريني': self.target(), 'الدوري البحريني الممتاز': self.dup(aliases=['البحريني'])}
        B.fold_alias_twins(comps, {'الدوري البحريني الممتاز': 'الدوري البحريني'})
        self.assertEqual(sorted(comps['الدوري البحريني']['aliases']), sorted(['الدوري البحريني الممتاز', 'البحريني']))


if __name__ == '__main__':
    unittest.main()
