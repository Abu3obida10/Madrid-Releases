#!/usr/bin/env python3
"""Two sources that disagree stay as they are, and the row says so beside the value.

Owner 2026-12-11 (parent): 64 rows carried a disagreement in `conflicts` alone, which sits beside no value. The
screen showed a round and nothing on the row said another page called that round something else. The rule is not to
unify the two and not to choose: the value stays as its own source states it, and the disagreement is written next
to it. These tests hold the value still and hold the sentence to naming both sides.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as feed  # noqa: E402


def a_doc(**over):
    doc = {
        'match_key': '2026-12-01|10:00|ys:109373|ys:198616',
        'round': {'value': 'مرحلة الدوري', 'source': 'filgoal match page',
                  'source_url': 'https://www.filgoal.com/matches/376736',
                  'read_at_utc': '2026-12-10T13:32:04Z'},
        'conflicts': [{'field': 'round', 'values': [
            {'value': 'مرحلة الدوري', 'source': 'filgoal match page',
             'read_at_utc': '2026-12-10T13:32:04Z'},
            {'value': 'الجولة 6', 'source': 'ysscores match page',
             'read_at_utc': '2026-12-10T13:08:19Z'}]}],
    }
    doc.update(over)
    return doc


class TheValueStaysAndTheSentenceGoesBesideIt(unittest.TestCase):
    def test_the_published_value_is_not_changed(self):
        doc = a_doc()
        feed.record_conflict_beside_the_value(doc)
        self.assertEqual(doc['round']['value'], 'مرحلة الدوري')

    def test_the_sentence_sits_inside_the_block_the_value_is_in(self):
        doc = a_doc()
        feed.record_conflict_beside_the_value(doc)
        note = doc['round']['conflict_note']
        self.assertIn('الجولة 6', note)
        self.assertIn('ysscores match page', note)
        self.assertIn('filgoal match page', note)
        self.assertIn('not merged', note)

    def test_a_field_nested_one_level_deeper_gets_its_sentence_in_its_own_block(self):
        doc = {'referee': {'name_ar': 'دانيال زيبرت', 'name_latin': 'Daniel Siebert'},
               'conflicts': [{'field': 'referee.name_ar', 'values': [
                   {'value': 'دانيال زيبرت', 'source': 'filgoal match page'},
                   {'value': 'دانييل سيبرت', 'source': 'ysscores match page'}]}]}
        feed.record_conflict_beside_the_value(doc)
        self.assertEqual(doc['referee']['name_ar'], 'دانيال زيبرت')
        self.assertIn('دانييل سيبرت', doc['referee']['name_ar_conflict'])

    def test_a_scalar_field_gets_a_sibling_sentence(self):
        doc = {'competition_ar': 'الدوري الألماني',
               'conflicts': [{'field': 'competition_ar', 'values': [
                   {'value': 'الدوري الألماني', 'source': 'filgoal match page'},
                   {'value': 'بوندسليغا', 'source': 'ysscores match page'}]}]}
        feed.record_conflict_beside_the_value(doc)
        self.assertEqual(doc['competition_ar'], 'الدوري الألماني')
        self.assertIn('بوندسليغا', doc['competition_ar_conflict'])

    def test_the_sentence_follows_the_value_that_is_published_not_the_first_listed(self):
        doc = a_doc()
        doc['conflicts'][0]['values'].reverse()
        feed.record_conflict_beside_the_value(doc)
        note = doc['round']['conflict_note']
        self.assertIn('الجولة 6', note)
        self.assertNotIn('published as ysscores', note)


class TheSentenceIsNotReadBackAsAValue(unittest.TestCase):
    def test_the_note_inside_a_block_is_not_a_published_field(self):
        doc = a_doc()
        feed.record_conflict_beside_the_value(doc)
        self.assertNotIn('round.conflict_note', feed.field_values(doc))

    def test_the_sibling_of_a_scalar_is_not_a_published_field(self):
        doc = {'competition_ar': 'الدوري الألماني',
               'conflicts': [{'field': 'competition_ar', 'values': [
                   {'value': 'الدوري الألماني', 'source': 'a'}, {'value': 'بوندسليغا', 'source': 'b'}]}]}
        feed.record_conflict_beside_the_value(doc)
        self.assertNotIn('competition_ar_conflict', feed.field_values(doc))

    def test_a_document_with_no_disagreement_gains_nothing(self):
        doc = a_doc()
        doc.pop('conflicts')
        feed.record_conflict_beside_the_value(doc)
        self.assertNotIn('conflict_note', doc['round'])


if __name__ == '__main__':
    unittest.main()
