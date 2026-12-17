"""update.json must describe the build that is actually on the apk branch, and the check must say which part lied.

Owner 2026-12-08 (parent): the launcher reads one file to decide whether to update. It has broken twice tonight and
both times it broke silently - a pointer naming bytes nobody published, and a channel four builds behind. Nothing
compared it with the branch, so a healthy-looking update channel was never actually checked. Each test here breaks
one part of the pair and asserts the check names that part and no other.
"""
import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import apk_version_code as A  # noqa: E402
import check_update_manifest as U  # noqa: E402


def manifest_xml():
    """The real AndroidManifest.xml from the v0.1.45 build, base64 in tests/data.

    A hand-built binary manifest was tried first and the fixture was wrong in a way that made the parser look
    broken: writing the format by hand tests the hand. This is the actual bytes from the actual APK, so a change in
    the parser's reading of the format shows up here.
    """
    with open(os.path.join(HERE, 'data', 'android_manifest_v145.b64'), 'rb') as fh:
        return base64.b64decode(fh.read())


def apk_bytes(version_name='0.1.45'):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('AndroidManifest.xml', manifest_xml())
        z.writestr('classes.dex', b'not really')
    return buf.getvalue()


APK_BYTES = apk_bytes()
APK_SHA = hashlib.sha256(APK_BYTES).hexdigest()


def files(**over):
    base = {'arda-latest.apk': len(APK_BYTES), 'arda-v0.1.45-f67a858.apk': len(APK_BYTES),
            'arda-v0.1.40-4442bf2d.apk': 100, 'update.json': 248}
    base.update(over)
    return base


def manifest(**over):
    base = {'versionCode': 145, 'versionName': '0.1.45',
            'apkUrl': 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/apk/arda-latest.apk',
            'sizeBytes': len(APK_BYTES), 'sha256': APK_SHA}
    base.update(over)
    return base


def names(bad):
    return sorted(n for n, _ in bad)


class TheManifestMustDescribeTheBranch(unittest.TestCase):
    def test_a_consistent_channel_passes(self):
        self.assertEqual(U.check(manifest(), files(), APK_BYTES), [])

    def test_a_pointer_to_a_file_that_is_not_there(self):
        m = manifest(apkUrl='https://example.invalid/arda-latest-typo.apk')
        self.assertEqual(names(U.check(m, files(), APK_BYTES)), ['apk_not_on_branch'])

    def test_a_version_name_the_newest_apk_does_not_have(self):
        self.assertEqual(names(U.check(manifest(versionName='0.1.40', versionCode=140), files(), APK_BYTES)),
                         ['version_disagrees'])

    def test_a_version_code_its_own_version_name_does_not_imply(self):
        self.assertEqual(names(U.check(manifest(versionCode=144), files(), APK_BYTES)),
                         ['version_code_disagrees'])

    def test_a_size_that_is_not_the_bytes_at_the_url(self):
        # the same disagreement is seen twice - against the branch listing and against the downloaded bytes - and
        # both are printed under the one check name, so a reader sees which of the two files it came from
        self.assertEqual(set(names(U.check(manifest(sizeBytes=1), files(), APK_BYTES))), {'size_disagrees'})

    def test_a_sha_that_is_not_the_bytes_at_the_url(self):
        self.assertEqual(names(U.check(manifest(sha256='0' * 64), files(), APK_BYTES)), ['sha256_disagrees'])

    def test_no_versioned_apk_at_all_is_not_a_pass(self):
        self.assertEqual(names(U.check(manifest(), {'arda-latest.apk': len(APK_BYTES)}, APK_BYTES)),
                         ['no_versioned_apk'])

    def test_a_manifest_missing_a_field(self):
        m = manifest()
        del m['sha256']
        self.assertEqual(names(U.check(m, files(), APK_BYTES)), ['manifest_field_missing'])

    def test_the_version_code_convention_is_named_for_its_basis(self):
        self.assertEqual(U.code_for('0.1.45'), 145)
        self.assertEqual(U.code_for('0.2.0'), 200)
        self.assertIsNone(U.code_for('1.0'))


class TheVersionComesFromTheApkItself(unittest.TestCase):
    """The number that decides whether an update installs is the one in the package, not the one in its name."""

    def test_the_manifest_of_a_real_shaped_apk(self):
        self.assertEqual(A.read_manifest_bytes(APK_BYTES), (145, '0.1.45'))

    def test_a_manifest_that_is_not_binary_xml_is_an_error_not_a_zero(self):
        with self.assertRaises(A.ApkError):
            A.parse_manifest(b'<?xml version="1.0"?><manifest/>')

    def test_a_zip_with_no_manifest_is_an_error(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('classes.dex', b'x')
        with self.assertRaises(A.ApkError):
            A.read_manifest_bytes(buf.getvalue())

    def test_the_apks_own_version_code_is_checked_beside_the_convention(self):
        bad = U.check(manifest(versionCode=145), files(), APK_BYTES, apk_version=(144, '0.1.45'))
        self.assertEqual(names(bad), ['apk_version_code_disagrees'])
        bad = U.check(manifest(versionCode=145), files(), APK_BYTES, apk_version=(145, '0.1.44'))
        self.assertEqual(names(bad), ['apk_version_name_disagrees'])

    def test_a_manifest_that_cannot_be_parsed_exits_two_rather_than_passing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'update.json'), 'w', encoding='utf-8') as fh:
                json.dump(manifest(), fh)
            with open(os.path.join(tmp, 'files.json'), 'w', encoding='utf-8') as fh:
                json.dump(files(), fh)
            apk = os.path.join(tmp, 'arda-latest.apk')
            with open(apk, 'wb') as fh:
                fh.write(b'PK\x03\x04 not an apk')
            self.assertEqual(U.main(['--local', tmp, '--apk', apk]), 2)


class TheCommandLineFailsLoudly(unittest.TestCase):
    def _write(self, tmp, m, f):
        with open(os.path.join(tmp, 'update.json'), 'w', encoding='utf-8') as fh:
            json.dump(m, fh)
        with open(os.path.join(tmp, 'files.json'), 'w', encoding='utf-8') as fh:
            json.dump(f, fh)
        apk = os.path.join(tmp, 'arda-latest.apk')
        with open(apk, 'wb') as fh:
            fh.write(APK_BYTES)
        return apk

    def test_a_consistent_channel_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = self._write(tmp, manifest(), files())
            self.assertEqual(U.main(['--local', tmp, '--apk', apk]), 0)

    def test_a_disagreement_exits_one_and_names_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = self._write(tmp, manifest(versionCode=144), files())
            self.assertEqual(U.main(['--local', tmp, '--apk', apk]), 1)

    def test_a_channel_that_cannot_be_read_is_not_a_pass(self):
        self.assertEqual(U.main(['--local', '/nonexistent-directory-for-this-test']), 2)


class TheBytesComeFromThePointerTheAppDownloads(unittest.TestCase):
    """2026-12-17 (parent): the guard was reading the APK from `--branch` while update.json points somewhere else.

    Every run of guards.yml before this answered
        update manifest: could not read the channel: HTTP Error 403: rate limit exceeded
    because the API call was anonymous, and behind that a second failure with the same symptom: the bytes were
    fetched from `<raw>/<repo>/<branch>/<basename>` and update.json names `w550bn-built/arda-v0.1.445-684-....apk`,
    which is not on the apk branch - 404, read as "could not read the channel". The app downloads the URL in the
    manifest, so the manifest's URL is what this measures.
    """

    def _run(self, apk_result, hold_baseline=True):
        import contextlib
        seen = []

        def fake_fetch(url, timeout=90):
            seen.append(url)
            if isinstance(apk_result, Exception):
                raise apk_result
            return apk_result

        out = io.StringIO()
        # The recorded numbers in scripts/check_update_manifest.baseline belong to the real channel, not to this
        # fixture; these two tests judge the fetch, so the baseline is held still rather than reproduced.
        with unittest.mock.patch.object(U, 'manifest_from_api', return_value=manifest()), \
                unittest.mock.patch.object(U, 'listing', return_value=files()), \
                unittest.mock.patch.object(U, 'fetch', side_effect=fake_fetch), \
                unittest.mock.patch.object(U.guard_baseline, 'compare',
                                           return_value=True if hold_baseline else False), \
                contextlib.redirect_stdout(out):
            rc = U.main([])
        return rc, out.getvalue(), seen

    def test_the_apk_is_fetched_from_the_url_the_manifest_names(self):
        rc, out, seen = self._run(APK_BYTES)
        self.assertEqual(seen, [manifest()['apkUrl']],
                         'the guard asked for %r, not the URL the manifest names' % (seen,))
        self.assertNotIn('could not read the channel', out)
        self.assertEqual(rc, 0, out)

    def test_a_pointer_that_404s_is_a_verdict_not_an_unmeasured_run(self):
        import urllib.error
        rc, out, _seen = self._run(urllib.error.HTTPError(manifest()['apkUrl'], 404, 'Not Found', {}, None),
                                   hold_baseline=False)
        self.assertIn('apk_url_unreachable', out, out)
        self.assertNotIn('could not read the channel', out,
                         'a pointer to bytes nobody published is a finding, not a run that measured nothing')
        self.assertEqual(rc, 1, out)



if __name__ == '__main__':
    unittest.main()


class TheNewestBuildIsTheMinifiedOne(unittest.TestCase):
    """Owner 2026-12-08 (parent 17:02): every build since 0.1.46 is published as arda-v<version>-<hash>-minified.apk,
    and the pattern required the name to end right after the hash. So the newest APK this check could see was 0.1.45
    - the last build without the suffix - and it reported a correct channel as a defect for two days.
    """

    def test_a_minified_apk_is_read_as_a_build(self):
        newest, version = U.newest_apk(files(**{'arda-v0.1.71-39e6aeb9-minified.apk': 3156855}))
        self.assertEqual(version, '0.1.71')
        self.assertEqual(newest, 'arda-v0.1.71-39e6aeb9-minified.apk')

    def test_a_manifest_that_matches_the_minified_build_passes(self):
        f = files(**{'arda-v0.1.71-39e6aeb9-minified.apk': 3156855})
        m = manifest(versionCode=171, versionName='0.1.71',
                     apkUrl='https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/apk/'
                            'arda-v0.1.71-39e6aeb9-minified.apk', sizeBytes=3156855)
        self.assertEqual(U.check(m, f), [])

    def test_the_manifest_is_read_from_the_api_and_not_from_raw(self):
        payload = json.dumps({'versionName': '0.1.71', 'versionCode': 171}).encode()
        seen = {}

        def fake(url, timeout=90):
            seen['url'] = url
            return json.dumps({'content': base64.b64encode(payload).decode()}).encode()

        original = U.fetch
        U.fetch = fake
        try:
            got = U.manifest_from_api('https://api.github.com', 'apk')
        finally:
            U.fetch = original
        self.assertEqual(got['versionName'], '0.1.71')
        self.assertIn('/contents/update.json', seen['url'])
        self.assertIn('ref=apk', seen['url'])
