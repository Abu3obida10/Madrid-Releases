#!/usr/bin/env python3
"""A name-only competition says what was checked, and a declared spelling is an alias with or without a fixture.

2026-12-10: `الدوري العراقي الدرجة الأولى` stayed name-only after a search that found nothing to attach to it -
365's Iraq catalogue holds three competitions and none is a first division, and none of the 20 clubs in the ten rows
filed under that name plays in the top flight's table. That answer lived in a conversation, so the next reader would
have repeated the search. It is recorded on the entry now, after the generic sentence rather than instead of it: the
generic one says the identity is unconfirmed, the specific one says why it will stay that way.

The same day, two names that had just been given ids lost the second spelling the registry declares for them, because
the alias loop only reaches an entry through a centre string and the centre carries neither of their fixtures. A
declared spelling is a decision about identity, so it now lands whether or not the centre serves a fixture today.

RED   an entry whose reason was recorded but not carried, and a group whose second spelling never became an alias
GREEN the same file once the reason is joined onto the entry and the declared spellings are applied to it

Run: python3 -m unittest tests.test_name_only_reasons_say_what_was_checked -v   (stdlib only, no network)
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_competition_canonical as C  # noqa: E402


class TheReasonIsOnTheRow(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.doc = C.build()
        cls.unresolved = {u['string']: u for u in cls.doc['unresolved']}

    def test_a_recorded_reason_is_carried_after_the_generic_sentence(self):
        for name, reason in C.NAME_ONLY_REASONS.items():
            self.assertIn(name, self.unresolved, name)
            why = self.unresolved[name]['why']
            self.assertTrue(why.startswith(C.NAME_ONLY_WHY), why[:80])
            self.assertIn(reason, why, name)

    def test_a_reason_does_not_outlive_the_state_it_describes(self):
        # a reason kept after the entry got an id would be a sentence about a state that ended
        with_id = {e['name_ar'] for e in self.doc['competitions'] if e.get('c365_id')}
        stale = sorted(set(C.NAME_ONLY_REASONS) & with_id)
        self.assertEqual(stale, [], 'these entries have an id and still carry a name-only reason')

    def test_the_reasons_map_is_not_empty(self):
        self.assertGreater(len(C.NAME_ONLY_REASONS), 0)

    def test_the_iraq_entry_names_what_was_checked(self):
        why = self.unresolved['الدوري العراقي الدرجة الأولى']['why']
        for fact in ('countries=114', '6822', '7181', '7270', '20 clubs'):
            self.assertIn(fact, why, fact)


class ADeclaredSpellingIsAnAlias(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.doc = C.build()
        cls.by_name = {e['name_ar']: e for e in cls.doc['competitions']}
        cls.by_id = {e['id']: e for e in cls.doc['competitions']}

    def test_every_declared_spelling_lands_on_its_canonical_entry(self):
        # the centre carries neither of these two fixtures, and before 2026-12-10 that was enough to drop the alias
        for group in C.OWNER_VARIANTS:
            entry = self.by_name.get(group['canonical'])
            if entry is None:
                continue
            for key in group['keys']:
                if key == group['canonical']:
                    continue
                self.assertIn(key, entry['aliases'], (group['canonical'], key))

    def test_the_two_ids_verified_on_2026_12_10_carry_their_second_spelling(self):
        pairs = {'c365:5447': 'كأس سوبر إعمار', 'c365:8268': 'كأس إنتركونتيننتال'}
        for cid, other in pairs.items():
            self.assertIn(cid, self.by_id, cid)
            self.assertIn(other, self.by_id[cid]['aliases'], cid)
            self.assertIn('verified by hand 2026-12-10', self.by_id[cid]['identity_source'], cid)


if __name__ == '__main__':
    unittest.main()
