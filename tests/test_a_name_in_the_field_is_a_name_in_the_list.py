#!/usr/bin/env python3
"""A row that carries a name carries it in `commentators[]` too - the list the detail screen reads per channel.

2026-12-13: two served rows carried `commentator_ar` and an empty `commentators[]`. One name came from
`match_channels.json`, the other from the elgoal weekly overlay; neither writer fills the list, so the card printed
a name the detail screen could not show. The two fields are one fact and may not disagree.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

NAME = 'عبدالله الشهري'
PAGE = 'https://elgoal.net/%D9%85%D8%B9%D9%84%D9%82%D9%8A%D9%86/'
WHEN = '2026-12-13T03:33:20Z'


def row(**kw):
    rec = {'match_key': '2026-12-13|18:30|ys:8697|ys:8178', 'channel_ar': 'شاهد', 'commentator_ar': NAME,
           'commentator_provenance': {'source': 'elgoal_weekly', 'source_url': PAGE, 'read_at_utc': WHEN}}
    rec.update(kw)
    return rec


class TheListCarriesTheNameTheFieldCarries(unittest.TestCase):
    def test_a_name_with_an_empty_list_gets_one_entry(self):
        rec = row(commentators=[])
        self.assertEqual(B.settle_commentators_from_the_name([rec]), 1)
        self.assertEqual(len(rec['commentators']), 1)
        entry = rec['commentators'][0]
        self.assertEqual(entry['commentator_ar'], NAME)
        self.assertEqual(entry['channel_ar'], 'شاهد')
        self.assertEqual(entry['source_url'], PAGE)
        self.assertEqual(entry['read_at'], WHEN)

    def test_the_entry_says_where_it_came_from(self):
        """2026-12-18 (parent 09:42 EET): this asked for `derived_from_the_row` on the entry. That marker belonged to
        a 2026-12-13 definition of `settle_commentators_from_the_name` that a second definition (2026-12-14, parent)
        shadowed: the build ran the newer one, which says where the list came from on the ROW
        (`commentators_from`) and leaves out a field it does not hold rather than publishing a null. Two functions
        with one name is why the test and the code disagreed - the dead one is deleted."""
        rec = row(commentators=[])
        B.settle_commentators_from_the_name([rec])
        self.assertEqual(rec['commentators_from'], 'commentator_ar')
        self.assertNotIn('derived_from_the_row', rec['commentators'][0])

    def test_a_row_that_already_has_a_list_is_untouched(self):
        pairs = [{'channel_ar': 'StarzPlay', 'commentator_ar': NAME, 'source_url': PAGE, 'read_at': WHEN}]
        rec = row(commentators=list(pairs))
        self.assertEqual(B.settle_commentators_from_the_name([rec]), 0)
        self.assertEqual(rec['commentators'], pairs)

    def test_a_row_with_no_name_is_untouched(self):
        rec = row(commentator_ar=None, commentators=[])
        self.assertEqual(B.settle_commentators_from_the_name([rec]), 0)
        self.assertEqual(rec['commentators'], [])

    def test_a_name_with_no_provenance_still_reaches_the_list(self):
        rec = {'match_key': 'k', 'channel_ar': None, 'commentator_ar': NAME, 'commentators': []}
        self.assertEqual(B.settle_commentators_from_the_name([rec]), 1)
        entry = rec['commentators'][0]
        self.assertEqual(entry['commentator_ar'], NAME)
        # 2026-12-14 (parent): a source this file does not hold is not a source it invents, and a null in its place
        # reads as "there is a page and it is empty". The keys are absent, not None.
        self.assertNotIn('source_url', entry)
        self.assertNotIn('read_at', entry)

    def test_the_state_and_the_field_are_not_touched(self):
        rec = row(commentators=[], commentator_state='announced')
        B.settle_commentators_from_the_name([rec])
        self.assertEqual(rec['commentator_state'], 'announced')
        self.assertEqual(rec['commentator_ar'], NAME)


if __name__ == '__main__':
    unittest.main()
