"""The worker meta is generated from the payload, and the committed one is what the generator produces.

Owner 2026-12-13 (parent): the meta said `build 2026-12-13T02:12Z#channel-aging` while the payload carried
`2026-12-13T11:37Z#ml-base-after-__b+cards-merge`. `sha256` and `bytes` were right because a person recomputes
them; `build` was wrong because it was typed. The meta cannot be deleted - the feed gate measures the payload
against it - so the answer is that every field in it is derived from the file.
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import worker_meta_from_payload as meta_of  # noqa: E402


class TheMetaIsWhatThePayloadImplies(unittest.TestCase):
    def setUp(self):
        with open(meta_of.PAYLOAD, 'rb') as handle:
            self.payload = handle.read()
        with open(meta_of.META, encoding='utf-8') as handle:
            self.meta = json.load(handle)

    def test_the_build_tag_in_the_meta_is_the_one_in_the_payload(self):
        tag = meta_of.build_tag(self.payload)
        self.assertTrue(tag, 'the payload carries no BUILD constant')
        self.assertEqual(tag, self.meta.get('build'),
                         'worker/madrid-live.meta.json records build %r and the payload carries %r'
                         % (self.meta.get('build'), tag))

    def test_the_generator_reproduces_the_committed_meta(self):
        rebuilt = meta_of.build_meta(self.payload, self.meta)
        self.assertEqual(meta_of.dumps(self.meta), meta_of.dumps(rebuilt),
                         'the committed meta is not what scripts/worker_meta_from_payload.py produces from the '
                         'committed payload: a field in it was typed, not derived')

    def test_every_module_hash_is_the_payloads(self):
        got = dict(meta_of.parts(self.payload))
        self.assertEqual(sorted(got), sorted(m['name'] for m in self.meta['modules']))
        for module in self.meta['modules']:
            self.assertEqual(got[module['name']], module['sha256'], module['name'])

    def test_the_build_tag_is_read_from_the_payload_and_not_guessed(self):
        # a literal here would fail on the next deploy for the wrong reason: the question is that the tag comes out
        # of the payload bytes and lands in the meta, not that the payload carries one particular tag.
        tag = meta_of.build_tag(self.payload)
        self.assertIsNotNone(tag)
        self.assertEqual(tag, self.meta.get('build'))
        self.assertEqual(tag, meta_of.build_meta(self.payload, self.meta)['build'])

    def test_a_payload_with_no_build_constant_keeps_the_recorded_one(self):
        out = meta_of.build_meta(b'--b\r\nContent-Disposition: form-data; name="worker.js"\r\n\r\nx\r\n--b--\r\n',
                                 {'build': 'recorded'})
        self.assertEqual('recorded', out['build'])


class TheRuleForAPendingPatchIsWrittenDown(unittest.TestCase):
    """The rule lives in worker/README.md: `worker/pending/` may hold patches and nothing else, so a README
    inside it would be a non-patch file that the live-payload test refuses."""

    def test_worker_readme_says_where_a_pending_patch_goes(self):
        path = os.path.join(ROOT, 'worker', 'README.md')
        with open(path, encoding='utf-8') as handle:
            text = handle.read()
        self.assertIn('worker/pending/', text)
        self.assertIn('filename order', text)
        self.assertIn('additions only', text.lower())


if __name__ == '__main__':
    unittest.main()
