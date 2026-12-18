#!/usr/bin/env python3
"""A lost push race is answered by a rebase, not by a full rebuild.

Owner 2026-12-18 (parent 18:51 EET). main moved seven times in seven minutes - live-goals twice, match_details, news,
refresh-stats twice, live-lane - and the centre lane answered every lost race with a full rebuild (~7 minutes each).
It could never outrun that train: the centre stayed at 15:54:33Z for 57 minutes while six fixtures were in play.

A lost race is a race on OTHER lanes' files; this lane's commit carries the files it builds. So the step rebases its
own commit onto the new tip and pushes again, twice, and only rebuilds when the rebase itself is refused. This test
holds the wiring: the rebase branch must sit between the race message and the rebuild line, and it must verify the
bytes it published.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')


class ALostRaceRebasesFirst(unittest.TestCase):
    def setUp(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            self.body = fh.read()

    def test_the_rebase_runs_before_the_rebuild_on_a_race(self):
        race = self.body.index('echo "push raced; rebuilding from the new tip')
        rebase = self.body.index('git rebase -X theirs origin/main')
        rebuild = self.body.index('echo "rebase did not publish this build either; rebuilding from the new tip"')
        self.assertLess(race, rebase)
        self.assertLess(rebase, rebuild)

    def test_the_rebased_push_is_verified_before_it_is_called_a_publish(self):
        rebase = self.body.index('git rebase -X theirs origin/main')
        after = self.body[rebase:rebase + 1600]
        self.assertIn('push_verify.py', after,
                      'a rebased push that carries nothing must not be read as a publish')

    def test_the_rebuild_is_still_there_as_the_last_resort(self):
        self.assertIn('rebase did not publish this build either; rebuilding from the new tip', self.body)


if __name__ == '__main__':
    unittest.main()
