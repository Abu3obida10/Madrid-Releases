"""The builder is run as a file, not only imported: a name that no file defines passes every unit test.

Parent 2026-12-11 06:46: "ضيف واحد زى ده لكل سكريبت بيقرا ملف ويطلع ملف عندك فى الشغل: مدخل صغير، exit 0، ومخرج
فيه الحقل اللى بيهم. مش تيست للدالة — تيست للملف."

Why it was needed: commit 55557fcbb added `table_full` and `team_rating` to HAS_FIELDS and not to `field_reads`, so
`build_match_details_feed.py` raised KeyError on the first row that reached its coverage loop. Every unit test in
this tree stayed green - they import the functions they test - while the details lane was dead from 03:29Z, and the
run looked green because the push is wrapped in `|| echo`.

The test builds a root small enough to read (MR_ROOT), runs the script the way the workflow runs it, and asks for
its exit code. It reaches the coverage loop because the fixture carries a previous document, which is what the
index reads a row against.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'build_match_details_feed.py')
KEY = '2026-12-05|18:00|ys:1|ys:2'


def write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)


class TheBuilderRunsToTheEndOnASmallRoot(unittest.TestCase):
    def test_a_one_fixture_root_builds_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as root:
            write(os.path.join(root, 'match_center.json'), {
                'updated_at': '2026-12-11T00:00:00Z',
                'matches': [{'match_key': KEY, 'date': '2026-12-05', 'kickoff_utc': '2026-12-05T18:00:00Z',
                             'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
                             'home_team_id': 'ys:1', 'away_team_id': 'ys:2', 'status': 'finished',
                             # 2026-12-11 (`bb62188e`): the builder now drops a score the centre cannot back, so a
                             # fixture row that carries one has to say it is sourced - otherwise the row loses the
                             # score it published last build and is stopped for it.
                             'score': {'home': 2, 'away': 1}, 'score_source_state': 'sourced',
                             'state': 'finished', 'followed': True,
                             'follow_reason': 'test'}]})
            # 2026-12-11: the previous document used to carry `venue` and `teams` blocks, and the stop-loss refused
            # the row for losing them: this build has no source page in the fixture, so it cannot restate a value the
            # last build published. That refusal is correct, and it is what kept this test red - a known-red test is
            # a test that has stopped working, which is how a NameError that made the builder dead on every run sat
            # behind it for two and a half hours. The fixture now carries what the build can carry: a score it can
            # restate and the row's own state. The guard prints the field names now, so the next row it refuses will
            # say which field rather than leaving it to be worked out.
            write(os.path.join(root, 'match_details', '2026_12_05_18_00_ys_1_ys_2.json'), {
                'match_key': KEY, 'status': 'finished', 'written_at': '2026-12-04T00:00:00Z',
                'absent': {}, 'score': {'home': 2, 'away': 1}})
            write(os.path.join(root, 'match_details', 'index.json'), {
                'generated_at': '2026-12-04T00:00:00Z',
                'matches': {KEY: {'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي',
                                  'away_ar': 'الزمالك', 'kickoff_utc': '2026-12-05T18:00:00Z',
                                  'status': 'finished'}}})
            env = dict(os.environ, MR_ROOT=root)
            proc = subprocess.run([sys.executable, SCRIPT, '--only-match', KEY], cwd=root, env=env,
                                  capture_output=True, text=True, timeout=110)
            self.assertEqual(proc.returncode, 0, (proc.stdout or '')[-3000:] + (proc.stderr or '')[-3000:])
            self.assertIn('coverage', (proc.stdout or '') + (proc.stderr or ''))
