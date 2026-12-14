"""Whoever saves match_channels.json writes the decided team names, not only the lane that used to.

match_channels.json has nineteen writers and the decided-name pass lived inside one of them. Measured on the served
file on 2026-12-10: nine values carried a spelling data/team_names.json had already decided against, and running
team_names.apply on those same served rows fixed all nine - the code was right, the writer was one of nineteen.

These tests hold the pass where it now lives, in feed_stamp.save_feed, and hold the two things that make it work:
the decision is applied BEFORE the change comparison, so the version marker moves when a name moves; and a second
save of the same content changes nothing and does not move the marker.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import feed_stamp  # noqa: E402
import team_names  # noqa: E402

# a decided id from the repo's own table: 10189 prints شالكة, and the served channels file carried شالكه
DECIDED_ID = '10189'

# 2026-12-10: save_feed refuses a write to match_channels.json that does not say whether it ran the scope filter.
# This test builds its own document from nothing, so it did not filter anything, and it says so the way a writer does.
SCOPE = {'merged': False, 'by': 'test_channels_names_are_written_at_save'}


def _decided():
    table = team_names.load()
    e = table.get(DECIDED_ID)
    return (e.get('name') if isinstance(e, dict) else e) or None


def _channels(printed):
    return {'schema': 3, 'matches': [{'match_key': '2026-12-06|14:30|ys:10189|ys:9789',
                                      'home_name_ar': printed, 'away_name_ar': 'هامبورغ'}]}


class ChannelsNamesAtSave(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.path = os.path.join(self.d, 'match_channels.json')

    def test_the_table_has_a_decision_for_the_id_under_test(self):
        # if the decision ever leaves the table this file's premise is gone, and it should say so rather than pass
        self.assertTrue(_decided(), DECIDED_ID)

    def test_a_wrong_spelling_is_fixed_by_whoever_saves(self):
        want = _decided()
        doc = _channels('شالكه')
        feed_stamp.save_feed(self.path, doc, scope=SCOPE)
        written = json.load(io.open(self.path, encoding='utf-8'))
        self.assertEqual(written['matches'][0]['home_name_ar'], want)

    def test_the_marker_moves_because_the_content_moved(self):
        # the pass runs before the comparison, so a save that fixes a name is a save whose marker moves
        changed, stamp = feed_stamp.save_feed(self.path, _channels('شالكه'), scope=SCOPE)
        self.assertTrue(changed)
        self.assertTrue(stamp)

    def test_a_second_save_of_the_same_content_changes_nothing(self):
        feed_stamp.save_feed(self.path, _channels('شالكه'), scope=SCOPE)
        before = feed_stamp.marker(json.load(io.open(self.path, encoding='utf-8')))
        changed, stamp = feed_stamp.save_feed(self.path, _channels('شالكه'), scope=SCOPE)
        self.assertFalse(changed)
        self.assertEqual(stamp, before)

    def test_a_row_already_right_is_left_alone(self):
        want = _decided()
        changed, _ = feed_stamp.save_feed(self.path, _channels(want), scope=SCOPE)
        self.assertTrue(changed)  # the file did not exist before, so this write is a change
        written = json.load(io.open(self.path, encoding='utf-8'))
        self.assertEqual(written['matches'][0]['home_name_ar'], want)

    def test_a_centre_document_is_not_touched(self):
        # the centre carries home_ar with a home_team_id field; it is a different shape and a different writer
        doc = {'schema': 3, 'matches': [{'match_key': 'k', 'home_ar': 'شالكه', 'home_team_id': 10189,
                                         'away_ar': 'هامبورغ', 'away_team_id': 9789}]}
        self.assertIsNone(feed_stamp.reapply_team_names(doc))
        feed_stamp.save_feed(self.path, doc, scope=SCOPE)
        written = json.load(io.open(self.path, encoding='utf-8'))
        self.assertEqual(written['matches'][0]['home_ar'], 'شالكه')

    def test_a_document_without_matches_is_not_touched(self):
        self.assertIsNone(feed_stamp.reapply_team_names({'competitions': []}))
        self.assertIsNone(feed_stamp.reapply_team_names(None))


if __name__ == '__main__':
    unittest.main()
