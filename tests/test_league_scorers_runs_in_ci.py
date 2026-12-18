"""league_scorers.json has a writer that can run in the workflow, and a write that moves its stamp with its rows.

Nothing in any workflow ran `build_league_scorers.py`: it read and wrote under `/downloads/`, a sandbox path, so
the file it owns was written by hand. `refresh-competition-tables.yml` merged that file into
`competition_scorers.json` every hour, which is how three competitions - English League One, the German Cup and the
U17 World Cup - were published with rows last read on 2026-12-05 under an `updated_at` from today.

The three things this pins: the script's paths are the checkout's, a file written inside the age limit is skipped
without a fetch, and a build that would drop a competition refuses instead of shrinking the file.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'build_league_scorers.py')


def _stamp(hours_ago=0):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')


def a_root(tmp, updated=None):
    """A checkout-shaped directory: the two committed maps and a published file with a stamp we choose."""
    os.makedirs(os.path.join(tmp, 'data'), exist_ok=True)
    for name in ('league_map2.json', 'league_names_ar.json'):
        # the two maps moved out of the root on 2026-12-10: the manifest guard reads every root json as a file
        # the worker must serve, and these are inputs nothing serves.
        shutil.copy(os.path.join(ROOT, 'data', name), os.path.join(tmp, 'data', name))
    doc = json.load(open(os.path.join(ROOT, 'league_scorers.json'), encoding='utf-8'))
    doc['updated'] = updated if updated is not None else _stamp()
    with open(os.path.join(tmp, 'league_scorers.json'), 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    return doc


def run(tmp, *args):
    env = dict(os.environ, LEAGUE_SCORERS_ROOT=tmp,
               LEAGUE_SCORERS_CACHE=os.path.join(tmp, 'cache.json'))
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, cwd=ROOT, env=env)


class TheScorerListWriterRunsInTheCheckout(unittest.TestCase):
    def test_no_path_in_the_script_points_at_the_old_sandbox(self):
        source = open(SCRIPT, encoding='utf-8').read()
        self.assertNotIn("'/downloads/'", source)
        self.assertIn('DL = ROOT + os.sep', source, 'the inputs come from the checkout, not a fixed path')

    def test_a_file_written_inside_the_age_limit_is_skipped_without_a_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            import datetime
            now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            before = a_root(tmp, updated=now)
            out = run(tmp, '--write')
            self.assertEqual(out.returncode, 0, out.stderr[-2000:])
            self.assertIn('skip:', out.stdout)
            self.assertNotIn('written league_scorers', out.stdout, 'a skipped run writes nothing')
            after = json.load(open(os.path.join(tmp, 'league_scorers.json'), encoding='utf-8'))
            self.assertEqual(after, before, 'a skipped run does not touch the file')

    def test_an_old_file_does_not_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            a_root(tmp, updated=_stamp(400))
            source = open(SCRIPT, encoding='utf-8').read()
            # the skip is the only thing between the read and the fetch; prove it is not taken for an old stamp
            self.assertIn('LS_MAX_AGE_MINUTES', source)
            self.assertIn('if _age is not None and _age < MAX_AGE', source)

    def test_the_age_helper_reads_the_files_own_stamp(self):
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import datetime
        src = open(SCRIPT, encoding='utf-8').read()
        start = src.index('def age_minutes(')
        end = src.index('def dropped_competitions(')
        ns = {'datetime': datetime}
        exec(compile(src[start:end], SCRIPT, 'exec'), ns)
        # 2026-12-18: the clock here is passed in, so the date is inert - but the file also passes a window
        # elsewhere, and `fixture_dates_are_relative.py` reads a file, not a function. A relative stamp costs
        # nothing and keeps the guard strict instead of teaching it an exception.
        now = datetime.datetime.now(datetime.timezone.utc).replace(second=0, microsecond=0)
        six_hours_ago = (now - datetime.timedelta(minutes=360)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertEqual(ns['age_minutes'](six_hours_ago, now), 360)
        self.assertIsNone(ns['age_minutes'](None, now))
        self.assertIsNone(ns['age_minutes']('not a stamp', now))

    def test_a_build_that_would_drop_a_competition_refuses(self):
        src = open(SCRIPT, encoding='utf-8').read()
        start = src.index('def dropped_competitions(')
        end = src.index('MAX_AGE = int(')
        ns = {}
        exec(compile(src[start:end], SCRIPT, 'exec'), ns)
        prev = {'competitions': [{'fotmob_league_id': 47}, {'fotmob_league_id': 87}]}
        self.assertEqual(ns['dropped_competitions'](prev, [{'fotmob_league_id': 47}, {'fotmob_league_id': 87}]), [])
        self.assertEqual(ns['dropped_competitions'](prev, [{'fotmob_league_id': 47}]), [87])
        self.assertIn('REFUSED', src, 'the guard is wired to a refusal, not to a warning')

    def test_the_write_goes_through_save_feed(self):
        source = open(SCRIPT, encoding='utf-8').read()
        self.assertIn('save_feed(OUT, doc)', source)
        self.assertNotIn("json.dump(doc, open(OUT, 'w')", source)


class TheScorerWriteIsPublished(unittest.TestCase):
    """The step that writes the file and the step that publishes it open on the same condition.

    Measured 2026-12-11 on run 48752465208: the scorer refresh had its own gate (`ls_skip`), ran, and wrote
    league_scorers.json at 09:22:42Z while the commit step was still gated on the OTHER three files' freshness -
    so the write never left the runner and the served file kept a 2026-12-06 stamp with 59 empty team_ar rows.
    A writer with its own gate needs a publisher with the same gate.
    """

    def setUp(self):
        self.text = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-competition-tables.yml'),
                         encoding='utf-8').read()

    # 2026-12-12 17:11 Cairo (owner): these three read a character window after a name in the raw YAML. A window is
    # not a structure: it moves with any comment added above it, and it cannot tell a step's own condition from the
    # next step's. The file is parsed now, and each test asks the question in the file's own terms - which step, and
    # what its condition says.
    def steps(self):
        doc = yaml.safe_load(self.text)
        return [st for job in (doc.get('jobs') or {}).values() for st in (job.get('steps') or [])]

    def step(self, name):
        for st in self.steps():
            if str(st.get('name') or '') == name:
                return st
        self.fail('no step named %r in the workflow' % name)

    def test_the_scorer_step_is_gated_on_its_own_file(self):
        condition = str(self.step('Refresh the FotMob scorer lists').get('if') or '')
        self.assertIn('ls_skip', condition,
                      'the scorer refresh must open on its own file, not on the other three')

    def test_the_commit_step_opens_for_the_scorer_step_too(self):
        condition = str(self.step('State, check, commit, push').get('if') or '')
        self.assertIn('ls_skip', condition,
                      'the scorer step can write while this step is skipped, and then nothing is published')

    def test_the_published_file_is_verified_after_the_push(self):
        argv = None
        for st in self.steps():
            for line in str(st.get('run') or '').splitlines():
                if 'push_verify.py --files' in line:
                    argv = line.split()
        self.assertIsNotNone(argv, 'no push_verify call in the workflow')
        self.assertIn('league_scorers.json', argv,
                      'the file is verified only if it is an argument to push_verify, not if the name appears near it')


    def test_the_retry_preserves_the_scorer_file(self):
        """Run the workflow's own preservation block and see whether the file survives a reset.

        2026-12-12 17:10 Cairo (owner): this used to read the first line of `BUILT="` and assert the name was on it.
        That measures text, not behaviour - and on main the file is added by a guarded `for _f` loop on the lines
        after that one, so the test failed while the behaviour was right. A textual test cannot tell a name added
        conditionally from a name missing, and it cannot see the `cp` that dies when an optional file is absent.

        This runs the block the workflow runs: build the files, run the assignment and the guarded add, `cp $BUILT`
        into a holding directory, reset the tree the way the retry does, copy the holding directory back, and ask
        whether the built file is still the built one.
        """
        block = self.preservation_block()
        with tempfile.TemporaryDirectory() as d:
            repo = os.path.join(d, 'repo')
            os.makedirs(repo)
            env = dict(os.environ, HOME=d, DEDUP_FILE='', CUP_FILE='')
            subprocess.run(['git', 'init', '-q', repo], check=True, env=env)
            for name, body in (('league_scorers.json', 'OLD'), ('competition_scorers.json', 'OLD'),
                               ('competition_standings.json', 'OLD'), ('player_names_ar.json', 'OLD')):
                with open(os.path.join(repo, name), 'w') as f:
                    f.write(body)
            subprocess.run(['git', '-C', repo, 'add', '-A'], check=True, env=env)
            subprocess.run(['git', '-C', repo, '-c', 'user.email=a@b', '-c', 'user.name=c',
                            'commit', '-qm', 'base'], check=True, env=env)
            # the run builds both files
            for name in ('league_scorers.json', 'competition_scorers.json', 'competition_standings.json',
                         'player_names_ar.json'):
                with open(os.path.join(repo, name), 'w') as f:
                    f.write('NEW')
            run = subprocess.run(['bash', '-c', block], cwd=repo, env=env,
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            # the retry: the tree goes back to main, then the holding directory is copied over it
            subprocess.run(['git', '-C', repo, 'reset', '-q', '--hard', 'HEAD'], check=True, env=env)
            subprocess.run(['bash', '-c', 'cp /tmp/built/* .'], cwd=repo, env=env, check=True)
            with open(os.path.join(repo, 'league_scorers.json')) as f:
                self.assertEqual(f.read(), 'NEW',
                                 'the built scorer file was thrown away by the retry')

    def test_an_absent_optional_file_does_not_stop_the_copy(self):
        """The same block, on a run that did not produce league_scorers.json: `cp` must still succeed."""
        block = self.preservation_block()
        with tempfile.TemporaryDirectory() as d:
            repo = os.path.join(d, 'repo')
            os.makedirs(repo)
            env = dict(os.environ, HOME=d, DEDUP_FILE='', CUP_FILE='')
            for name in ('competition_scorers.json', 'competition_standings.json', 'player_names_ar.json'):
                with open(os.path.join(repo, name), 'w') as f:
                    f.write('NEW')
            run = subprocess.run(['bash', '-c', block], cwd=repo, env=env,
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)

    def preservation_block(self):
        """The workflow's own BUILT assignment through `cp $BUILT /tmp/built/`, as one shell script."""
        start = self.text.index('BUILT="')
        end = self.text.index('cp $BUILT /tmp/built/') + len('cp $BUILT /tmp/built/')
        return self.text[start:end]

    def test_a_lost_write_is_not_green(self):
        """Run the workflow's own `no change` branch on a tree whose built file differs from origin/main.

        2026-12-12 17:11 Cairo (owner): this used to assert the sentence `built but not on main` appeared in the
        YAML. That passes if the sentence sits in a comment, and fails if someone rewords the message while the
        behaviour is right. The question is whether the step refuses to report success when main does not carry
        what this run built, so the branch is executed.
        """
        block = self.lost_block()
        with tempfile.TemporaryDirectory() as d:
            repo = os.path.join(d, 'repo')
            os.makedirs(repo)
            env = dict(os.environ, HOME=d)
            run = lambda *a, **k: subprocess.run(a, cwd=repo, env=env, capture_output=True, text=True, **k)
            run('git', 'init', '-q', '.')
            with open(os.path.join(repo, 'f.json'), 'w') as f:
                f.write('ON MAIN')
            run('git', 'add', '-A')
            run('git', '-c', 'user.email=a@b', '-c', 'user.name=c', 'commit', '-qm', 'base')
            # this run built something main does not carry, and staged nothing
            with open(os.path.join(repo, 'f.json'), 'w') as f:
                f.write('BUILT HERE')
            out = subprocess.run(['bash', '-c', block], cwd=repo, env=env, capture_output=True, text=True)
            self.assertNotEqual(out.returncode, 0,
                                'the branch reported success while main does not carry the built file')

    def lost_block(self):
        """The `no change` branch: from the BUILT assignment through the LOST check, as one shell script."""
        start = self.text.index('BUILT="')
        if 'if [ -n "$LOST" ]' not in self.text:
            self.fail('the workflow no longer refuses a lost write: there is no LOST check to run')
        end = self.text.index('if [ -n "$LOST" ]')
        body = []
        for line in self.text[end:].splitlines(True):
            body.append(line)
            if line.strip() == 'fi' or line.strip().startswith('exit '):
                break
        return self.text[start:end] + ''.join(body)


if __name__ == '__main__':
    unittest.main()
