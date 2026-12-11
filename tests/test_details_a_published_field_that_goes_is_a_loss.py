"""A field the previous build published and this one cannot prove stops the row.

`note_dropped` excused any drop whose state was in `LOSS_EXCUSING_STATES`, and `not_probed` is in that set. So a venue
the last build published, missing this build with the state "nobody read it", passed the row through: the value left
the screen, no row stopped, and no line said so. The guard that should have caught it
(`ABuildStampIsNotAField.test_a_lost_field_still_stops_the_row`) went red at 5900a145e and stayed red for sixteen
commits.

The state answers "why is it missing", not "may the row publish without it". The excusal still holds where it is true:
a field the previous row never carried is not a drop at all, and a correction the build can prove is `allow`.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as b  # noqa: E402


class APublishedFieldThatGoesIsALoss(unittest.TestCase):
    def test_a_published_field_lost_to_an_unread_page_stops_the_row(self):
        doc = {'absent': {'venue': 'not_probed'}}
        stopped, _allowed = b.note_dropped(doc, {'has': {'venue': True}})
        self.assertEqual(stopped, ['venue'])
        self.assertIn('venue', doc['stopped']['fields'])

    def test_a_field_the_previous_row_never_carried_is_not_a_drop(self):
        doc = {'absent': {'venue': 'not_probed'}}
        stopped, _allowed = b.note_dropped(doc, {'has': {}})
        self.assertEqual(stopped, [])
        self.assertNotIn('venue', (doc.get('dropped') or {}).get('fields') or [])

    def test_a_correction_the_build_can_prove_publishes(self):
        doc = {'absent': {'stats': 'not_played'}}
        stopped, allowed = b.note_dropped(doc, {'has': {'stats': True}}, allow=('stats',))
        self.assertEqual(stopped, [])
        self.assertEqual(allowed, ['stats'])


if __name__ == '__main__':
    unittest.main()
