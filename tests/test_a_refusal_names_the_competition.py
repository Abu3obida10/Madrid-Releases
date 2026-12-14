"""A refusal that reports `22 -> 14` and names nothing cannot be acted on. The line names the entry."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from scripts.build_competition_tables import shorter_lists  # noqa: E402


class TestTheRefusalNamesTheEntry(unittest.TestCase):
    def test_a_shorter_scorer_list_is_named_with_both_lengths(self):
        on_disk = {'competitions': {'كأس مصر': {'scorers': [1] * 22}}}
        doc = {'competitions': {'كأس مصر': {'scorers': [1] * 14}}}
        self.assertEqual(shorter_lists(on_disk, doc), [('كأس مصر', 'scorers', 22, 14)])

    def test_a_list_that_grew_is_not_reported(self):
        on_disk = {'competitions': {'x': {'scorers': [1] * 5}}}
        doc = {'competitions': {'x': {'scorers': [1] * 9}}}
        self.assertEqual(shorter_lists(on_disk, doc), [])

    def test_an_entry_that_vanished_is_not_a_shorter_list(self):
        on_disk = {'competitions': {'x': {'scorers': [1] * 5}}}
        doc = {'competitions': {}}
        self.assertEqual(shorter_lists(on_disk, doc), [])

    def test_nothing_is_reported_when_the_documents_are_not_documents(self):
        self.assertEqual(shorter_lists(None, {}), [])
        self.assertEqual(shorter_lists({}, None), [])

    def test_the_line_is_printed_at_the_refusal(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_competition_tables.py'), encoding='utf-8').read()
        i = src.find('a list lost more than the rows that left it carried')
        self.assertTrue(i > 0)
        after = src[i:i + 1200]
        self.assertIn('shorter_lists(on_disk, doc)', after, 'the refusal does not name the entry')
        self.assertIn('SHORTER %s', after)


if __name__ == '__main__':
    unittest.main()
