"""refresh-channels-30 queues behind a running cycle instead of cancelling it.

Owner 2026-12-09 (parent 12:09): the lane needs ~26 minutes and is entered every ~25, so with cancel-in-progress true
every run was cancelled before its push and match_channels.json stood for over an hour.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Concurrency(unittest.TestCase):
    def test_the_group_does_not_cancel_a_running_cycle(self):
        with open(os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml'), encoding='utf-8') as fh:
            text = fh.read()
        block = text.split('\nconcurrency:')[1].split('\npermissions:')[0]
        # 2026-12-19 (parent 10:25 EET): the group was renamed to `refresh-channels-feed` when this lane got its own
        # group; the guard is about QUEUEING, not about the group's name, so it follows the workflow.
        self.assertIn('group: refresh-channels-feed', block)
        live = [ln.strip() for ln in block.splitlines() if re.match(r'\s*cancel-in-progress:', ln)]
        self.assertEqual(live, ['cancel-in-progress: false'])

    def test_the_job_has_its_own_timeout_so_a_stuck_run_cannot_hold_the_group(self):
        with open(os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml'), encoding='utf-8') as fh:
            text = fh.read()
        self.assertRegex(text, r'timeout-minutes:\s*\d+')


if __name__ == '__main__':
    unittest.main()
