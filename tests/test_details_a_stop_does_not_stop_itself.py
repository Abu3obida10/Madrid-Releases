"""A row stopped once does not stop itself on the next cycle.

A stop writes down what it took off the row in `stopped_removed`, and a name it refused to stop for in
`rejected_stop_names`. `field_values` walked the whole document, so the next build found that record gone from a
document that had no reason to carry it, called it a lost published value, and stopped the row again - and the
record of removing the record went into the same map, one level deeper each cycle. Measured on the 2026-12-10
22:36Z index: 470 of 672 stopped rows were held on `stopped_removed.*` paths alone, with not one real field among
them, and 639 carried a `stopped_removed.stopped_removed.*` path.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402


def doc_with_a_stop():
    return {
        'match_key': '2026-12-01|10:00|ys:8699|ys:614354',
        'venue': {'name_ar': 'ملعب', 'provenance': {'name_ar': {'source': 'ysscores match page'}}},
        'stopped': {'fields': ['referee', 'teams.away.next_match.away'],
                    'reasons': {'referee': 'nothing read this cycle states it',
                                'teams.away.next_match.away': 'nothing read this cycle states it'}},
        'stopped_removed': {'venue.name_ar': 'not_a_loss_this_build_stops_for'},
        'rejected_stop_names': ['venue.capacity'],
    }


class TheRecordIsNotAValue(unittest.TestCase):
    def test_a_removal_record_is_not_a_published_value(self):
        values = B.field_values(doc_with_a_stop())
        self.assertEqual([k for k in values if k.startswith('stopped_removed')], [])
        self.assertEqual([k for k in values if k.startswith('rejected_stop_names')], [])

    def test_a_document_carrying_only_those_records_stops_on_nothing(self):
        prev = doc_with_a_stop()
        nxt = {k: v for k, v in prev.items() if k not in ('stopped_removed', 'rejected_stop_names')}
        self.assertEqual(B.note_nested(nxt, prev), [])

    def test_a_real_field_that_goes_is_still_named(self):
        prev = doc_with_a_stop()
        nxt = {k: v for k, v in prev.items() if k not in ('stopped_removed', 'rejected_stop_names')}
        nxt['venue'] = {'provenance': {'name_ar': {'source': 'ysscores match page'}}}
        self.assertEqual(B.note_nested(nxt, prev), ['venue.name_ar'])


class TheNestingAlreadyWrittenIsTakenBack(unittest.TestCase):
    def test_a_nested_record_goes_and_a_real_stop_stays(self):
        doc = doc_with_a_stop()
        doc['stopped']['fields'] = ['referee', 'stopped_removed.data_as_of',
                                    'stopped_removed.stopped_removed.data_as_of']
        doc['stopped']['reasons'] = {f: 'r' for f in doc['stopped']['fields']}
        doc['stopped_removed'] = {'venue.name_ar': 'not_a_loss_this_build_stops_for',
                                  'stopped_removed.data_as_of': 'not_a_loss_this_build_stops_for'}
        doc['rejected_stop_names'] = ['venue.capacity', 'stopped_removed.teams.away.next_match.away']
        gone = B.collapse_self_referential_stop_records(doc)
        self.assertEqual(doc['stopped']['fields'], ['referee'])
        self.assertEqual(sorted(doc['stopped']['reasons']), ['referee'])
        self.assertEqual(doc['stopped_removed'], {'venue.name_ar': 'not_a_loss_this_build_stops_for'})
        self.assertEqual(doc['rejected_stop_names'], ['venue.capacity'])
        self.assertEqual(len(gone), 4)

    def test_a_row_held_only_by_the_record_publishes_again(self):
        doc = doc_with_a_stop()
        doc['stopped'] = {'fields': ['stopped_removed.data_as_of'], 'reasons': {'stopped_removed.data_as_of': 'r'}}
        B.collapse_self_referential_stop_records(doc)
        self.assertNotIn('stopped', doc)

    def test_an_empty_record_does_not_stay_behind(self):
        doc = {'stopped_removed': {'stopped_removed.x': 'r'}, 'rejected_stop_names': ['stopped_removed.y']}
        B.collapse_self_referential_stop_records(doc)
        self.assertNotIn('stopped_removed', doc)
        self.assertNotIn('rejected_stop_names', doc)


if __name__ == '__main__':
    unittest.main()
