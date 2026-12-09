"""A disagreement between two sources is written on the row, not computed and dropped.

Owner 2026-12-09 (parent 14:42): the row publishes one value by its existing priority. Before this, the filgoal
statement of a ground was compared with the FotMob one and nothing else was, the ysscores and centre statements of
a venue or a referee were never looked at, and the round was not compared at all. A disagreement that is computed
and then dropped is worse than one never computed: the row reads as if every source agreed.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as feed  # noqa: E402


class Conflicts(unittest.TestCase):
    def test_two_different_venues_publish_one_and_record_the_other(self):
        doc = {'venue': {'name_ar': 'استاد القاهرة الدولي'}, 'conflicts': []}
        published = dict(doc['venue'])
        n = feed.note_conflict(doc, 'venue.name_ar',
                               {'value': 'استاد القاهرة الدولي', 'source': 'filgoal match page',
                                'source_url': 'https://www.filgoal.com/matches/1',
                                'read_at_utc': '2026-12-09T12:00:00Z'},
                               [{'value': 'ملعب الكلية الحربية', 'source': 'published match_center.json',
                                 'read_at_utc': '2026-12-09T12:10:00Z'}])
        self.assertEqual(n, 1)
        self.assertEqual(doc['venue'], published, 'the published value is not changed by recording')
        entry = doc['conflicts'][0]
        self.assertEqual(entry['field'], 'venue.name_ar')
        self.assertEqual([v['value'] for v in entry['values']],
                         ['استاد القاهرة الدولي', 'ملعب الكلية الحربية'])
        self.assertEqual(entry['values'][1]['source'], 'published match_center.json')
        self.assertIn('read_at_utc', entry['values'][1])

    def test_two_sources_with_the_same_venue_record_nothing(self):
        doc = {'conflicts': []}
        n = feed.note_conflict(doc, 'venue.name_ar',
                               {'value': 'استاد القاهرة الدولي', 'source': 'filgoal match page'},
                               [{'value': 'استاد القاهرة الدولي', 'source': 'ysscores match page'}])
        self.assertEqual(n, 0)
        self.assertEqual(doc['conflicts'], [])

    def test_a_spelling_difference_is_not_a_conflict(self):
        doc = {'conflicts': []}
        n = feed.note_conflict(doc, 'venue.name_ar',
                               {'value': 'استاد القاهرة الدولى', 'source': 'filgoal match page'},
                               [{'value': 'ستاد القاهرة الدولي', 'source': 'ysscores match page'}])
        self.assertEqual(n, 0)

    def test_the_same_value_is_not_recorded_twice(self):
        doc = {'conflicts': []}
        cand = {'value': 'ملعب الكلية الحربية', 'source': 'published match_center.json'}
        n = feed.note_conflict(doc, 'venue.name_ar', {'value': 'استاد القاهرة الدولي'}, [cand, dict(cand)])
        self.assertEqual(n, 1)
        self.assertEqual(len(doc['conflicts']), 1)

    def test_round_wording_is_not_a_conflict(self):
        # Owner 2026-12-09 (parent 14:45): 69 of the 79 round disagreements on the 12:27 build were the same
        # round in different words. Every one of these is one round.
        for a, b in (('الأسبوع 14', 'الجولة 14'),
                     ('الأسبوع 14', 'الجولة ١٤'),
                     ('الأسبوع 14', 'الجولة الرابعة عشرة'),
                     ('دور ال32', 'دور الـ 32'),
                     ('الجولة 21 - مباراة الإياب', 'الجولة 21'),
                     ('الجولة 18 - مباراة الذهاب', 'الأسبوع 18')):
            self.assertTrue(feed.same_round(a, b), '%s / %s' % (a, b))

    def test_a_different_round_number_is_a_conflict(self):
        self.assertFalse(feed.same_round('الأسبوع 14', 'الأسبوع 15'))
        self.assertFalse(feed.same_round('الجولة 14', 'الجولة الرابعة والعشرون'))
        # a phase name carries no number, so it is compared as text and disagrees with a numbered round
        self.assertFalse(feed.same_round('دور المجموعات', 'الجولة 6'))
        self.assertFalse(feed.same_round('مرحلة الدوري', 'الجولة 6'))

    def test_the_round_call_records_only_a_real_difference(self):
        doc = {'conflicts': []}
        chosen = {'value': 'الأسبوع 14', 'source': 'filgoal match page'}
        n = feed.note_conflict(doc, 'round', chosen,
                               [{'value': 'الجولة ١٤', 'source': 'published match_center.json'},
                                {'value': 'الجولة 15', 'source': 'ysscores match page'}],
                               same=feed.same_round)
        self.assertEqual(n, 1)
        self.assertEqual(doc['conflicts'][0]['values'][1]['value'], 'الجولة 15')

    def test_the_three_fields_that_were_compared_and_dropped_are_wired(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                                'build_match_details_feed.py'), encoding='utf-8').read()
        for field in ("note_conflict(doc, 'round'", "note_conflict(doc, 'venue.name_ar'",
                      "note_conflict(doc, 'referee.name_ar'"):
            self.assertIn(field, src)
        self.assertIn("rec.get('round_ar'), 'source': S_CENTRE", src)

    def test_the_centre_is_not_a_candidate_for_the_ground_or_the_referee(self):
        # Owner 2026-12-09 (parent 14:45): 213 of the first 238 predicted conflicts were the centre's short
        # ground name against a page's full name - the same ground, and noise in a field that has to be read.
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                                'build_match_details_feed.py'), encoding='utf-8').read()
        self.assertNotIn("rec.get('stadium_ar'), 'source': S_CENTRE", src)
        self.assertNotIn("rec.get('referee_ar'), 'source': S_CENTRE", src)


if __name__ == '__main__':
    unittest.main()
