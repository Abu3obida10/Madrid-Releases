"""The provenance guard judges the build the manifest names, on whatever branch it names.

Owner 2026-12-17 (parent): the builds moved to `w550bn-built` and the guard kept looking on `apk`, so every run
answered "the apk branch carries no file named like arda-v<version>-<versionCode>-<commit>.apk" - a red about a file
that is not supposed to be there. These tests build two branches in a real git repository: the manifest branch with
`update.json` and `provenance.json`, and a build branch with the APK, which is the shape the channel has now.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def _git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True, check=True).stdout


def _build_channel(root, apk_branch='w550bn-built', with_apk=True, update=True):
    """A repository shaped like the release channel: manifest on `apk`, the build on its own branch."""
    origin = os.path.join(root, 'origin.git')
    _git(root, 'init', '-q', '--bare', '-b', 'main', origin)
    work = os.path.join(root, 'work')
    _git(root, 'clone', '-q', origin, work)
    _git(work, 'config', 'user.email', 't@example.invalid')
    _git(work, 'config', 'user.name', 't')
    _git(work, 'checkout', '-q', '-b', 'apk')
    manifest = {'versionCode': 684, 'versionName': '0.1.445',
                'apkUrl': 'https://raw.githubusercontent.com/o/r/%s/arda-v0.1.445-684-edc00df.apk' % apk_branch,
                'sizeBytes': 3, 'sha256': 'x'}
    if update:
        with open(os.path.join(work, 'update.json'), 'w', encoding='utf-8') as fh:
            json.dump(manifest, fh)
    with open(os.path.join(work, 'provenance.json'), 'w', encoding='utf-8') as fh:
        json.dump({'versionCode': 684}, fh)
    _git(work, 'add', '-A')
    _git(work, 'commit', '-q', '-m', 'manifest')
    if apk_branch == 'apk':
        # the old shape: the build sits on the manifest branch itself
        if with_apk:
            with open(os.path.join(work, 'arda-v0.1.445-684-edc00df.apk'), 'wb') as fh:
                fh.write(b'apk')
            _git(work, 'add', '-A')
            _git(work, 'commit', '-q', '-m', 'build')
        _git(work, 'push', '-q', 'origin', 'apk')
        return work
    _git(work, 'push', '-q', 'origin', 'apk')
    _git(work, 'checkout', '-q', '-b', apk_branch)
    if with_apk:
        with open(os.path.join(work, 'arda-v0.1.445-684-edc00df.apk'), 'wb') as fh:
            fh.write(b'apk')
        _git(work, 'add', '-A')
        _git(work, 'commit', '-q', '-m', 'build')
    _git(work, 'push', '-q', 'origin', apk_branch)
    return work


class TheBuildIsTheOneTheManifestNames(unittest.TestCase):
    def test_the_branch_and_the_file_come_from_apkUrl(self):
        import check_provenance as P
        with tempfile.TemporaryDirectory() as root:
            work = _build_channel(root)
            here = os.getcwd()
            os.chdir(work)
            try:
                found = P.discover()
            finally:
                os.chdir(here)
            self.assertIsNotNone(found, 'the guard did not find the build the manifest names')
            name, sha, size = found
            self.assertEqual(name, 'arda-v0.1.445-684-edc00df.apk')
            self.assertEqual(size, 3)

    def test_a_branch_with_no_build_is_still_no_build(self):
        """The pointer is read, not assumed: a manifest naming an empty branch finds nothing."""
        import check_provenance as P
        with tempfile.TemporaryDirectory() as root:
            work = _build_channel(root, with_apk=False)
            here = os.getcwd()
            os.chdir(work)
            try:
                found = P.discover()
            finally:
                os.chdir(here)
            self.assertIsNone(found)

    def test_a_manifest_that_names_nothing_falls_back_to_the_manifest_branch(self):
        """No `update.json` means the old shape: the newest build on `apk`, which is what this read before."""
        import check_provenance as P
        with tempfile.TemporaryDirectory() as root:
            work = _build_channel(root, apk_branch='apk', update=False)
            here = os.getcwd()
            os.chdir(work)
            try:
                found = P.discover()
            finally:
                os.chdir(here)
            self.assertIsNotNone(found)
            self.assertEqual(found[0], 'arda-v0.1.445-684-edc00df.apk')


if __name__ == '__main__':
    unittest.main()
