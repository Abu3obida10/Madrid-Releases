"""The tables lane staged the whole tree, so state.json rode in its commit and every rebase conflicted on it."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANE = os.path.join(ROOT, '.github', 'workflows', 'refresh-competition-tables.yml')


class TestTheLaneStagesByName(unittest.TestCase):
    def src(self):
        return open(LANE, encoding='utf-8').read()

    def test_the_lane_does_not_stage_the_whole_tree(self):
        commands = [ln.strip() for ln in self.src().splitlines() if ln.strip().startswith('git add')]
        self.assertNotIn('git add -A', commands,
                         'git add -A stages state.json, which more than one lane writes, and the rebase conflicts')

    def test_the_lane_stages_the_files_it_built(self):
        self.assertIn('git add -- $BUILT', self.src())

    def test_state_json_is_not_in_the_built_list(self):
        m = re.search(r'BUILT="([^"]*)"', self.src())
        self.assertTrue(m, 'the BUILT list is gone')
        self.assertNotIn('state.json', m.group(1))

    def test_the_failure_message_names_a_rebase_conflict_not_a_race(self):
        s = self.src()
        self.assertIn('could not publish', s)
        self.assertNotIn('lost five races', s,
                         'the message says race while the failure is a content conflict on state.json')


if __name__ == '__main__':
    unittest.main()
