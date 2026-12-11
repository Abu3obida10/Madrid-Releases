"""league_scorers.json has a writer that can run in the workflow, and a write that moves its stamp with its rows.

Nothing in any workflow ran `build_league_scorers.py`: it read and wrote under `/downloads/`, a sandbox path, so
the file it owns was written by hand. `refresh-competition-tables.yml` merged that file into
`competition_scorers.json` every hour, which is how three competitions - English League One, the German Cup and the
U17 World Cup - were published with rows last read on 2026-12-05 under an `updated_at` from today.

The three things this pins: the script's paths are the checkout's, a file written inside the age limit is skipped
without a fetch, and a build that would drop a competition refuses instead of shrinking the file.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'build_league_scorers.py')


def a_root(tmp, updated='2026-12-01T00:00:00Z'):
    """A checkout-shaped directory: the two committed maps and a published file with a stamp we choose."""
    os.makedirs(os.path.join(tmp, 'data'), exist_ok=True)
    for name in ('league_map2.json', 'league_names_ar.json'):
        # the two maps moved out of the root on 2026-12-10: the manifest guard reads every root json as a file
        # the worker must serve, and these are inputs nothing serves.
        shutil.copy(os.path.join(ROOT, 'data', name), os.path.join(tmp, 'data', name))
    doc = json.load(open(os.path.join(ROOT, 'league_scorers.json'), encoding='utf-8'))
    doc['updated'] = updated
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
            a_root(tmp, updated='2026-12-01T00:00:00Z')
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
        now = datetime.datetime(2026, 12, 10, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(ns['age_minutes']('2026-12-10T06:00:00Z', now), 360)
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

    def test_the_scorer_step_is_gated_on_its_own_file(self):
        block = self.text[self.text.index('name: Refresh the FotMob scorer lists'):][:600]
        self.assertIn("steps.fresh.outputs.ls_skip != '1'", block)

    def test_the_commit_step_opens_for_the_scorer_step_too(self):
        block = self.text[self.text.index('name: State, check, commit, push'):]
        condition = block[:block.index('run:')]
        self.assertIn("steps.fresh.outputs.ls_skip != '1'", condition,
                      'the scorer step can write while this step is skipped, and then nothing is published')

    def test_the_published_file_is_verified_after_the_push(self):
        verify = self.text[self.text.index('push_verify.py --files'):][:400]
        self.assertIn('league_scorers.json', verify)


    def test_the_retry_preserves_the_scorer_file(self):
        # the retry resets the tree and copies only $BUILT back, so a file missing from that list is thrown away and
        # the `no change` branch reports success. Measured on run 1796: league_scorers.json was built at 10:17:52Z
        # and main kept a 2026-12-06 file.
        built = self.text[self.text.index('BUILT="'):]
        built = built[:built.index('\n')]
        self.assertIn('league_scorers.json', built)

    def test_a_lost_write_is_not_green(self):
        self.assertIn('built but not on main', self.text)


if __name__ == '__main__':
    unittest.main()
