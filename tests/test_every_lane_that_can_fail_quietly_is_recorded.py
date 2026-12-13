"""A lane that can skip its own build has to leave a record of having run.

Owner 2026-12-13 (parent 20:46Z): refresh-lineups reported success every few minutes while the file it owns had not
been written for 21 hours, and nothing anywhere recorded that. `lane-run-log` exists exactly for that - it runs after
a lane finishes, from outside the lane, and writes what the run did - but refresh-lineups was not on its list.

This test pins the wiring and the reason: the lanes whose quiet runs matter are named there, and a lane added to one
of these tests' expectations has to be named in the workflow.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, '.github', 'workflows', 'lane-run-log.yml')

# the lanes whose success can hide a stopped output; each one writes a file an app reads
MUST_BE_RECORDED = ('refresh-channels-30', 'match-channels-file', 'refresh-lineups')


class EveryQuietLaneIsRecorded(unittest.TestCase):
    def test_the_watch_list_names_every_lane(self):
        src = open(WF, encoding='utf8').read()
        m = re.search(r'workflows:\s*\[([^\]]*)\]', src)
        self.assertIsNotNone(m, 'lane-run-log carries no workflow list')
        named = {x.strip().strip('"\'') for x in m.group(1).split(',')}
        for lane in MUST_BE_RECORDED:
            self.assertIn(lane, named, '%s can fail quietly and lane-run-log does not record it' % lane)

    def test_it_records_from_outside_the_lane(self):
        src = open(WF, encoding='utf8').read()
        self.assertIn('types: [completed]', src)


if __name__ == '__main__':
    unittest.main()
