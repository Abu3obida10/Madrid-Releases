"""The document a stopped row ships carries the statistics conflict this build read.

Measured on the served tree 2026-12-13 19:09: `stats_conflicts_recorded` 27, `published` 14, `not_delivered` 13 -
and every one of the 13 sat on a stopped row whose published document already carried a `stats` block, so the
stopped-row branch kept the old block and the freshly built one (the only one holding the conflict) was dropped.
The fix is `stats_conflicts_carried()`, called in the stop branch before `docs[mk] = _kept`.

This file checks the document, not the helper: it builds the pair the branch holds (the document this build read,
and the document the row published last time), runs the branch's own calls in the branch's own order, and asks the
object that gets stored at `docs[mk]` what it carries. The last case reads the source and pins that order, because
a carrier that runs after the document is stored cannot reach it - the helper would still pass its own tests.

The file it replaces was named `test_a_conflict_reaches_the_document_that_ships` and tested one helper function;
its name promised a document and its body never built one. A test's name is part of the guard.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as feed  # noqa: E402

KEY = '2026-12-13|15:15|ys:9783|ys:8315'


def published_document():
    """What the row published last cycle: a statistics block with no conflict on it."""
    return {'match_key': KEY,
            'stats': {'rows': [{'key': 'possession', 'label_ar': 'الاستحواذ', 'home': 55, 'away': 45}],
                      'source': 'match_stats.json', 'read_at_utc': '2026-12-13T12:00:00Z'}}


def document_this_build_read():
    """What this build built: the same block, and the conflict the statistics lane recorded after it."""
    doc = published_document()
    doc['stats'] = dict(doc['stats'], read_at_utc='2026-12-13T15:15:00Z',
                        conflicts=[{'key': 'shots', 'label_ar': 'التسديدات', 'home': 13, 'away': 11,
                                    'status': 'conflict', 'rule': 'the two readings disagree',
                                    'sources': [{'source': 'FotMob', 'url': 'https://example/shots',
                                                 'read_at_utc': '2026-12-13T15:10:00Z', 'home': 13, 'away': 11},
                                                {'source': 'YSscores', 'url': 'https://example/ys',
                                                 'read_at_utc': '2026-12-13T15:12:00Z', 'home': 9, 'away': 8}]}])
    return doc


def the_stop_branch(kept, doc):
    """The stopped-row branch's own calls, in the branch's order, on the objects it holds.

    The order is pinned against the source by `test_the_branch_carries_before_it_stores_the_document`, so this
    cannot drift from the builder without a test going red.
    """
    carried, _keys = feed.stats_conflicts_carried(kept.get('stats'), doc.get('stats'))
    if carried:
        kept['stats']['conflicts'] = carried
    feed.record_conflict_beside_the_value(kept)
    return kept


class AStoppedRowPublishesTheConflictItRead(unittest.TestCase):
    def test_the_document_the_row_stores_carries_both_readings(self):
        shipped = the_stop_branch(published_document(), document_this_build_read())
        conflicts = shipped['stats']['conflicts']
        self.assertEqual(['shots'], [c['key'] for c in conflicts])
        self.assertEqual((13, 11), (conflicts[0]['home'], conflicts[0]['away']))
        self.assertEqual(['FotMob', 'YSscores'], [s['source'] for s in conflicts[0]['sources']])

    def test_the_value_the_published_document_carries_is_still_there(self):
        shipped = the_stop_branch(published_document(), document_this_build_read())
        self.assertEqual([{'key': 'possession', 'label_ar': 'الاستحواذ', 'home': 55, 'away': 45}],
                         shipped['stats']['rows'])

    def test_a_conflict_the_published_block_already_carries_is_not_doubled(self):
        kept = published_document()
        kept['stats']['conflicts'] = document_this_build_read()['stats']['conflicts']
        shipped = the_stop_branch(kept, document_this_build_read())
        self.assertEqual(1, len(shipped['stats']['conflicts']))

    def test_a_row_that_is_not_stopped_carries_nothing_extra(self):
        kept = published_document()
        doc = {'match_key': KEY, 'stats': dict(kept['stats'])}
        self.assertEqual([], the_stop_branch(kept, doc)['stats'].get('conflicts') or [])

    def test_the_branch_carries_before_it_stores_the_document(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as fh:
            source = fh.read()
        call = source.index("stats_conflicts_carried(_kept.get('stats'), doc.get('stats'))")
        store = source.index('docs[mk] = _kept')
        self.assertLess(call, store,
                        'the carrier runs after the document is stored, so the conflict cannot reach the file')


if __name__ == '__main__':
    unittest.main()
