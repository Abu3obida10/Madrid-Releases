"""A team block the index names and the cycle could not read is written down, not dropped in silence.

The map was built with `if b:` and nothing else, so a block that failed to load in a cycle disappeared from the map
and the form loop found no block for that side. Nothing said a page had been named and not read: the hole was silent,
and a silent hole is worse than a named failure. The cycle now writes the blocks it could not read, removes that
record when there are none, and the lane's commit step stages both states.

A row left blank by an unread block also says when it was built. The date goes inside `absent`, not on a key of its
own: a published row is taken from the previous build on the paths that do not rebuild it, `absent` travels with the
row and a new top-level key does not, so the date was lost on exactly the rows that needed it.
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

import build_match_details_feed as B  # noqa: E402

WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-match-details.yml')
INDEX = {'teams': {'10189': {'file': 'team_blocks/10189.json'},
                   '9789': {'file': 'team_blocks/9789.json'}}}
BLOCK = {'form': [{'home': 'A', 'away': 'B', 'result': 'W'}]}
STAMP = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')


class ABlockThatCouldNotBeReadIsNamed(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def read(self, path):
        return BLOCK if path.endswith('10189.json') else None

    def test_the_block_that_could_not_be_read_is_returned(self):
        blocks, unread = B.team_blocks_map(INDEX, self.read)
        self.assertEqual(sorted(blocks), ['10189'])
        self.assertEqual([u['team_id'] for u in unread], ['9789'])
        self.assertEqual(unread[0]['file'], 'team_blocks/9789.json')
        self.assertTrue(unread[0]['why'])

    def test_a_cycle_that_read_everything_records_nothing(self):
        blocks, unread = B.team_blocks_map(INDEX, lambda p: BLOCK)
        self.assertEqual((len(blocks), unread), (2, []))

    def test_the_record_is_written_and_removed(self):
        path = os.path.join(self.dir, 'team_blocks_unread.json')
        self.assertEqual(B.write_team_blocks_unread([{'team_id': '9789', 'file': 'f', 'why': 'w'}], path), 1)
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        self.assertEqual((doc['count'], doc['blocks'][0]['team_id']), (1, '9789'))
        self.assertRegex(doc.get('written_at') or '', STAMP)
        self.assertEqual(B.write_team_blocks_unread([], path), 0)
        self.assertFalse(os.path.exists(path), 'a record left behind reads as a failure that is still happening')

    def test_the_blank_side_says_the_page_was_named_and_not_read(self):
        doc = {'form': {'away': {'last5': []}}, 'absent': {}}
        B.record_form_absence(doc, '10189', '9789', {'9789': BLOCK}, ['10189'],
                              row_built_at='2026-12-10T06:33:46Z')
        self.assertEqual(doc['absent']['form.home'], 'team_page_unread_this_cycle')
        self.assertEqual(doc['absent']['form.home_block'], '10189')
        self.assertEqual(doc['absent']['form.home_built_at'], '2026-12-10T06:33:46Z')

    def test_the_date_is_inside_absent_and_not_on_a_key_of_its_own(self):
        """`absent` is the map that travels with a row; a top-level key does not, and the date was lost with it."""
        doc = {'form': {'away': {'last5': []}}, 'absent': {}}
        B.record_form_absence(doc, '10189', '9789', {'9789': BLOCK}, ['10189'],
                              row_built_at='2026-12-10T06:33:46Z')
        self.assertNotIn('form_rebuild', doc)
        self.assertTrue(all(isinstance(v, str) for v in doc['absent'].values()),
                        'a reader of absent reads strings; a dict here breaks every consumer of the map')

    def test_the_last_pass_before_the_write_keeps_the_date(self):
        doc = {'form': {'away': {'last5': [{'opponent': 'x'}]}}, 'absent': {}}
        B.record_form_absence(doc, '10189', '9789', {'9789': BLOCK}, ['10189'],
                              row_built_at='2026-12-10T06:33:46Z')
        B.apply_form_absence(doc)
        self.assertEqual(doc['absent']['form.home_built_at'], '2026-12-10T06:33:46Z',
                         'the pass that runs last must not drop the date it exists to publish')

    def test_a_side_blank_for_another_reason_records_no_date(self):
        doc = {'form': {'away': {'last5': []}}, 'absent': {}}
        B.record_form_absence(doc, '10189', '9789', {'9789': BLOCK})
        self.assertEqual(doc['absent'], {'form.home': 'no_team_page'})

    def test_the_lane_commits_the_record_and_its_removal(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            text = fh.read()
        self.assertTrue([l for l in text.splitlines()
                         if 'git add' in l and 'data/team_blocks_unread.json' in l],
                        'the record is written and never committed')
        self.assertTrue([l for l in text.splitlines()
                         if 'git rm' in l and 'data/team_blocks_unread.json' in l],
                        'the removal has to be staged too, or a cleared record stays on main forever')
        self.assertTrue([l for l in text.splitlines()
                         if l.strip().startswith('if [ -f data/team_blocks_unread.json ]')],
                        'a bare add of a file the cycle did not write fails the commit step')


if __name__ == '__main__':
    unittest.main()
