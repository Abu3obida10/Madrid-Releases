"""A file someone else rewrote after this build read it is a rebuild, not a push.

Owner 2026-12-19 (parent 21:21 EET): run #601 was cancelled at 21:33:47Z and its push landed at 21:37:14Z while #603
was running on the same file - cancel-in-progress stops a job that has not started, not a step already working. The
comparison is the blob this build read against the blob origin carries now.
"""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import refuse_to_push_a_file_someone_else_moved as R


def git(d, *a):
    return subprocess.run(['git', '-C', d] + list(a), capture_output=True, text=True)


def repo(tmp):
    d = str(tmp)
    git(d, 'init', '-q', '.')
    git(d, 'config', 'user.email', 't@t')
    git(d, 'config', 'user.name', 't')
    for name in ('a.json', 'b.json'):
        with open(os.path.join(d, name), 'w') as f:
            json.dump({'v': 1}, f)
    git(d, 'add', '.')
    git(d, 'commit', '-q', '-m', 'base')
    return d


def test_a_file_nobody_moved_is_pushed():
    with tempfile.TemporaryDirectory() as tmp:
        d = repo(tmp)
        git(d, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
        with open(os.path.join(d, 'a.json'), 'w') as f:
            json.dump({'v': 2}, f)
        git(d, 'add', '.')
        git(d, 'commit', '-q', '-m', 'mine')
        assert R.main(['--root', d]) == 0


def test_a_file_someone_rewrote_since_the_build_is_a_rebuild():
    with tempfile.TemporaryDirectory() as tmp:
        d = repo(tmp)
        base = git(d, 'rev-parse', 'HEAD').stdout.strip()
        git(d, 'checkout', '-q', '-b', 'mine')
        with open(os.path.join(d, 'a.json'), 'w') as f:
            json.dump({'v': 2}, f)
        git(d, 'add', '.')
        git(d, 'commit', '-q', '-m', 'mine')
        # origin rewrote the same file after that base, on its own branch
        git(d, 'checkout', '-q', '-b', 'theirs', base)
        with open(os.path.join(d, 'a.json'), 'w') as f:
            json.dump({'v': 3}, f)
        git(d, 'commit', '-q', '-am', 'theirs')
        git(d, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
        git(d, 'checkout', '-q', 'mine')
        assert R.main(['--root', d, '--base', base]) == 1


def test_a_file_this_commit_does_not_rewrite_is_not_our_business():
    with tempfile.TemporaryDirectory() as tmp:
        d = repo(tmp)
        base = git(d, 'rev-parse', 'HEAD').stdout.strip()
        with open(os.path.join(d, 'a.json'), 'w') as f:
            json.dump({'v': 2}, f)
        git(d, 'add', '.')
        git(d, 'commit', '-q', '-m', 'mine')
        git(d, 'checkout', '-q', '-b', 'mine')
        with open(os.path.join(d, 'a.json'), 'w') as f:
            json.dump({'v': 2}, f)
        git(d, 'add', '.')
        git(d, 'commit', '-q', '-m', 'mine')
        git(d, 'checkout', '-q', '-b', 'theirs', base)
        with open(os.path.join(d, 'b.json'), 'w') as f:
            json.dump({'v': 3}, f)
        git(d, 'commit', '-q', '-am', 'theirs elsewhere')
        git(d, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
        git(d, 'checkout', '-q', 'mine')
        assert R.main(['--root', d, '--base', base]) == 0
