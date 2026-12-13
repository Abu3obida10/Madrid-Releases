"""A score nobody can prove is published with its number and a marker, and the marker is words.

Owner 2026-12-13 (parent). This file replaces `test_the_centre_publishes_no_unproven_score.py`, which recorded the
older decision (the number is removed). The decision changed on the owner's own rule - "اللي بيقول فيه شك ممنوع
يتمسح بمقارنة" - and removing the file without a replacement would have erased the record of what the centre does
with a number it cannot prove. The old rule hid 52 of 388 finished rows; measured at 18:39Z the score sat on the same
row's own live mirror.

What is recorded here:
  * the number is published, with `score_verified: false` beside it;
  * the marker is Arabic words a screen can draw (`score_note_ar`), not only a boolean in a file;
  * a row that publishes a number may not also carry `score_absent` - the block that says the number is not
    published. Measured on the deployed document 2026-12-13: 57 finished rows carried both, two of them with
    `score_verified: true`;
  * a number with no marker at all is a failure, and so is a marker on a row with no number.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


def a_number(row):
    s = row.get('score') if isinstance(row.get('score'), dict) else {}
    return ((isinstance(row.get('score_home'), int) and isinstance(row.get('score_away'), int))
            or (isinstance(s.get('home'), int) and isinstance(s.get('away'), int)))


class AnUnprovenScoreIsPublishedAndMarked(unittest.TestCase):
    def rows(self):
        return [
            {'match_key': 'unproven', 'status': 'finished', 'score_home': 1, 'score_away': 2,
             'score_source_state': 'unverified',
             'score': {'home': 1, 'away': 2, 'source': 'live-lane/365scores'}},
            {'match_key': 'sourced', 'status': 'finished', 'score_home': 3, 'score_away': 0,
             'score_source_state': 'sourced',
             'score': {'home': 3, 'away': 0, 'verified_url': 'https://example.test/page'}},
            {'match_key': 'noscore', 'status': 'finished', 'score_home': None, 'score_away': None},
        ]

    def marked(self):
        rows = self.rows()
        b.mark_an_unverified_score_in_the_centre(rows)
        return {r['match_key']: r for r in rows}

    def test_the_number_is_published(self):
        rows = self.marked()
        self.assertEqual((1, 2), (rows['unproven']['score_home'], rows['unproven']['score_away']))
        self.assertEqual((1, 2), (rows['unproven']['score']['home'], rows['unproven']['score']['away']))

    def test_the_marker_is_a_boolean_and_words_a_screen_can_draw(self):
        r = self.marked()['unproven']
        self.assertIs(r['score_verified'], False)
        self.assertEqual(r['score_note_ar'], 'النتيجة مش مؤكدة')

    def test_a_proved_score_is_marked_true_and_carries_no_note(self):
        r = self.marked()['sourced']
        self.assertIs(r['score_verified'], True)
        self.assertNotIn('score_note_ar', r)
        self.assertNotIn('score_unproven', r)

    def test_a_published_number_never_carries_the_block_that_says_it_is_not_published(self):
        rows = self.rows()
        for r in rows:
            r['score_absent'] = {'state': 'unverified', 'reason': 'the number is not published as a number'}
        b.mark_an_unverified_score_in_the_centre(rows)
        for r in rows:
            if a_number(r):
                self.assertNotIn('score_absent', r, r['match_key'])

    def test_a_number_with_no_marker_is_a_failure(self):
        rows = self.rows()
        b.mark_an_unverified_score_in_the_centre(rows)
        for r in rows:
            if a_number(r):
                self.assertIn('score_verified', r, 'a published number with no marker: %s' % r['match_key'])

    def test_a_marker_with_no_number_is_a_failure(self):
        rows = self.rows()
        b.mark_an_unverified_score_in_the_centre(rows)
        for r in rows:
            if not a_number(r):
                self.assertNotIn('score_verified', r, 'a marker on a row with no number: %s' % r['match_key'])


if __name__ == '__main__':
    unittest.main()
