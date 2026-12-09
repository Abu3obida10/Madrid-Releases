"""No cache directory may be tracked: the ignore line is a promise, and this asks git instead of the file.

Owner 2026-12-09: `.resolve_cache/` was missing from `.gitignore`, and one `git add -A` staged 333 cache files
(12.8 MB) into a patch that was about to be handed over. An ignore line over files git already tracks is the same
class of lie as a field that says "handled" over nothing being handled: git keeps tracking them and `git status`
stays quiet about it. So the check is `git ls-files`, not the spelling of the ignore file.

The first run of this test found the lie already in the tree: `.stats_cache/` was in `.gitignore` and 14 files under
it were tracked on main anyway (8.8 MB, swept in by the 3,260-file import bf1d933). Tracking them was not only weight:
`build_match_stats.cached_fetch` compares a cache file's mtime against its TTL, and in a fresh checkout that mtime is
the checkout time, so a page fetched a day earlier could publish as a read of that minute. They are untracked by the
commit this patch belongs to, and the list below is empty, so every cache directory must now be empty of tracked
files outright.
"""
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CACHE_DIRS = ('.resolve_cache/', '.score_cache/', '.fg_cache/', '.club_cache/', '.match_page_cache/',
              '.stats_cache/', '.365_cache/', '.h2h_cache/')

# The 14 `.stats_cache/*.html` pages that came in with the 3,260-file import bf1d933 are untracked by the commit this
# patch belongs to (`git rm -r --cached .stats_cache`), so the list is empty and the check is absolute: any tracked
# cache file fails it, not only a new one. If one ever has to be named here, name it with a reason - the list exists to
# shrink, and the reason the files went was not their 8.8 MB: a tracked cache page gives its mtime the authority of a
# read, and in a fresh checkout that mtime is the checkout time.
KNOWN_TRACKED = ()


def git(*args):
    return subprocess.run(['git', '-C', ROOT] + list(args), capture_output=True, text=True)


class NoCacheIsTracked(unittest.TestCase):

    def setUp(self):
        if git('rev-parse', '--is-inside-work-tree').returncode != 0:
            self.skipTest('not a git checkout: nothing here can be tracked')

    def tracked_cache_files(self):
        tracked = git('ls-files', '-z').stdout.split('\0')
        return [p for p in tracked if p.startswith(CACHE_DIRS)]

    def test_every_cache_directory_is_ignored(self):
        with open(os.path.join(ROOT, '.gitignore'), encoding='utf-8') as f:
            ignored = {line.strip() for line in f if line.strip()}
        self.assertEqual([d for d in CACHE_DIRS if d not in ignored], [])

    def test_the_resolve_cache_tracks_nothing_at_all(self):
        self.assertEqual([p for p in self.tracked_cache_files() if p.startswith('.resolve_cache/')], [])

    def test_no_cache_file_is_tracked_beyond_the_debt_already_in_the_tree(self):
        extra = [p for p in self.tracked_cache_files() if p not in KNOWN_TRACKED]
        self.assertEqual(extra, [], 'new cache files are tracked; git would stage them again')

    def test_git_would_refuse_to_stage_a_file_in_the_resolve_cache(self):
        # the ignore rule as git reads it, on a path that does not have to exist
        probe = os.path.join(ROOT, '.resolve_cache', 'probe.json')
        self.assertEqual(git('check-ignore', '-q', probe).returncode, 0, 'git would stage %s' % probe)


if __name__ == '__main__':
    unittest.main()
