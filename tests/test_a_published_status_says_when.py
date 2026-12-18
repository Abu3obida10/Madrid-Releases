"""`ok: true` without a time is worse than `ok: false`: it reassures without saying when.

Owner 2026-12-18 (parent 11:25 Cairo): «عدّاد بيقول ok:true · published من غير وقت = بيقول «منشور» ومش بيقول إمتى —
وده أسوأ من ok:false لأنه بيطمن. الكاتب لازم يكتبهم، والحارس يرفض حالة ok:true من غير last_success_utc.»

Measured on main the same minute: health/match_scorers_status.json carries
  last_attempt_utc 2026-12-18T09:18:35.633462Z · last_success_utc 2026-12-18T09:18:35.633490Z · ok true
so the writer does write them, and this guard is what keeps a future writer from dropping them silently.
"""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATUS = os.path.join(ROOT, 'health', 'match_scorers_status.json')


class APublishedStatusSaysWhen(unittest.TestCase):
    def check(self, body):
        import tempfile
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'status.json')
        json.dump(body, open(p, 'w', encoding='utf-8'))
        return subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_a_status_that_says_ok_says_when.py'),
                               '--status', p], capture_output=True, text=True)

    def test_the_committed_status_passes(self):
        if not os.path.exists(STATUS):
            self.skipTest('no status file in this tree')
        done = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_a_status_that_says_ok_says_when.py')],
                              capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_ok_without_a_success_time_is_refused(self):
        done = self.check({'ok': True, 'reason': 'published', 'last_attempt_utc': '2026-12-18T09:18:35Z'})
        self.assertEqual(1, done.returncode)
        self.assertIn('last_success_utc', done.stdout)

    def test_ok_with_a_success_time_passes(self):
        done = self.check({'ok': True, 'reason': 'published',
                           'last_attempt_utc': '2026-12-18T09:18:35Z', 'last_success_utc': '2026-12-18T09:18:35Z'})
        self.assertEqual(0, done.returncode, done.stdout)

    def test_a_failure_without_a_success_time_is_fine(self):
        done = self.check({'ok': False, 'reason': 'the page answered 503', 'last_attempt_utc': '2026-12-18T09:18:35Z'})
        self.assertEqual(0, done.returncode, done.stdout)


if __name__ == '__main__':
    unittest.main()
