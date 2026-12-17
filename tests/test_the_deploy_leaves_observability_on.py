"""The deploy turns observability on itself, and reads it back.

Owner 2026-12-17 (parent 09:46 Cairo): the 07:37Z deploy left Workers Observability Disabled with 0 Success and 0
Errors, after it had been on since 05:40Z with 419 events in the first hour. A setting a person has to switch back on
after every deploy is a setting that will be off when it is needed. This test holds the step in the deploy script and
the read-back that proves it took.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(HERE, 'scripts', 'deploy_worker.sh')


class TheDeployLeavesObservabilityOn(unittest.TestCase):
    def setUp(self):
        with open(SCRIPT, encoding='utf-8') as f:
            self.text = f.read()

    def test_the_script_turns_observability_on(self):
        self.assertRegex(self.text, r'PATCH[^\n]*script-settings',
                         'the deploy script must PATCH the script settings')
        self.assertIn('"observability"', self.text)
        self.assertIn('"enabled":true', self.text)

    def test_the_script_reads_the_setting_back_and_fails_when_it_is_off(self):
        self.assertRegex(self.text, r'GET|curl -sS "\$API/script-settings"',
                         'the deploy must read the setting back, not trust the PATCH')
        self.assertIn("if not obs.get('enabled')", self.text)
        self.assertIn('observability is OFF after the deploy', self.text)

    def test_the_deploy_refuses_a_payload_that_is_not_multipart(self):
        self.assertIn('not a multipart boundary', self.text)

    def test_the_stamp_is_written_before_the_bytes_are_sent(self):
        """The BUILD goes into the payload before the PUT, so the served body and the committed body are one file."""
        self.assertIn('stamp_worker_build.py', self.text)
        self.assertIn('worker_meta_from_payload.py', self.text)
        self.assertLess(self.text.index('stamp_worker_build.py'), self.text.index('curl -sS -X PUT'),
                        'the stamp must run before the PUT, not after it')
