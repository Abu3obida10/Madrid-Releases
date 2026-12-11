"""`removed_unwitnessed` is only true where the published document carried a value.

`probed_empty` says a page was read for this fixture and did not carry the field: nothing was published, so nothing
left the file. `removed_unwitnessed` says the published document carried a value this build cannot restate, which is
the state that sends a reader looking for what went. The pass that renames one to the other renamed every
`probed_empty` with no value behind it.

Measured on the served set at 2026-12-10T23:27:53Z: 53 upcoming fixtures carried `removed_unwitnessed` for
`referee`, all 53 with `has.referee` false, none with a referee block in its last 25 revisions, and the centre's own
row for the first of them saying the referee was never read (`referee_ar_absent: not_read`).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402


class TheRenameNeedsAValueToRemove(unittest.TestCase):
    def test_no_previous_value_keeps_the_state_the_source_left(self):
        absent = {'referee': 'probed_empty'}
        B.name_the_unwitnessed_removal(absent, {}, {}, {})
        self.assertEqual(absent['referee'], 'probed_empty')

    def test_a_previous_published_value_is_named_as_a_removal(self):
        absent = {'referee': 'probed_empty'}
        prev = {'referee': {'name_latin': 'Simon Hooper',
                            'provenance': {'name_latin': {'source': '365scores game endpoint'}}}}
        out = B.name_the_unwitnessed_removal(absent, {}, {}, prev)
        self.assertEqual(absent['referee'], 'removed_unwitnessed')
        self.assertEqual(out, ['referee'])

    def test_a_value_this_build_still_holds_is_not_a_removal(self):
        absent = {'referee': 'probed_empty'}
        B.name_the_unwitnessed_removal(absent, {'referee': {'name_ar': 'x'}}, {'referee': {'name_ar': 'x'}},
                                       {'referee': {'name_ar': 'x'}})
        self.assertEqual(absent['referee'], 'probed_empty')

    def test_a_nil_nil_score_still_says_why_it_has_no_goals(self):
        absent = {'goals': 'probed_empty'}
        prev = {'goals': {'list': []}}
        B.name_the_unwitnessed_removal(absent, {'score': {'home': 0, 'away': 0}}, {}, prev)
        self.assertIn(absent['goals'], ('no_goals_in_a_0_0', 'removed_unwitnessed'))


if __name__ == '__main__':
    unittest.main()


class AnInheritedRemovalNeedsAValueToo(unittest.TestCase):
    def test_an_inherited_removal_with_no_published_value_is_demoted(self):
        absent = {'referee': 'removed_unwitnessed'}
        B.name_the_unwitnessed_removal(absent, {}, {}, {})
        self.assertEqual(absent['referee'], 'not_probed')

    def test_an_inherited_removal_after_a_read_says_the_page_carried_nothing(self):
        absent = {'referee': 'removed_unwitnessed'}
        B.name_the_unwitnessed_removal(absent, {}, {}, {}, reads=['365scores game endpoint'])
        self.assertEqual(absent['referee'], 'probed_empty')

    def test_an_inherited_removal_with_a_published_value_stands(self):
        absent = {'referee': 'removed_unwitnessed'}
        B.name_the_unwitnessed_removal(absent, {}, {}, {'referee': {'name_latin': 'x'}})
        self.assertEqual(absent['referee'], 'removed_unwitnessed')
