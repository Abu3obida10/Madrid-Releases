"""A marker is not a policy, and "the source has no such field" is not "there is nothing".

Two defects, measured on the served files at 2026-12-13T16:02Z:

  * 151 of the 379 finished rows carried `source_not_permitted:www.fotmob.com` (and `value_source_banned_host`)
    over values the file was still holding. The owner emptied the ban list (`publish_guard.BANNED_HOSTS = ()`,
    856fc1eb1), but `banned_source_paths` read the marker out of the previous document and treated it as the rule,
    so the ban kept rewriting itself. 44 of the 46 h2h rows carrying the marker have real meetings sitting in
    `match_h2h.json`.
  * all 115 rows saying `no_meetings` had a shard with no `h2h` key at all - 365scores and ESPN do not carry the
    field - so the row answered a question nobody asked. A fixture with no entry in `match_h2h.json` now says
    `source_has_no_h2h_field`.

The cases run the functions, not the file's text.
"""
import importlib.util
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SCRIPT = SCRIPTS / "build_match_details_feed.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _feed():
    spec = importlib.util.spec_from_file_location("build_match_details_feed", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CARRIED = {'h2h': {'provenance': {'value_source_banned_host': 'www.fotmob.com',
                                  'value_source_banned_was': {'was': 'https://www.fotmob.com/match/1'}}}}


class AMarkerIsNotAPolicy(unittest.TestCase):
    def test_a_marker_under_no_ban_names_no_path(self):
        f = _feed()
        f.publish_guard.BANNED_HOSTS = ()
        self.assertEqual(f.banned_source_paths(CARRIED), {})

    def test_a_marker_under_a_ban_still_names_its_path(self):
        f = _feed()
        try:
            f.publish_guard.BANNED_HOSTS = ('fotmob.com',)
            self.assertEqual(f.banned_source_paths(CARRIED), {'h2h.provenance': 'www.fotmob.com'})
        finally:
            f.publish_guard.BANNED_HOSTS = ()

    def test_no_marker_means_no_path_even_under_a_ban(self):
        f = _feed()
        try:
            f.publish_guard.BANNED_HOSTS = ('fotmob.com',)
            self.assertEqual(f.banned_source_paths({'h2h': {'matches': []}}), {})
        finally:
            f.publish_guard.BANNED_HOSTS = ()


class AFieldTheSourceNeverHadIsNotNoMeetings(unittest.TestCase):
    def test_a_fixture_no_h2h_source_was_read_for_says_so(self):
        f = _feed()
        self.assertEqual(f.h2h_absence({}, source_read=False), 'source_has_no_h2h_field')

    def test_a_fixture_the_source_was_read_for_and_had_nothing_says_no_meetings(self):
        f = _feed()
        self.assertEqual(f.h2h_absence({}, source_read=True), 'no_meetings')

    def test_a_caller_that_does_not_say_keeps_the_older_answer(self):
        f = _feed()
        self.assertEqual(f.h2h_absence({}), 'no_meetings')

    def test_a_block_whose_meetings_name_neither_side_keeps_its_own_word(self):
        # rows_unreadable and source_has_no_h2h_field are different facts: the first says the source states
        # meetings that cannot be printed, the second says no source carrying the field was read at all. A block
        # that carries rows proves a source was read, so its own word wins over "no source was read".
        f = _feed()
        self.assertEqual(f.h2h_absence({'matches': [{'date': '2026-01-01'}]}, source_read=False), 'rows_unreadable')

    def test_an_unreadable_count_keeps_its_own_word(self):
        f = _feed()
        self.assertEqual(f.h2h_absence({'unreadable_rows': 2}, source_read=False), 'rows_unreadable')

    def test_the_new_state_is_not_the_old_one(self):
        f = _feed()
        self.assertNotEqual(f.h2h_absence({}, source_read=False), f.h2h_absence({}, source_read=True))


class ABlockThatExplainsNothingSaysSo(unittest.TestCase):
    """A blank is not a state. 116 rows published no referee block and no reason, and the index counted them as
    `missing` with "no written reason" - a defect nobody could name. The word goes on the row; the defect count
    stays where it was, because a row learning to say it has no reason is not the reason going away.
    """

    def test_an_absent_block_with_no_reason_gets_the_word(self):
        f = _feed()
        doc = {'referee': None, 'absent': {}}
        f.state_a_reason_where_none_was_written(doc)
        self.assertEqual(doc['absent']['referee'], 'reason_unrecorded')

    def test_a_reason_already_written_is_left_alone(self):
        f = _feed()
        doc = {'referee': None, 'absent': {'referee': 'no_source'}}
        f.state_a_reason_where_none_was_written(doc)
        self.assertEqual(doc['absent']['referee'], 'no_source')

    def test_a_block_that_publishes_is_not_given_a_reason(self):
        f = _feed()
        doc = {'referee': {'name_ar': 'x'}, 'absent': {}}
        f.state_a_reason_where_none_was_written(doc)
        self.assertNotIn('referee', doc['absent'])

    def test_the_defect_count_does_not_fall_because_the_row_now_says_it(self):
        f = _feed()
        self.assertEqual(f.field_state(False, 'reason_unrecorded'), 'missing')


if __name__ == '__main__':
    unittest.main()
