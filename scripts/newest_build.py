"""The newest build on the apk branch: one function, because two guards disagreed about which file it is.

Owner 2026-12-13 (parent): `check_update_manifest` said the newest APK was `arda-v0.1.71-39e6aeb9-minified.apk`
while `check_provenance` said `arda-v0.1.229-329-794ab24.apk` - same branch, same moment, two answers. That is a text
sort standing in for a numeric one: `v0.1.71` sorts before `v0.1.229` alphabetically. And it is why `update.json`
has been held at `0.1.192` / versionCode 294: whichever lane writes it compares against a file that is not the newest.

The rule, and every reader uses this one function:

* the version in the name is compared as three integers, never as a string;
* the versionCode is compared as an integer - taken from the name when the name carries one
  (`arda-v<semver>-<code>-<sha>.apk`), and derived from the semver when it does not
  (`arda-v<semver>-<sha>-minified.apk`, the convention every build before the code was written into the name);
* a tie on the version goes to the higher versionCode, then to the caller's `times` map (commit time) when it has one;
* a name that does not match the pattern is refused, not guessed at.
"""
import re

# `arda-v0.1.229-329-794ab24.apk` (version, versionCode, commit) and `arda-v0.1.71-39e6aeb9-minified.apk`
# (version, commit, no code) are both published by the same lane, so both are read and neither is guessed.
BUILD = re.compile(r'^arda-v(\d+)\.(\d+)\.(\d+)(?:-(\d+))?-([0-9a-f]{7,40})(-minified)?\.apk$')


def parse(name):
    """(version tuple, versionCode, commit) for one build's file name, or None when it is not a build."""
    m = BUILD.match(str(name or ''))
    if not m:
        return None
    major, minor, patch, code, commit = m.groups()[:5]
    version = (int(major), int(minor), int(patch))
    if code is not None:
        code = int(code)
    else:
        # the convention every build on this branch followed before the code was written into the name
        code = version[0] * 10000 + version[1] * 100 + version[2]
    return version, code, commit


def version_name(name):
    """`0.1.229` for a build, or None."""
    parsed = parse(name)
    return None if parsed is None else '%d.%d.%d' % parsed[0]


def newest_build(names, times=None):
    """(name, version, versionCode) for the newest build in `names`, or (None, None, None).

    `times` is optional: {name: anything sortable} - a commit time, a listing order - used only to break a tie on
    both the version and the code, where the file names alone cannot say which is newer.
    """
    times = times or {}
    best = None
    for name in names or ():
        parsed = parse(name)
        if parsed is None:
            continue
        version, code, commit = parsed
        key = (version, code, times.get(name) or '')
        if best is None or key > best[0]:
            best = (key, name, '%d.%d.%d' % version, code)
    if best is None:
        return None, None, None
    return best[1], best[2], best[3]
