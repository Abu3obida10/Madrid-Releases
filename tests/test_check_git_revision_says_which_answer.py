"""check_git_revision's three answers: 0 it can name the commit, 1 the build cannot, 3 it could not look.

Owner 2026-12-19 (via parent): the guard returned 1 for everything, so "there is no git checkout to read" and
"there is no BuildConfig.java to read" arrived as "the revision is wrong" - an accusation about the build when
the guard had not looked at it. The line is the same one drawn for the content-age guard, read the other way
round: there the missing file IS the subject, so its absence is a verdict; here the missing file is the
instrument, and without it the guard cannot answer at all.

  (a) the state it exists for    GIT_REVISION = "unknown", or a revision that is not a prefix of HEAD -> 1
  (b) the state it must allow    a BuildConfig that names the checked-out commit -> 0
  (c) its own failure            no git checkout, no BuildConfig.java to read -> 3, never 1
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, 'scripts', 'check_git_revision.py')
BUILDCONFIG = os.path.join('launcher', 'build', 'generated', 'source', 'buildConfig', 'release',
                           'BuildConfig.java')


def run(*args):
    r = subprocess.run([sys.executable, GUARD] + list(args), capture_output=True, text=True, cwd=ROOT)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def a_repo():
    """A throwaway git checkout with one commit, and the path the guard looks in."""
    tree = tempfile.mkdtemp()
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t',
               GIT_COMMITTER_EMAIL='t@t')
    subprocess.run(['git', 'init', '-q', tree], check=True, env=env)
    open(os.path.join(tree, 'a.txt'), 'w').write('x')
    subprocess.run(['git', '-C', tree, 'add', 'a.txt'], check=True, env=env)
    subprocess.run(['git', '-C', tree, 'commit', '-qm', 'one'], check=True, env=env)
    return tree


def short(tree):
    return subprocess.run(['git', '-C', tree, 'rev-parse', '--short=7', 'HEAD'],
                          capture_output=True, text=True).stdout.strip()


def write_buildconfig(tree, rev):
    path = os.path.join(tree, BUILDCONFIG)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('public final class BuildConfig {\n'
                 '  public static final String GIT_REVISION = "%s";\n}\n' % rev)
    return path


class TheThreeAnswers(unittest.TestCase):

    # (b) the state it must allow
    def test_check_git_revision_on_its_own_commit_is_zero(self):
        tree = a_repo()
        path = write_buildconfig(tree, short(tree))
        rc, out = run('--tree', tree, '--buildconfig', path)
        self.assertEqual(0, rc, out)
        self.assertIn('GIT_REVISION=', out)

    # (a) the state it exists for
    def test_check_git_revision_fails_a_build_that_says_unknown(self):
        tree = a_repo()
        path = write_buildconfig(tree, 'unknown')
        rc, out = run('--tree', tree, '--buildconfig', path)
        self.assertEqual(1, rc, out)
        self.assertIn('blocked', out)

    def test_check_git_revision_fails_a_revision_from_another_tree(self):
        tree = a_repo()
        path = write_buildconfig(tree, 'deadbee')
        rc, out = run('--tree', tree, '--buildconfig', path)
        self.assertEqual(1, rc, out)
        self.assertIn('not a prefix', out)

    # (c) its own failure: the instrument is missing, so nothing was measured
    def test_check_git_revision_cannot_read_a_tree_with_no_checkout(self):
        tree = tempfile.mkdtemp()
        rc, out = run('--tree', tree)
        self.assertEqual(3, rc, 'no git checkout answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)

    def test_check_git_revision_cannot_read_a_tree_with_no_buildconfig(self):
        tree = a_repo()
        rc, out = run('--tree', tree)
        self.assertEqual(3, rc, 'no BuildConfig.java answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)


if __name__ == '__main__':
    unittest.main()
