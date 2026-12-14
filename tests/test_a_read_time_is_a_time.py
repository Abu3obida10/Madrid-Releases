#!/usr/bin/env python3
"""A condition that trusts a field first checks the field's shape.

2026-12-10: two rows carried an Arabic sentence in `read_at_utc` and `data/channel_fill.json` the same two in
`checked_at`, with the timestamp in `note` - the two fields were swapped. Every condition written as
`if row.get('read_at_utc')` read the sentence as the time the page was read, because a non-empty string is
truthy, and the join that should have replaced it skipped the row because the field looked full. That is how a
sentence outlived every rebuild.

These tests hold the three places a read time enters: the store index, the pair's own evidence, and the row that
already carries the sentence from a previous build. In all three the sentence is kept - it is the finding, and
«منصتان على نفس الماتش بنفس المعلق» is the information that should have been read - and it is kept as a note,
never in the field that promises a moment.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

MK = '2026-12-07|17:30|ys:7881|ys:7943'
NAME = 'فيصل الهندي'
URL = 'https://api.madplay.app/scores/_ys/ar/match/5749779'
SENTENCE = 'منصتان على نفس الماتش بنفس المعلق؛ لا قناة أرضية معلنة'
WHEN = '2026-12-07T03:05:00+02:00'


class TheDoor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.saved = {n: getattr(B, n) for n in ('EVIDENCE_FILE', 'CHANNEL_FILL_FILE', 'YS_LAYER', 'FILGOAL_PAGES')}

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def store(self, rows):
        def w(name, doc):
            p = os.path.join(self.tmp, name)
            with open(p, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False)
            return p
        B.EVIDENCE_FILE = w('evidence.json', {'channels': []})
        B.CHANNEL_FILL_FILE = w('fill.json', {'rows': rows})
        B.YS_LAYER = w('ys.json', {'matches': []})
        B.FILGOAL_PAGES = w('fg.json', {'matches': {}})

    def test_a_sentence_in_checked_at_never_becomes_a_read_time(self):
        self.store([{'match_key': MK, 'commentator_ar': NAME, 'source_url': URL,
                     'checked_at': SENTENCE, 'note': WHEN}])
        idx = B.load_commentator_page_index()
        entry = idx[MK][0]
        self.assertEqual(entry[2], '')          # the field that promises a moment holds none
        self.assertEqual(entry[6], SENTENCE)    # the sentence is kept, as the note it is
        rec = {'match_key': MK, 'commentator_ar': NAME}
        B.settle_commentator_provenance(rec, {}, page_index=idx)
        prov = rec['commentator_provenance']
        self.assertEqual(prov['source_url'], URL)
        self.assertNotIn('read_at_utc', prov)
        self.assertEqual(prov['read_at_note'], SENTENCE)

    def test_a_time_that_is_a_time_is_joined_as_the_read_time(self):
        self.store([{'match_key': MK, 'commentator_ar': NAME, 'source_url': URL, 'checked_at': WHEN}])
        idx = B.load_commentator_page_index()
        rec = {'match_key': MK, 'commentator_ar': NAME}
        B.settle_commentator_provenance(rec, {}, page_index=idx)
        self.assertEqual(rec['commentator_provenance']['read_at_utc'], WHEN)
        self.assertNotIn('read_at_note', rec['commentator_provenance'])

    def test_a_page_whose_moment_is_only_a_note_does_not_read_as_a_change_every_cycle(self):
        self.store([{'match_key': MK, 'commentator_ar': NAME, 'source_url': URL, 'checked_at': SENTENCE}])
        idx = B.load_commentator_page_index()
        rec = {'match_key': MK, 'commentator_ar': NAME}
        B.settle_commentator_provenance(rec, {}, page_index=idx)
        again = json.loads(json.dumps(rec, ensure_ascii=False))
        self.assertEqual(B.settle_commentator_provenance(again, {}, page_index=idx), 0)
        self.assertEqual(again, rec)

    def test_a_row_that_already_carries_the_sentence_is_cleaned_and_the_moment_filled(self):
        self.store([{'match_key': MK, 'commentator_ar': NAME, 'source_url': URL, 'checked_at': WHEN}])
        idx = B.load_commentator_page_index()
        rec = {'match_key': MK, 'commentator_ar': NAME,
               'commentator_provenance': {'source': 'match_channels', 'source_url': URL,
                                          'read_at_utc': SENTENCE,
                                          'read_at_source': 'joined_from_data/channel_fill.json',
                                          'page_joined_from': 'data/channel_fill.json'}}
        B.settle_commentator_provenance(rec, {}, page_index=idx)
        prov = rec['commentator_provenance']
        self.assertEqual(prov['read_at_utc'], WHEN)
        self.assertEqual(prov['read_at_note'], SENTENCE)

    def test_the_channel_lane_witness_keeps_a_sentence_out_of_the_read_time(self):
        w = B.channel_commentator_witness({'source_url': URL, 'checked_at': SENTENCE})
        self.assertEqual(w, {'source_url': URL, 'read_at_note': SENTENCE})


if __name__ == '__main__':
    unittest.main()
