"""A failed run writes its own health/failures/<run_id>.txt, and does not invent what it did not see.

Owner 2026-12-19 (parent 06:25 EET): health/failures/50442554530.txt was 404 while the newest
file was 50386599318, because the recorder ran outside the run and needed a token.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import write_the_failure_trace as wft  # noqa: E402


class TheTraceNamesTheStepThatFailed(unittest.TestCase):
    def test_the_failing_step_is_named_from_tojson_steps(self):
        steps = {'Unit tests': {'outcome': 'success'}, 'State, check, commit, push': {'outcome': 'failure'}}
        self.assertEqual(wft.failing_steps(steps), [('State, check, commit, push', 'failure')])

    def test_a_cancelled_step_counts_as_failed(self):
        steps = {'Channels': {'outcome': 'cancelled'}}
        self.assertEqual(wft.failing_steps(steps), [('Channels', 'cancelled')])

    def test_the_refusal_line_is_the_literal_line_from_the_log(self):
        log = 'building\npush attempt 5 refused: the file the suite measured is not the file pushed\n'
        self.assertEqual(wft.refusal_line(log),
                         'push attempt 5 refused: the file the suite measured is not the file pushed')

    def test_a_run_with_no_captured_output_says_absent_and_why(self):
        body = wft.trace({'GITHUB_RUN_ID': '1', 'GITHUB_SHA': 'abc', 'GITHUB_WORKFLOW': 'w'},
                         {'Channels': {'outcome': 'failure'}}, '')
        self.assertIn('failed step: Channels (failure)', body)
        self.assertIn('absent: the failing step left no captured output', body)
        self.assertNotIn('refused', body.split('--- the literal refusal line ---')[1])


class TheFileIsWrittenWhereTheLaneKeepsIt(unittest.TestCase):
    def test_main_writes_the_run_id_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {'GITHUB_RUN_ID': '50442554530', 'GITHUB_SHA': 'deadbeef', 'GITHUB_WORKFLOW': 'refresh-channels-30',
                   'STEPS_JSON': '{"Channels": {"outcome": "failure"}}'}
            old = dict(os.environ)
            os.environ.update(env)
            try:
                wft.main(['x', tmp])
            finally:
                os.environ.clear()
                os.environ.update(old)
            path = os.path.join(tmp, '50442554530.txt')
            self.assertTrue(os.path.exists(path))
            with open(path, encoding='utf-8') as handle:
                self.assertIn('failed step: Channels (failure)', handle.read())


if __name__ == '__main__':
    unittest.main()
