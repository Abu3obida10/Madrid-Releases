"""The frequencies `sources` field has two published shapes, and one meaning."""
import unittest

from scripts.freq_sources import measured_sources, source_names

V1 = {'sources': ['bein.com/en/frequencies', 'KingOfSat', 'bein.com/en/frequencies']}
V2 = {'sources': [
    {'name': 'bein.com/en/frequencies', 'value': {'frequency': '10810'}, 'measured': True},
    {'name': 'bein.com/en/frequencies', 'value': None, 'measured': True},
    {'name': 'KingOfSat', 'value': {'frequency': '10810'}, 'measured': True},
    {'name': 'cne-eg.com', 'value': {'frequency': '10810'}, 'measured': False},
]}


class TheTwoShapes(unittest.TestCase):
    def test_names_are_distinct_in_both_shapes(self):
        self.assertEqual(source_names(V1), ['bein.com/en/frequencies', 'KingOfSat'])
        self.assertEqual(source_names(V2), ['bein.com/en/frequencies', 'KingOfSat', 'cne-eg.com'])

    def test_a_counted_source_is_one_that_recorded_a_value(self):
        # v1 carries no measurement, so every name in it counts.
        self.assertEqual(measured_sources(V1), ['bein.com/en/frequencies', 'KingOfSat'])
        # v2 repeats a source per read and marks the empty ones: the count is
        # sources that recorded something, not reads attempted.
        self.assertEqual(measured_sources(V2), ['bein.com/en/frequencies', 'KingOfSat'])

    def test_the_count_does_not_move_with_the_shape(self):
        self.assertEqual(len(measured_sources(V1)), 2)
        self.assertEqual(len(measured_sources(V2)), 2)

    def test_an_unknown_entry_raises_instead_of_being_skipped(self):
        with self.assertRaises(ValueError):
            source_names({'sources': [42]})

    def test_a_line_without_sources_is_empty_not_an_error(self):
        self.assertEqual(source_names({}), [])
        self.assertEqual(measured_sources({'sources': []}), [])


if __name__ == '__main__':
    unittest.main()
