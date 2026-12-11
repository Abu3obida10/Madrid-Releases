"""The crest lane copies files that exist, and the builder takes its directory as a parameter.

Owner 2026-12-12 (parent): `refresh-team-crests.yml` opened with `mkdir -p /downloads` and the runner answered
`mkdir: Permission denied` - exit 1 on both runs the lane has had (2026-12-10 04:14Z and 2026-12-11 04:09Z), so
team_crests.json was never rebuilt by it. Behind that failure sat a second one: the same step copied
`ys_lineups.json` out of the tree, and the repo deleted that file in 64ec09c98, so the `cp` would have failed under
`set -e` the moment the mkdir worked.

Two guards, because the two failures need two different answers: a lane may only copy files the tree carries, and a
builder that the CI lane runs may not hard-code the publishing box's `/downloads`.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANE = os.path.join(ROOT, '.github', 'workflows', 'refresh-team-crests.yml')
BUILDER = os.path.join(ROOT, 'scripts', 'build_crests.py')


def lane_text():
    return open(LANE, encoding='utf-8').read()


class TheCrestLane(unittest.TestCase):

    def test_every_file_it_copies_out_of_the_tree_exists(self):
        sources = []
        for m in re.finditer(r'^\s*cp\s+([^\n|;]+?)\s+"\$DL/"\s*$', lane_text(), re.M):
            sources.extend(m.group(1).split())
        self.assertTrue(sources, 'the lane copy line was not found, so this test judged nothing')
        for name in sources:
            self.assertTrue(os.path.exists(os.path.join(ROOT, name)),
                            'the lane copies %s and the tree does not carry it' % name)

    def test_it_writes_where_a_runner_can_write(self):
        text = lane_text()
        live = [line for line in text.splitlines() if not line.lstrip().startswith('#')]
        self.assertNotIn('mkdir -p /downloads', '\n'.join(live),
                         'a runner cannot create /downloads: that is the publishing box path')
        self.assertIn('CRESTS_DIR', text, 'the builder has to be told which directory to use')

    def test_the_builder_reads_no_hard_coded_downloads_path(self):
        src = open(BUILDER, encoding='utf-8').read()
        hard = [line for line in src.splitlines()
                if "'/downloads/" in line and not line.lstrip().startswith('#')]
        self.assertEqual(hard, [], 'every path goes through DL, so the lane can point it somewhere writable')

    def test_the_dead_ys_lineups_path_is_gone_from_the_builder(self):
        src = open(BUILDER, encoding='utf-8').read()
        reads = [line for line in src.splitlines()
                 if 'ys_lineups.json' in line and 'open(' in line and not line.lstrip().startswith('#')]
        self.assertEqual(reads, [], 'ys_lineups.json left the repo in 64ec09c98: reading it can only raise')


if __name__ == '__main__':
    unittest.main()
