"""The club alias table may not merge two teams. Owner 2026-12-07."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import club_aliases as ca  # noqa: E402

DATA = os.path.join(HERE, '..', 'data', 'club_name_aliases.json')


def doc(*entries):
    return {'clubs': list(entries)}


class AgeGroup(unittest.TestCase):
    def test_senior_name_may_not_alias_an_age_group(self):
        d = doc({'canonical': 'فرنسا تحت 17', 'aliases': ['فرنسا']})
        self.assertTrue(any('age-group' in p for p in ca.validate(d)))

    def test_age_group_alias_of_age_group_is_fine(self):
        d = doc({'canonical': 'فرنسا تحت 17', 'aliases': ['France U17']})
        self.assertEqual(ca.validate(d), [])


class PrefixGuard(unittest.TestCase):
    def test_al_ahly_tripoli_is_blocked(self):
        d = doc({'canonical': 'الأهلي طرابلس', 'aliases': ['الأهلي'], 'scope': ['دوري أبطال أفريقيا']})
        self.assertTrue(any('blocked merge' in p for p in ca.validate(d)))

    def test_al_hilal_needs_a_scope(self):
        d = doc({'canonical': 'الهلال السوداني', 'aliases': ['الهلال']})
        self.assertTrue(any('scope' in p for p in ca.validate(d)))

    def test_al_hilal_is_blocked_even_with_a_scope(self):
        """Confirmed 2026-12-07: three distinct الهلال cids, and two of them inside the same CAF competition."""
        d = doc({'canonical': 'الهلال السوداني', 'aliases': ['الهلال'], 'scope': ['دوري أبطال أفريقيا']})
        d['do_not_alias'] = [{'a': 'الهلال', 'b': 'الهلال السوداني'}]
        self.assertTrue(any('blocked merge' in p for p in ca.validate(d)))

    def test_short_form_without_a_prefix_relationship_needs_no_scope(self):
        d = doc({'canonical': 'سيلتيك', 'aliases': ['سيلتك']})
        self.assertEqual(ca.validate(d), [])


class CanonicalLookup(unittest.TestCase):
    def test_lookup_folds_the_spelling(self):
        d = doc({'canonical': 'توتنهام هوتسبر', 'aliases': ['توتنهام'], 'scope': ['الدوري الإنجليزي']})
        self.assertEqual(ca.canonical_of('توتنهام', d, 'الدوري الإنجليزي'), 'توتنهام هوتسبر')

    def test_unknown_name_comes_back_unchanged(self):
        self.assertEqual(ca.canonical_of('نادي غير معروف', doc()), 'نادي غير معروف')


class ScopeEnforcement(unittest.TestCase):
    d = doc({'canonical': 'الاتحاد السكندري', 'aliases': ['الإتحاد'],
             'scope': ['الدوري المصري', 'كأس الرابطة المصرية']})

    def test_scoped_alias_applies_inside_its_scope(self):
        self.assertEqual(ca.canonical_of('الإتحاد', self.d, 'الدوري المصري'), 'الاتحاد السكندري')

    def test_scoped_alias_does_not_apply_outside_its_scope(self):
        self.assertEqual(ca.canonical_of('الإتحاد', self.d, 'الدوري السعودي'), 'الإتحاد')

    def test_scoped_alias_is_not_applied_when_no_competition_is_given(self):
        self.assertEqual(ca.canonical_of('الإتحاد', self.d), 'الإتحاد')


class ShippedTable(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(DATA), 'club_name_aliases.json not present')
    def test_the_published_table_is_safe(self):
        with open(DATA, encoding='utf-8') as fh:
            d = json.load(fh)
        self.assertEqual(ca.validate(d), [])
        self.assertGreater(len(d.get('clubs') or []), 0)


if __name__ == '__main__':
    unittest.main()
