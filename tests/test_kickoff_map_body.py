"""The publish gate's "is this the same map?" question, and the retry that used to skip it.

Owner 2026-12-09 (parent): the publish step in .github/workflows/kickoff-map.yml asked that question once,
before its push-race retry, and the retry then committed whatever it had built. At 02:21:50Z the retry
rebuilt on the base that had just landed, produced a body byte-identical to it with a fresh stamp, and
committed it; feed-gate's stamp audit failed at step 4 and step 5 "Validate the served feeds" was skipped,
so the served feeds were never validated on that tree. Six of the 40 kickoff_map commits in the window were
that shape, and eight of the 42 commits since 20:00Z published fewer rows than the commit before them
because the retry also rebuilt with MAP_WINDOW_DAYS defaulting to 4 instead of 8.

These tests pin the answer and the two places that must ask it. They do not touch the audit: the audit is
right, the publisher was wrong.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import kickoff_map_body as K  # noqa: E402

WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'kickoff-map.yml')


def doc(rows, stamp='2026-12-09T02:11:52Z'):
    return {'schema': 'kickoff-map/1', 'rows': rows, 'generated_at': stamp, 'updated_at': stamp,
            'matches': [{'home': 'a', 'away': 'b', 'kickoff_utc': '2026-12-09T10:00:00Z'}]}


class BodyComparison(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, payload):
        p = os.path.join(self.tmp, name)
        with open(p, 'w', encoding='utf-8') as f:
            if isinstance(payload, str):
                f.write(payload)
            else:
                json.dump(payload, f)
        return p

    def test_a_moved_stamp_with_the_same_body_is_not_a_change(self):
        new = self.write('new.json', doc(183, '2026-12-09T02:21:47Z'))
        old = self.write('old.json', doc(183, '2026-12-09T02:11:52Z'))
        self.assertEqual(K.main(['--new', new, '--old', old]), 0)

    def test_a_changed_body_is_a_change_even_when_the_stamp_did_not_move(self):
        new = self.write('new.json', doc(183))
        old = self.write('old.json', doc(276))
        self.assertEqual(K.main(['--new', new, '--old', old]), 1)

    def test_only_the_top_level_markers_are_stripped(self):
        # a stamp inside a row is content, not a marker: stripping it would hide a real change
        new_doc = doc(183)
        new_doc['matches'][0]['kickoff_utc'] = '2026-12-09T11:00:00Z'
        new = self.write('new.json', new_doc)
        old = self.write('old.json', doc(183))
        self.assertEqual(K.main(['--new', new, '--old', old]), 1)

    def test_no_map_on_the_base_is_everything_to_publish(self):
        new = self.write('new.json', doc(183))
        missing = os.path.join(self.tmp, 'nope.json')
        verdict, line = K.same(new, missing)
        self.assertIs(verdict, False)
        self.assertIn('no map on the base', line)

    def test_a_base_that_does_not_parse_cannot_be_called_unchanged(self):
        new = self.write('new.json', doc(183))
        old = self.write('old.json', '{"rows": 183,')
        verdict, line = K.same(new, old)
        self.assertIs(verdict, False)
        self.assertIn('does not parse', line)

    def test_a_build_that_could_not_be_read_is_not_a_verdict(self):
        old = self.write('old.json', doc(183))
        missing = os.path.join(self.tmp, 'nope.json')
        self.assertEqual(K.main(['--new', missing, '--old', old]), 2)


class TheLaneAsksTheQuestion(unittest.TestCase):
    """The comparison is only worth having if every build that can commit runs it."""

    @classmethod
    def setUpClass(cls):
        with open(WORKFLOW, encoding='utf-8') as f:
            cls.text = f.read()

    def test_the_guard_step_and_the_retry_both_call_it(self):
        self.assertGreaterEqual(self.text.count('scripts/kickoff_map_body.py'), 2,
                                'the guard step and the push-race retry must both ask the same question')

    def test_the_retry_asks_before_it_stages_anything(self):
        publish = self.text.split('- name: Publish', 1)[1]
        self.assertLess(publish.index('scripts/kickoff_map_body.py'),
                        publish.index('cp pipeline/out/kickoff_map.json kickoff_map.json'),
                        'a retry that produces the map the base already has must not stage it')

    def test_the_window_is_defined_once_for_both_builds(self):
        definitions = re.findall(r'^\s*MAP_WINDOW_DAYS\s*:', self.text, re.M)
        self.assertEqual(len(definitions), 1,
                         'a second definition is how the retry came to rebuild a 4-day window')
        self.assertNotIn('MAP_WINDOW_START_OFFSET=0 python3 cycle_all.py', self.text,
                         'the retry must inherit the job env, not set one of the two values inline')


if __name__ == '__main__':
    unittest.main()
