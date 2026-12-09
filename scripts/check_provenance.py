#!/usr/bin/env python3
"""Refuse to photograph an APK whose source commit is not on record.

A picture is only worth something if the binary in it can be traced to a commit.
An APK published from a box with unpushed local commits looks exactly like one
published from the tip: same package, same size, a versionCode one higher. So
the run stops here unless the apk branch carries a provenance record for the
newest APK, naming the commit it was built from, and the bytes on the branch
match the hash that record states.

provenance.json, written by whatever publishes the APK:

    {"version_code": 177, "build_commit": "<40 or 7 hex>", "code_commit": "<40 or 7 hex>",
     "signed": {"sha256": "<64 hex>", "byte_size": 3663547},
     "unsigned": {"sha256": "<64 hex>", "byte_size": 3639496},
     "signer_sha256": "<64 hex>", "built_at_utc": "2026-12-09T08:54:00Z", ...}

The older flat spelling (versionCode / sha256 / sourceCommit / sourceRef / builtAt)
is read too, so a record written by an older publisher still checks.

The name token after the versionCode is the first 8 hex of the published sha256,
not a commit: arda-v0.1.77-177-4b07e6ed.apk is the file whose sha256 starts
4b07e6ed. The commit is only ever taken from provenance.json, and when the name
token is a commit prefix (the older convention) the two are cross-checked.

ALLOW_UNVERIFIED=1 (a repository variable) turns the stop into a loud warning,
and the report then leads with it. Nothing else does.

Run with no environment at all, as guards.yml does, it finds the newest
published APK itself and judges that: the branch is read through git, not
api.github.com, because an unauthenticated call there is limited to 60 requests
an hour and the guard lane shares a runner address.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

OUT = os.environ.get("SCREENS_OUT") or os.path.join(os.environ.get("GITHUB_WORKSPACE", os.getcwd()), "out")
ALLOW = os.environ.get("ALLOW_UNVERIFIED") == "1"
EXPECT_TIP = (os.environ.get("EXPECT_TIP") or "").strip().lower()


def _run(argv):
    r = subprocess.run(argv, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("%s failed: %s" % (" ".join(argv), r.stderr.decode("utf-8", "replace")[:400]))
    return r.stdout


APK_NAME = re.compile(r"arda-v([0-9.]+)-(\d+)-([0-9a-f]{7,40})\.apk$")


def discover():
    """The newest published APK, read from the apk branch through git."""
    _run(["git", "fetch", "-q", "--filter=blob:none", "--depth", "1", "origin", "apk"])
    names = _run(["git", "ls-tree", "-r", "--name-only", "FETCH_HEAD"]).decode().splitlines()
    apks = [n for n in names if APK_NAME.match(n)]
    if not apks:
        return None
    newest = max(apks, key=lambda n: int(APK_NAME.match(n).group(2)))
    blob = _run(["git", "show", "FETCH_HEAD:" + newest])
    size = len(blob)
    sha = hashlib.sha256(blob).hexdigest()
    if "provenance.json" in names:
        work = os.environ.get("PROV_WORK") or ("work" if os.path.isdir("work") else tempfile.mkdtemp())
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "provenance.json"), "wb") as f:
            f.write(_run(["git", "show", "FETCH_HEAD:provenance.json"]))
        os.environ.setdefault("PROV_WORK", work)
    print("newest published apk on the apk branch: %s (%d bytes, sha256 %s)" % (newest, size, sha))
    return newest, sha, size


def write(status, message, version=None, commit=""):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "APK.txt"), "w") as f:
        f.write("apk: %s\n" % os.environ.get("source_apk", "unknown"))
        f.write("bytes: %s\n" % os.environ.get("source_size", "?"))
        f.write("sha256: %s\n" % os.environ.get("source_sha256", "?"))
        f.write("versionCode: %s\n" % (version if version is not None else "?"))
        f.write("sourceCommit: %s\n" % (commit or "not recorded"))
        f.write("provenance: %s\n" % status)
        if message:
            f.write("note: %s\n" % message)


def fail(message):
    print("PROVENANCE: blocked - " + message)
    write("blocked", message)
    if ALLOW:
        print("::warning::ALLOW_UNVERIFIED=1, rendering anyway: " + message)
        return 0
    print("::error::" + message)
    return 1


def main():
    apk = os.environ.get("source_apk", "")
    sha = (os.environ.get("source_sha256") or "").lower()
    if not apk:
        try:
            found = discover()
        except Exception as exc:
            return fail("could not read the apk branch: %r" % (exc,))
        if not found:
            return fail("the apk branch carries no file named like arda-v<version>-<versionCode>-<commit>.apk")
        apk, sha, size = found
        os.environ["source_apk"] = apk
        os.environ["source_sha256"] = sha
        os.environ["source_size"] = str(size)
    m = re.match(r"arda-v([0-9.]+)-(\d+)-([0-9a-f]{7,40})\.apk$", apk)
    if not m:
        return fail("the published file name carries no version and commit: %r" % apk)
    version, short = int(m.group(2)), m.group(3)

    path = os.path.join(os.environ.get("PROV_WORK") or "work", "provenance.json")
    if not os.path.exists(path):
        return fail("no provenance.json on the apk branch, so %s cannot be traced to a commit" % apk)
    try:
        prov = json.load(open(path))
    except Exception as exc:
        return fail("provenance.json will not parse: %r" % (exc,))

    def pick(*names):
        for n in names:
            if prov.get(n) is not None:
                return prov.get(n)
        return None

    prov_version = pick("version_code", "versionCode")
    try:
        prov_version = int(prov_version)
    except (TypeError, ValueError):
        return fail("provenance names no version code: %r" % (prov_version,))
    if prov_version != version:
        return fail("provenance says versionCode %d, the file says %d" % (prov_version, version))

    signed = prov.get("signed") if isinstance(prov.get("signed"), dict) else {}
    prov_sha = (pick("sha256") or signed.get("sha256") or "").lower()
    if prov_sha != sha:
        return fail("provenance sha256 %r does not match the published bytes %s" % (prov_sha or None, sha))

    unsigned = prov.get("unsigned") if isinstance(prov.get("unsigned"), dict) else {}
    uns_sha = (unsigned.get("sha256") or "").lower()
    if uns_sha and not re.fullmatch(r"[0-9a-f]{64}", uns_sha):
        return fail("provenance unsigned sha256 is not 64 hex: %r" % (uns_sha,))

    commit = (pick("build_commit", "code_commit", "source_commit", "sourceCommit") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        return fail("provenance names no build commit: %r" % (commit or None,))
    # The name token is either a commit prefix (older files) or a sha256 prefix
    # (the current convention). It has to be one of the two, or the name and the
    # record disagree about what was published.
    if not (commit.startswith(short) or short.startswith(commit) or sha.startswith(short)):
        return fail("the name token %s is neither the build commit %s nor the sha256 of the bytes" % (short, commit[:7]))
    rev = (prov.get("git_revision") or "").strip().lower()
    if rev and rev != "unknown" and not commit.startswith(rev):
        return fail("provenance git_revision %s is not the build commit %s" % (rev, commit[:7]))
    if rev == "unknown":
        print("::warning::this apk reports its own revision as \"unknown\": it was built without a git checkout, so build_commit rests on this record alone")

    if EXPECT_TIP and not (commit.startswith(EXPECT_TIP) or EXPECT_TIP.startswith(commit)):
        return fail("built from %s, but the expected tip is %s" % (commit, EXPECT_TIP))

    print("PROVENANCE: ok - %s is versionCode %d built from %s" % (apk, version, commit))
    write("ok", "", version=version, commit=commit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
