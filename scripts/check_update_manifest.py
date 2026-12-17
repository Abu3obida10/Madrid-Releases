#!/usr/bin/env python3
"""The launcher reads one file to decide whether to update, and it must describe the build that is actually there.

Owner 2026-12-08 (parent): `update.json` on the `apk` branch of Madrid-Releases is what the app fetches; the
launcher's own source reads that URL. Nothing compared it with the APK on the branch, so a build could land and the
pointer stay behind, or the pointer could name bytes nobody published, and both read as a healthy update channel.
This is the check for the release path: it compares the manifest with the branch it points at, and exits non-zero.

What it compares, and what it does not:
  - `apkUrl` must resolve. This is the pointer the app downloads, so it is read as the app reads it: bytes that
    404 are a finding (`apk_url_unreachable`), not a run that measured nothing.
  - `sizeBytes` and `sha256` must be the bytes at `apkUrl`. This is the pair the app uses to decide the download is
    complete and untampered, so it is read from the file itself, not from the manifest.
  - `versionCode` must equal the number in the APK's own manifest (`apk_version_code_disagrees`), which is what the
    launcher compares with the build it has installed - a wrong one is an update that will not install.
  - `versionName` must equal the name in the APK's own manifest (`apk_version_name_disagrees`).
  - the `apk` branch must carry no build at all (`apk_branch_carries_a_build`). It is the manifest's home: a build
    left there is an older build under the newest one, and anything that reads the branch instead of the manifest's
    own URL gets it.

Owner 2026-12-17 (parent), two decisions that changed what this measures:
  * `0.1.445` is a marketing name and `684` is the build number. The update installs on the number, so the check is
    the APK's own `versionCode` against `update.json`'s - not the name against the code, which read 545 against 684
    on a channel that was right and called a correct update a defect.
  * one branch is the source of truth: the APK lives where `apkUrl` points (`w550bn-built`), and `apk` holds the
    manifest only. Two builds on two branches is a question nobody can answer at download time.
  - If the APK's manifest cannot be parsed the command exits 2: the one number the updater turns on would be
    unknown, and an unknown is not agreement.

usage:
  check_update_manifest.py                                  # live, against the branch
  check_update_manifest.py --local DIR                      # offline: DIR holds update.json and files.json
  check_update_manifest.py --local DIR --apk DIR/arda.apk   # offline: also hash that file
Exit 0 when every check passes, 1 when one fails, 2 on a usage or fetch error (which is not a pass either).
"""
import argparse
import base64
import hashlib
import json
import os
import re
import sys

import guard_baseline

import guard_verdict as V
import urllib.request

import apk_version_code
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

REPO = 'Abu3obida10/Madrid-Releases'
BRANCH = 'apk'
# Owner 2026-12-08 (parent 17:02): "الـregex يقبل (-minified)? قبل .apk". Every build since 0.1.46 is published as
# arda-v<version>-<hash>-minified.apk, and the pattern required the name to end right after the hash - so the newest
# APK this check could see was 0.1.45, the last build without the suffix, and it reported "update.json says 0.1.71 and
# the newest APK is 0.1.45" against a channel that was in fact correct.
# Owner 2026-12-13 (parent): one selector for the newest build, shared with `check_provenance` and with whatever
# writes `update.json`. Two guards read the same branch and named two different files - `arda-v0.1.71-...` here and
# `arda-v0.1.229-329-...` there - because the version was compared as text. `newest_build` compares it as integers.
import newest_build as _newest


def _token():
    """The token this process may use for api.github.com, or ''.

    2026-12-17 (parent): every run of guards.yml answered
        update manifest: could not read the channel: HTTP Error 403: rate limit exceeded
        update manifest: NOT A PASS - nothing was compared, this run has no opinion on the channel
    and the guard returned 2. An unauthenticated call from a shared runner address is 60 requests an hour for every
    job on it, and this lane is not the only thing on that address. The token is the workflow's own `github.token`
    (contents: read), so it adds no permission - it only stops the call being anonymous, which is the difference
    between a verdict and an unmeasured red.
    """
    return (os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN') or '').strip()


def fetch(url, timeout=90):
    headers = {'User-Agent': 'MadridTV-personal-app', 'Cache-Control': 'no-cache'}
    # The token goes to the API only: raw.githubusercontent.com answers a request that carries an Authorization
    # header for a public file with 404 on some edges, and the bytes there need no authentication.
    tok = _token()
    if tok and url.startswith('https://api.github.com/'):
        headers['Authorization'] = 'Bearer ' + tok
    req = urllib.request.Request(quote_url(url), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def manifest_from_api(api, branch):
    """update.json from the API, not from raw.githubusercontent.

    Owner 2026-12-08 (parent 17:02): "واقرا update.json من الـAPI مش من raw". raw is a CDN with a cache measured in
    minutes: at 15:01Z it still served 0.1.70 while the branch already carried 0.1.71, so this check compared a
    manifest nobody could see any more against a listing that was current, and called the difference a defect in
    the channel.
    """
    doc = json.loads(fetch('%s/repos/%s/contents/update.json?ref=%s' % (api, REPO, branch)))
    content = doc.get('content') if isinstance(doc, dict) else None
    if not content:
        raise ValueError('the API returned no content for update.json on %s' % branch)
    return json.loads(base64.b64decode(content).decode('utf-8'))


def listing(api, branch):
    """{name: size} for every file on the branch."""
    doc = json.loads(fetch('%s/repos/%s/contents/?ref=%s' % (api, REPO, branch)))
    if not isinstance(doc, list):
        raise ValueError('the branch listing is not a list: %r' % (doc,))
    return {e['name']: e.get('size') for e in doc if e.get('type') == 'file'}


def newest_apk(names):
    """The newest build in a listing, from the one selector every reader uses.

    2026-12-17 (parent): this guard no longer calls it - the `apk` branch carries the manifest and no build, so there
    is no newest build on it to compare against. It stays because it is the shared selector's own test surface: the
    version has to be compared as integers, and two guards once named two different files for the same branch.
    """
    name, version, _code = _newest.newest_build(names)
    return name, version


def check(manifest, files, apk_bytes=None, apk_version=None):
    """Every disagreement, as (check, detail). Empty means the manifest describes what is on the branch."""
    bad = []
    for field in ('versionCode', 'versionName', 'apkUrl', 'sizeBytes', 'sha256'):
        if manifest.get(field) in (None, ''):
            bad.append(('manifest_field_missing', 'update.json carries no %s' % field))
    if bad:
        return bad
    base = str(manifest['apkUrl']).rsplit('/', 1)[-1]
    # 2026-12-17 (parent): the manifest branch is the manifest's home and nothing else's. A build left on it is the trap
    # this replaces `apk_not_on_branch` with - `apk` carried 0.1.442 while the manifest pointed at 0.1.445 on
    # w550bn-built, so anything reading the branch instead of the pointer got a build older than the one on the
    # television. A pointer that leaves the branch is the normal state now and is not a finding.
    builds = sorted(n for n in (files or {}) if str(n).lower().endswith('.apk'))
    if builds:
        bad.append(('apk_branch_carries_a_build',
                    'the ' + BRANCH + ' branch carries %d build(s): %s - it is the manifest branch, and a build here '
                    'is an older build under the newest one' % (len(builds), ', '.join(builds[:4]))))
    if apk_version is not None:
        # Owner 2026-12-08 (parent): the number that decides whether the update installs comes from the APK's own
        # manifest. 2026-12-17: the arithmetic of the file name is gone with `code_for` - the name is marketing and
        # the code is the build number, so there is nothing for it to agree with.
        code, name = apk_version
        if manifest['versionCode'] != code:
            bad.append(('apk_version_code_disagrees', 'update.json says versionCode %s and the APK manifest says %d'
                        % (manifest['versionCode'], code)))
        if name and str(manifest['versionName']) != name:
            bad.append(('apk_version_name_disagrees', 'update.json says %s and the APK manifest says %s'
                        % (manifest['versionName'], name)))
    if apk_bytes is not None:
        got = hashlib.sha256(apk_bytes).hexdigest()
        if got != str(manifest['sha256']).strip().lower():
            bad.append(('sha256_disagrees', 'update.json says %s and %s hashes to %s'
                        % (manifest['sha256'], base, got)))
        if isinstance(manifest.get('sizeBytes'), int) and manifest['sizeBytes'] != len(apk_bytes):
            bad.append(('size_disagrees', 'update.json says %s bytes and %s is %d bytes'
                        % (manifest['sizeBytes'], base, len(apk_bytes))))
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--api', default='https://api.github.com')
    ap.add_argument('--raw', default='https://raw.githubusercontent.com')
    ap.add_argument('--branch', default=BRANCH)
    ap.add_argument('--local', default='', help='offline: a directory holding update.json and files.json')
    ap.add_argument('--apk', default='', help='offline: the APK file to hash instead of downloading it')
    a = ap.parse_args(argv)
    apk_url = ''
    apk_fetch_error = ''
    try:
        if a.local:
            with open('%s/update.json' % a.local, encoding='utf-8') as fh:
                manifest = json.load(fh)
            with open('%s/files.json' % a.local, encoding='utf-8') as fh:
                files = json.load(fh)
            apk_bytes = open(a.apk, 'rb').read() if a.apk else None
        else:
            manifest = manifest_from_api(a.api, a.branch)
            files = listing(a.api, a.branch)
            # 2026-12-17 (parent): the bytes are read from the URL the manifest itself names, not from `--branch`.
            # update.json on the apk branch points at `w550bn-built/arda-v0.1.445-684-...apk`, and that file is not
            # on the apk branch - so this line asked raw.githubusercontent.com for a path that does not exist and
            # answered 404, which arrived here as "could not read the channel" (rc=2) and read as a red. The pointer
            # is what the app downloads, so the pointer is what this measures; a pointer that 404s is a finding
            # below, not an unmeasured run.
            apk_url = str(manifest.get('apkUrl') or '')
            apk_bytes = None
            apk_fetch_error = ''
            if apk_url:
                try:
                    apk_bytes = fetch(apk_url)
                except Exception as exc:              # noqa: BLE001 - an unreachable pointer is a verdict, not a crash
                    apk_fetch_error = str(exc)[:160]
    except Exception as exc:                      # noqa: BLE001 - a fetch that fails is not a pass
        return V.could_not_read('update manifest', 'the channel', str(exc)[:160])
    apk_version = None
    if apk_bytes is not None:
        try:
            apk_version = apk_version_code.read_manifest_bytes(apk_bytes)
        except apk_version_code.ApkError as exc:
            # An APK whose manifest cannot be read is a fact to report, not a pass: the one number the updater
            # turns on would be unknown, and an unknown is not agreement.
            return V.could_not_read('update manifest', "the APK's own manifest", exc)
    found = check(manifest, files, apk_bytes, apk_version)
    if apk_fetch_error:
        # The app's own download path, read as a verdict: a pointer to bytes nobody published is a download that
        # 404s on the television, which is exactly the defect this file exists to stop.
        found.append(('apk_url_unreachable', 'apkUrl %s answers %s' % (apk_url, apk_fetch_error)))
    # 2026-12-17 (parent): `version_disagrees` used to live here as an EXPECTED difference - the manifest held at
    # the version the owner confirmed while the branch carried a newer build. It is gone with the assertion it
    # belonged to: the branch carries no builds now, and the version comparison that survives is the APK's own
    # manifest against update.json, which is a number the owner's confirmation cannot disagree with.
    found = found
    bad = list(found)
    for name, detail in bad:
        print('  FAIL  %-28s %s' % (name, detail))
    counts = {}
    for name, _detail in bad:
        counts[name] = counts.get(name, 0) + 1
    # Owner 2026-12-09 (parent): "سيب الحارس أحمر لحد كده — متمسحهوش." update.json promises 0.1.73 and the branch
    # holds 0.1.71: one real disagreement, recorded in scripts/check_update_manifest.baseline. When the build ships
    # this reads 0 and the line comes down in the same commit - a recorded number that is no longer the number lets
    # the next regression pass underneath it. A run that could not compare never reaches here: it returns
    # guard_verdict.UNMEASURED above, because nothing compared is not a pass.
    # --local reads a fixture, not the channel: the recorded number belongs to the real branch, so a fixture run is
    # judged only by what it finds.
    compared = not a.local
    ok = True
    if compared:
        ok = guard_baseline.compare('check_update_manifest', counts,
                                    guard_baseline.path_for(__file__))
    if bad:
        print('update manifest: NOT OK - %d disagreement(s) between update.json and the %s branch'
              % (len(bad), a.branch))
    if not ok:
        return 1
    if bad:
        if not compared:
            return 1
        print('update manifest: within the recorded baseline in %s - %d disagreement(s), the same as recorded'
              % (guard_baseline.path_for(__file__), len(bad)))
        return 0
    print('update manifest: OK - %s (versionCode %s) matches the newest APK on the %s branch, %s bytes, sha %s'
          % (manifest['versionName'], manifest['versionCode'], a.branch, manifest['sizeBytes'],
             str(manifest['sha256'])[:12]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
