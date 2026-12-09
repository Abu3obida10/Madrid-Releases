"""A lane that fired and failed has to look different from one that fired and proved nothing.

Owner 2026-12-09 (parent 10:13): the resolver step ended with `|| echo "::warning::..."`, so its exit code went to a
run annotation nobody opens. `data/fotmob_id_fixes.json` stayed at its 2026-12-06 stamp through at least two cycles
(07:16Z, 07:49Z) after the step went in, and nothing on disk could say whether the resolver had failed or simply
proved nothing - two cases that mean opposite things about the queue behind it.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, '.github', 'workflows', 'refresh-match-details.yml')
REC = os.path.join(ROOT, 'scripts', 'record_resolver_run.py')


class TheStepKeepsTheExitCode(unittest.TestCase):
    def setUp(self):
        with open(WF, encoding='utf-8') as fh:
            self.text = fh.read()

    def test_the_step_does_not_swallow_the_exit_code(self):
        swallowed = [ln for ln in self.text.splitlines()
                     if 'resolve_fotmob_ids.py' in ln and '::warning::' in ln]
        self.assertEqual(swallowed, [], 'the resolver step still turns its failure into an annotation')

    def test_the_step_hands_the_code_to_the_recorder(self):
        self.assertIn('RESOLVER_RC=$?', self.text)
        self.assertIn('record_resolver_run.py --exit-code "$RESOLVER_RC"', self.text)
        # set +e has to wrap the resolver, or `set -euo pipefail` ends the step at the failure it is recording
        self.assertLess(self.text.index('set +e\n'), self.text.index('RESOLVER_RC=$?'))
        self.assertLess(self.text.index('RESOLVER_RC=$?'), self.text.index('python3 scripts/record_resolver_run.py'))

    def test_the_record_is_committed_and_survives_a_rebase(self):
        self.assertIn('data/resolver_last_run.json', self.text.split('git add data/filgoal_match_pages.json')[-1][:400])
        keep = [ln for ln in self.text.splitlines() if ln.strip().startswith('KEEP=')][0]
        self.assertIn('data/resolver_last_run.json', keep)


class TheRecordSaysHowItEnded(unittest.TestCase):
    def _run(self, code, log_text):
        with tempfile.NamedTemporaryFile('w', suffix='.log', delete=False, encoding='utf-8') as fh:
            fh.write(log_text)
            log = fh.name
        tmp = tempfile.mkdtemp()
        out = os.path.join(tmp, 'resolver_last_run.json')
        src = open(REC, encoding='utf-8').read().replace(
            "OUT = os.path.join(ROOT, 'data', 'resolver_last_run.json')", 'OUT = %r' % out)
        script = os.path.join(tmp, 'rec.py')
        open(script, 'w', encoding='utf-8').write(src)
        proc = subprocess.run([sys.executable, script, '--exit-code', str(code), '--log', log,
                               '--now', '2026-12-09T10:20:00Z'], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.load(open(out, encoding='utf-8'))

    def test_a_failure_keeps_the_code_and_the_last_lines(self):
        doc = self._run(1, 'queued 697\nread 12\nTraceback: 429 too many requests\n')
        self.assertEqual(doc['exit_code'], 1)
        self.assertFalse(doc['ok'])
        self.assertEqual(doc['ran_at'], '2026-12-09T10:20:00Z')
        self.assertEqual(doc['last_run_at'], '2026-12-09T10:20:00Z')
        self.assertIn('Traceback: 429 too many requests', doc['log_tail'][-1])

    def test_a_clean_run_is_recorded_as_one(self):
        doc = self._run(0, 'proved 4 ids\n')
        self.assertEqual(doc['exit_code'], 0)
        self.assertTrue(doc['ok'])

    def test_it_names_the_stamp_the_fixes_file_ended_on(self):
        doc = self._run(0, 'ok\n')
        self.assertIn('fixes_updated_at', doc)
        self.assertIn('fixes_matches', doc)


if __name__ == '__main__':
    unittest.main()
