#!/usr/bin/env python3
"""The commentator the centre states reaches the document, with the state that says which kind of answer it is.

The details feed published no commentator: the channel lane owns that half of the row, so the builder left it out
and a fixture with a name on its centre row reached the screen with an empty cell. These pin the block the document
now carries, the two absences told apart, and the row that publishes nothing because the centre says nothing.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def centre_row(**over):
    rec = {'match_key': '2026-12-02|20:15|ys:10261|ys:10260',
           'commentator_ar': 'علي محمد علي',
           'commentator_state': 'announced',
           'commentator_provenance': {'source': 'match_channels',
                                      'source_label': 'match_channels.json',
                                      'page_not_recorded': True},
           'commentator_page_evidence': {'source_url': 'https://www.masrawy.com/sports/3087302/',
                                         'read_at_utc': '2026-12-07T03:25:00+02:00',
                                         'read_from': 'data/filgoal_match_pages.json'}}
    rec.update(over)
    return rec


class CommentatorsBlock(unittest.TestCase):
    def test_a_named_commentator_is_published_with_its_state_and_page(self):
        block = feed.commentators_block(centre_row())
        self.assertEqual(block['name_ar'], 'علي محمد علي')
        self.assertEqual(block['name_ar_source'], 'source')
        self.assertEqual(block['state'], 'announced')
        self.assertEqual(block['provenance']['name_ar']['source'], 'match_channels.json')
        self.assertEqual(block['provenance']['name_ar']['source_url'],
                         'https://www.masrawy.com/sports/3087302/')
        self.assertEqual(block['provenance']['name_ar']['read_at_utc'], '2026-12-07T03:25:00+02:00')
        self.assertEqual(block['sources'][0]['source'], 'match_channels.json')

    def test_not_announced_yet_is_a_state_and_carries_no_name(self):
        block = feed.commentators_block(centre_row(commentator_ar=None, commentator_state='not_announced_yet'))
        self.assertEqual(block, {'state': 'not_announced_yet', 'sources': [{'source': 'match_channels.json',
                                                                             'source_url': 'https://www.masrawy.com/sports/3087302/',
                                                                             'read_at_utc': '2026-12-07T03:25:00+02:00'}]})

    def test_not_listed_is_a_different_state_from_not_announced_yet(self):
        listed = feed.commentators_block(centre_row(commentator_ar=None, commentator_state='not_listed'))
        later = feed.commentators_block(centre_row(commentator_ar=None, commentator_state='not_announced_yet'))
        self.assertEqual(listed['state'], 'not_listed')
        self.assertEqual(later['state'], 'not_announced_yet')
        self.assertNotEqual(listed['state'], later['state'])

    def test_a_disputed_name_keeps_the_name_and_brings_both_readings(self):
        dispute = {'status': 'both kept: two sources name two people',
                   'rule': 'neither name is chosen and neither is dropped',
                   'values': [{'name_ar': 'علي محمد علي', 'source': 'match_channels'},
                              {'name_ar': 'علي علي', 'source': 'filgoal'}]}
        block = feed.commentators_block(centre_row(commentator_state='disputed',
                                                   commentator_dispute=dispute))
        self.assertEqual(block['state'], 'disputed')
        self.assertEqual(block['name_ar'], 'علي محمد علي')
        self.assertEqual(len(block['dispute']['values']), 2)

    def test_a_row_with_neither_a_name_nor_a_state_publishes_no_block(self):
        self.assertIsNone(feed.commentators_block(centre_row(commentator_ar=None, commentator_state=None)))

    def test_a_name_with_no_recorded_page_still_names_the_centre_as_its_source(self):
        block = feed.commentators_block(centre_row(commentator_provenance={},
                                                   commentator_page_evidence={}))
        self.assertEqual(block['provenance']['name_ar']['source'], 'published match_center.json')
        self.assertIsNone(block['provenance']['name_ar']['source_url'])
        self.assertIsNone(block['provenance']['name_ar']['read_at_utc'])


if __name__ == '__main__':
    unittest.main()
