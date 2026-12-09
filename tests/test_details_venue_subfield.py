"""A part of the ground the screen does not draw no longer holds the whole row back.

Losing `venue.capacity`, `venue.country_code`, `venue.name_latin` or `venue.source_kind` is still recorded
(dropped, with a written reason), and it no longer stops the row. A field the screen never draws protects
nobody by holding a row back, and a row frozen on the last published copy ages into stale data. The fields the
screen draws still stop it exactly as before.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as feed  # noqa: E402


class VenueSubfield(unittest.TestCase):
    def test_a_lost_capacity_does_not_stop_the_row_but_is_recorded(self):
        prev = {'venue': {'name_ar': 'استاد السويس', 'capacity': 19676, 'country_code': 'EGY'}, 'absent': {}}
        doc = {'venue': {'name_ar': 'استاد السويس'}, 'absent': {}}
        gone = feed.note_nested(doc, prev, reads=['365scores game endpoint'])
        self.assertIn('venue.capacity', gone)
        self.assertNotIn('venue.capacity', (doc.get('stopped') or {}).get('fields') or [])
        self.assertIn('venue.capacity', (doc.get('dropped') or {}).get('fields') or [])
        self.assertTrue(doc['absent'].get('venue.capacity'), 'the removal keeps a written reason')

    def test_the_ground_itself_still_stops_the_row(self):
        # `venue.name_ar` is no longer a loss (a rule-built Arabic name is withdrawn on purpose, and the Latin
        # name is what the screen draws); `venue.city` is a value a page states and still stops the row.
        prev = {'venue': {'name_ar': 'استاد السويس', 'city': 'السويس', 'capacity': 19676}, 'absent': {}}
        doc = {'absent': {}}
        feed.note_nested(doc, prev, reads=['365scores game endpoint'])
        stopped = (doc.get('stopped') or {}).get('fields') or []
        self.assertIn('venue.city', stopped)
        self.assertNotIn('venue.name_ar', stopped)
        self.assertNotIn('venue.capacity', stopped)

    def test_a_stale_stopped_block_naming_only_these_paths_is_cleared(self):
        row = feed.stopped_row({'has': {'venue': True}, 'absent': {}},
                               {'fields': ['venue.capacity', 'venue.country_code'], 'reason': 'x'}, {})
        self.assertNotIn('stopped', row)


if __name__ == '__main__':
    unittest.main()
