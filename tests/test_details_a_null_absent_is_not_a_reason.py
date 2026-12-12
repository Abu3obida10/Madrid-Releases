#!/usr/bin/env python3
"""A key that holds null is not a written reason, and the build must not read it as one.

Measured on the published tree at 2026-12-12T12:26:50Z: 203 documents carried `absent.referee: null` beside a
referee block whose only Latin name came off a banned host (`provenance.name_latin.source_url ==
'not_permitted_source'`, `name_ar_absent: 'not_published'`). Both passes that write a reason asked whether the key
existed - `if 'referee' in absent` and `or field in absent` - so a key holding null answered yes and neither pass
wrote anything. `coverage_lost` asks the opposite question, whether the entry is truthy, counted all 203 as a silent
loss, and refused the write: the deep dataset has not published since 12:26:50Z.

So the question here is the one `coverage_lost` asks: is a reason written, not whether a key exists.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def a_referee_from_a_banned_host():
    """The exact block the published tree carries on the 203 rows, field for field."""
    return {
        'name_latin': 'Federico La Penna',
        'country': 'Italy',
        'name_ar_absent': 'not_published',
        'provenance': {
            'name_latin': {
                'source': 'FotMob match page',
                'source_url': 'not_permitted_source',
                'value_source_banned_host': 'www.fotmob.com',
            },
        },
    }


class ANullAbsentIsNotAReason(unittest.TestCase):
    def test_a_null_referee_reason_is_written_over(self):
        doc = {'match_key': '2026-11-29|11:30|ys:8600|ys:8535',
               'referee': a_referee_from_a_banned_host(),
               'absent': {'referee': None},
               'coverage': {'referee': {'state': 'present', 'sources': ['fotmob'], 'not_read': []}}}
        self.assertFalse(feed._referee_name_is_publishable(doc['referee']),
                         'the block is the one the 203 rows carry: a Latin name off a banned host')
        named = feed.say_why_a_referee_block_is_missing(doc)
        self.assertEqual(named, 1, 'a null reason must be replaced by a written one')
        self.assertTrue(str(doc['absent'].get('referee') or '').strip(),
                        'absent.referee must hold a sentence, not null')
        self.assertNotEqual((doc.get('coverage') or {}).get('referee', {}).get('state'), 'present',
                            'the coverage state must agree with the reason beside it')

    def test_a_written_referee_reason_is_left_alone(self):
        doc = {'match_key': '2026-11-29|11:30|ys:8600|ys:8535',
               'referee': a_referee_from_a_banned_host(),
               'absent': {'referee': 'source_read_none_named_one: both pages were read and neither named a referee'},
               'coverage': {'referee': {'state': 'checked_absent', 'sources': ['fotmob'], 'not_read': []}}}
        self.assertEqual(feed.say_why_a_referee_block_is_missing(doc), 0)
        self.assertEqual(doc['absent']['referee'],
                         'source_read_none_named_one: both pages were read and neither named a referee')

    def test_a_null_block_reason_is_written_over(self):
        doc = {'match_key': '2026-11-29|11:30|ys:8600|ys:8535', 'absent': {}, 'coverage': {}}
        for field in feed.HAS_FIELDS:
            doc[field] = None
            doc['absent'][field] = None
        named = feed.say_why_a_block_is_missing(doc)
        self.assertGreater(named, 0, 'a null entry must not stop the pass from writing a reason')
        for field in feed.HAS_FIELDS:
            self.assertTrue(str(doc['absent'].get(field) or '').strip(),
                            '%s still carries null as its reason' % field)

    def test_the_guard_reads_the_same_question(self):
        """The end-to-end shape: a row that loses its referee with a null reason is a silent loss, one with a
        written reason is not. This is the assertion the refusal was built on."""
        prev = {'matches': {'k': {'has': {'referee': True}}},
                'coverage_counts': {'referee': {'present': 1, 'checked_absent': 0}}}
        silent = {'matches': {'k': {'has': {'referee': False}, 'absent': {'referee': None}}},
                  'coverage_counts': {'referee': {'present': 0, 'checked_absent': 0}}}
        said = {'matches': {'k': {'has': {'referee': False},
                                  'absent': {'referee': 'source_read_none_named_one: neither page named one'}}},
                'coverage_counts': {'referee': {'present': 0, 'checked_absent': 1}}}
        self.assertEqual(feed.coverage_lost(prev, silent)['referee']['rows_lost'], 1)
        self.assertEqual(feed.coverage_lost(prev, said), {})


if __name__ == '__main__':
    unittest.main()
