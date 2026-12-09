"""main() must write the file it exists to write.

Owner 2026-12-10 (parent 00:15): a commit added a module-level constant and a new function at column 0
inside main()'s body. That closed main() early: every line after it - the id join, the save_feed call,
STATS_DONE - became the dead tail of the new function, so the lane kept reading sources, printed its
read counters, and exited 0 without ever writing match_stats.json. The published file froze at the
minute before that commit and the app's stats screen served the frozen rows.

Exit 0 is not evidence that a writer wrote. A run has to reach the line that saves the file, and the
file has to come back with a read time from this run. Both checks below fail on that code.
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'build_match_stats.py')
ROOT_FILES = ('match_live.json', 'match_center.json', 'match_channels.json', 'match_stats.json')


def _functions(tree):
    return {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def _load(path):
    if not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def _called_names(node):
    return {c.func.id for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}


class MainOwnsTheSave(unittest.TestCase):
    def test_the_save_call_is_in_mains_own_body(self):
        with open(SCRIPT, encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
        fns = _functions(tree)
        self.assertIn('main', fns)
        self.assertIn('save_feed', _called_names(fns['main']),
                      'main() no longer reaches save_feed: the file it exists to write is written by '
                      'something main never calls')
        # and the helper that used to swallow it does not write the feed itself
        if 'rekey_to_centre_by_ids' in fns:
            self.assertNotIn('save_feed', _called_names(fns['rekey_to_centre_by_ids']),
                             'rekey_to_centre_by_ids writes the feed: the save belongs to main()')


class ARunReachesTheWrite(unittest.TestCase):
    def test_a_run_saves_the_file_and_dates_the_read(self):
        """Run the builder for real on a copy of the tree, with every fetch budget at zero (no network)."""
        tmp = tempfile.mkdtemp(prefix='bms-main-')
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copytree(os.path.join(ROOT, 'scripts'), os.path.join(tmp, 'scripts'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        for name in ROOT_FILES:
            src = os.path.join(ROOT, name)
            if os.path.isfile(src):
                shutil.copy(src, os.path.join(tmp, name))
        if os.path.isdir(os.path.join(ROOT, 'data')):
            shutil.copytree(os.path.join(ROOT, 'data'), os.path.join(tmp, 'data'))
        out_path = os.path.join(tmp, 'match_stats.json')
        before = _load(out_path)

        env = dict(os.environ)
        env.update({'N_STATS': '0', 'N_STATS_FINISHED': '0', 'N_STATS_NO_STATS_RETRIES': '0',
                    'STATS_SPACING': '0'})
        run = subprocess.run([sys.executable, os.path.join(tmp, 'scripts', 'build_match_stats.py')],
                             cwd=tmp, env=env, capture_output=True, text=True, timeout=600)

        self.assertEqual(run.returncode, 0, run.stderr[-2000:])
        self.assertIn('STATS_DONE', run.stdout,
                      'main() exited 0 without reaching the save:\n' + run.stdout[-2000:])
        after = _load(out_path)
        self.assertTrue(after.get('last_read_at'),
                        'the run printed STATS_DONE but the file carries no read time')
        self.assertNotEqual(before.get('last_read_at'), after.get('last_read_at'),
                            'the file still carries the read time it arrived with')


if __name__ == '__main__':
    unittest.main()
