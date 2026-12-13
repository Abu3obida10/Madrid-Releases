#!/usr/bin/env python3
"""A club the centre qualifies with its country finds its Latin alias; a bare name never does.

2026-12-13 (parent): four fixtures were refused because 365 returned nothing when searched in Arabic. The cause
was not a missing Latin name - `ys_names.json` keys the unqualified spelling («الأهلي» -> Al Ahli, the Saudi
club) and the centre writes «الأهلي السعودي». Stripping the country word instead would send «الأهلي المصري» to
the Saudi club, so the table is explicit and only a fully qualified name is a key.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location('build_match_events',
                                               os.path.join(ROOT, 'scripts', 'build_match_events.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


class AQualifiedNameHasAnExplicitAlias(unittest.TestCase):
    def test_the_four_saudi_clubs(self):
        self.assertEqual(B.alias_for('الأهلي السعودي'), 'Al Ahli')
        self.assertEqual(B.alias_for('النصر السعودي'), 'Al Nassr FC')
        self.assertEqual(B.alias_for('الاتحاد السعودي'), 'Al Ittihad')
        self.assertEqual(B.alias_for('الشباب السعودي'), 'Al Shabab')

    def test_the_egyptian_ahli_is_not_aliased_to_the_saudi_one(self):
        self.assertIsNone(B.alias_for('الأهلي المصري'))

    def test_a_name_with_no_country_is_untouched(self):
        self.assertIsNone(B.alias_for('ريال مدريد'))

    def test_a_bare_club_name_is_not_a_key(self):
        # only the qualified spelling is in the table: a club added later is added with its qualifier
        self.assertIsNone(B.alias_for('الأهلي'))
        self.assertIsNone(B.alias_for('النصر'))

    def test_whitespace_around_the_name_does_not_hide_the_alias(self):
        self.assertEqual(B.alias_for('  الأهلي السعودي  '), 'Al Ahli')


class TheSearchUsesIt(unittest.TestCase):
    def test_the_alias_is_added_to_the_queries(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_events.py'), encoding='utf-8').read()
        self.assertIn('qualified = alias_for(name)', src)
        self.assertIn('queries.append(qualified)', src)

    def test_two_games_pinning_a_fixture_publish_with_the_ambiguity_recorded(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_events.py'), encoding='utf-8').read()
        self.assertNotIn("return None, None, 'ambiguous: %d games pin to this fixture'", src)
        self.assertIn("ev['ambiguous_match'] = len(uniq) > 1", src)
        self.assertIn("ev['candidates_considered'] = considered", src)


if __name__ == '__main__':
    unittest.main()
