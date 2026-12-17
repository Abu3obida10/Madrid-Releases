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

The name token after the versionCode is the first seven hex of the published
sha256, not a commit: arda-v0.1.77-177-4b07e6e.apk is the file whose sha256
starts 4b07e6e. The commit is only ever taken from provenance.json, and when the
name token is a commit prefix (the older convention) the two are cross-checked.
Exactly seven hex is enforced by the pattern below; a name carrying any other
number of characters is refused rather than guessed at.

git_revision is required, and "unknown" is refused. An absent field used to pass
silently while an explicit "unknown" only warned, which made the build that
recorded nothing safer than the build that admitted it did not know.

ALLOW_UNVERIFIED=1 (a repository variable) turns the stop into a loud warning,
and the report then leads with it. Nothing else does, and the tip comparison is
never softened that way.

Run with no environment at all, as guards.yml does, it finds the newest
published APK itself and judges that: the branch is read through git, not
api.github.com, because an unauthenticated call there is limited to 60 requests
an hour and the guard lane shares a runner address.

The expected tip is derived from the repository, never from a setting. The
record names the repository and the branch the APK was built from, and the tip
of that branch is read from this checkout when the ref is already here and with
`git ls-remote` otherwise. An `EXPECT_TIP` in the environment is still honoured
when a workflow passes one, and it says so.

When no tip can be derived, or the branch's history does not reach the recorded
commit, this prints one line saying the tip was NOT checked and reports
`unchecked-tip`. It never prints `ok` for a comparison that did not happen:
"could not check" and "checked and passed" must not look the same in the log.

The report goes to $PROVENANCE_REPORT when a workflow names one (the screens
lane does, because its matrix reads it) and to a temporary file otherwise, so a
guard that only reads leaves the tree it is checking clean.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

OUT = os.environ.get("SCREENS_OUT") or os.path.join(os.environ.get("GITHUB_WORKSPACE", os.getcwd()), "out")
REPORT = os.environ.get("PROVENANCE_REPORT") or os.path.join(tempfile.gettempdir(), "APK.txt")
ALLOW = os.environ.get("ALLOW_UNVERIFIED") == "1"
EXPECT_TIP = (os.environ.get("EXPECT_TIP") or "").strip().lower()


ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0")


def _run(argv):
    r = subprocess.run(argv, capture_output=True, env=ENV)
    if r.returncode != 0:
        raise RuntimeError("%s failed: %s" % (" ".join(argv), r.stderr.decode("utf-8", "replace")[:400]))
    return r.stdout


APK_NAME = re.compile(r"arda-v([0-9.]+)-(\d+)-([0-9a-f]{7})\.apk$")


def _rc(argv):
    r = subprocess.run(argv, capture_output=True, env=ENV)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def github_url(repo):
    """The clone url for an owner/name, or None when the record names no repository."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", (repo or "").strip()):
        return None
    return "https://github.com/" + repo.strip() + ".git"


def this_checkout_repo():
    """owner/name of the repository this checkout is, or None when it cannot be read."""
    rc, out, _ = _rc(["git", "config", "--get", "remote.origin.url"])
    if rc != 0:
        return None
    m = re.search(r"github\.com[:/]+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?\s*$", out.strip())
    return m.group(1).lower() if m else None


def derive_expected_tip(prov, run=None):
    """(tip, how it was found) or (None, why it could not be).

    The value comes from the repository the record names: this checkout's ref
    when it is already here, otherwise the branch asked for its tip over git.
    Nothing is read from repository settings, so there is no variable to leave
    unset and no step that quietly stops running.
    """
    run = run or _run
    if EXPECT_TIP:
        return EXPECT_TIP, "EXPECT_TIP, passed by the workflow"
    repo = str(prov.get("source_repo") or "").strip()
    ref = str(prov.get("source_ref") or "").strip()
    # A local ref only answers for the repository it belongs to: a record naming another repository
    # must be asked about that repository, never about whatever tree this guard happens to run in.
    if ref and repo and this_checkout_repo() == repo.lower():
        for name in ("origin/" + ref, ref):
            try:
                tip = run(["git", "rev-parse", "--verify", "--quiet", name + "^{commit}"]).decode().strip()
            except Exception:
                continue
            if tip:
                return tip.lower(), "this checkout's " + name
    url = github_url(repo)
    if not url:
        return None, "the record names no source_repo to read a tip from"
    specs = ([("refs/heads/" + ref, ref)] if ref else []) + [("HEAD", "HEAD")]
    for spec, label in specs:
        rc, out, err = _rc(["git", "ls-remote", url, spec])
        if rc != 0:
            return None, "could not read %s: %s" % (url, (err.strip()[:200] or "git ls-remote failed"))
        if out.split():
            return out.split()[0].lower(), "%s %s" % (url, label)
    return None, "%s carries no %s" % (url, ref or "HEAD")


def compare_to_tip(commit, tip, how, prov):
    """('ok'|'blocked'|'unchecked', message). Never 'ok' for a comparison that did not run."""
    if commit.startswith(tip) or tip.startswith(commit):
        return "ok", "built from %s, which is the tip of %s" % (commit[:7], how)
    url = github_url(str(prov.get("source_repo") or ""))
    ref = str(prov.get("source_ref") or "").strip()
    if not url or not ref:
        return "unchecked", ("built from %s, which is not the tip of %s, and the record names no branch to "
                            "look for it in" % (commit[:7], how))
    rc, _, err = _rc(["git", "fetch", "-q", "--filter=blob:none", "--depth", "200", url, "refs/heads/" + ref])
    if rc != 0:
        return "unchecked", "could not fetch %s to look for %s: %s" % (ref, commit[:7], err.strip()[:200])
    rc, _, _ = _rc(["git", "cat-file", "-e", commit + "^{commit}"])
    if rc != 0:
        return "unchecked", "the last 200 commits of %s do not reach %s, so it was not compared" % (ref, commit[:7])
    rc, _, _ = _rc(["git", "merge-base", "--is-ancestor", commit, "FETCH_HEAD"])
    if rc == 0:
        return "ok", "built from %s, which is on %s at %s" % (commit[:7], ref, tip[:7])
    return "blocked", "built from %s, which is not on %s (tip %s)" % (commit[:7], ref, tip[:7])


def fail_hard(message):
    """A stop that ALLOW_UNVERIFIED cannot turn into a warning."""
    print("PROVENANCE: blocked - " + message)
    write("blocked", message)
    print("::error::" + message)
    return 1


def discover():
    """The build the app installs: the one `update.json` names, on whatever branch it names.

    Owner 2026-12-17 (parent): this read the newest `arda-v<version>-<code>-<commit>.apk` on the `apk` branch, and that
    branch is the manifest's home now - the builds are published on `w550bn-built`, which is where `update.json`'s
    `apkUrl` points. Measured 2026-12-17: the guard answered "the apk branch carries no file named like
    arda-v<version>-<versionCode>-<commit>.apk" on every run, which is a red about a file that is not supposed to be
    there. The build to judge is the one the television will download, so the pointer decides, not the branch.

    `provenance.json` still lives with the manifest, so it is read from the apk branch before the second fetch moves
    FETCH_HEAD.
    """
    _run(["git", "fetch", "-q", "--filter=blob:none", "--depth", "1", "origin", "apk"])
    manifest_names = _run(["git", "ls-tree", "-r", "--name-only", "FETCH_HEAD"]).decode().splitlines()
    if "provenance.json" in manifest_names:
        work = os.environ.get("PROV_WORK") or ("work" if os.path.isdir("work") else tempfile.mkdtemp())
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "provenance.json"), "wb") as f:
            f.write(_run(["git", "show", "FETCH_HEAD:provenance.json"]))
        os.environ.setdefault("PROV_WORK", work)
    branch, named = "apk", None
    if "update.json" in manifest_names:
        try:
            doc = json.loads(_run(["git", "show", "FETCH_HEAD:update.json"]).decode())
            m = re.search(r"/([^/]+)/([^/]+\.apk)$", str(doc.get("apkUrl") or ""))
            if m:
                branch, named = m.group(1), m.group(2)
        except (ValueError, KeyError, TypeError):
            branch, named = "apk", None
    names = manifest_names
    if branch != "apk":
        _run(["git", "fetch", "-q", "--filter=blob:none", "--depth", "1", "origin", branch])
        names = _run(["git", "ls-tree", "-r", "--name-only", "FETCH_HEAD"]).decode().splitlines()
    # Owner 2026-12-13 (parent): the same selector `check_update_manifest` uses. This file sorted by versionCode
    # alone and the other compared the version as text, so the two guards named two different "newest" APKs on the
    # same branch - and the lane that writes `update.json` compared against one of them.
    import newest_build as _newest
    if named and named in names:
        newest = named
    else:
        newest, _version, _code = _newest.newest_build(
            [n for n in names if APK_NAME.match(n) or _newest.parse(n)])
    if not newest:
        return None
    blob = _run(["git", "show", "FETCH_HEAD:" + newest])
    size = len(blob)
    sha = hashlib.sha256(blob).hexdigest()
    print("published apk the manifest names: %s on %s (%d bytes, sha256 %s)" % (newest, branch, size, sha))
    return newest, sha, size


def write(status, message, version=None, commit=""):
    os.makedirs(os.path.dirname(REPORT) or ".", exist_ok=True)
    with open(REPORT, "w") as f:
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
    # Owner 2026-12-13 (parent): the same parse the selector uses, so a `-minified` build is read like any other
    # instead of being refused by a second, narrower pattern.
    import newest_build as _newest
    parsed = _newest.parse(apk)
    if not parsed:
        return fail("the published file name carries no version and commit: %r" % apk)
    _version_name, version, short = parsed

    path = os.path.join(os.environ.get("PROV_WORK") or "work", "provenance.json")
    if not os.path.exists(path):
        return fail("no provenance.json on the apk branch, so %s cannot be traced to a commit" % apk)
    try:
        prov = json.load(open(path))
    except Exception as exc:
        print("WARN check_provenance: an input could not be read; nothing measured here, and the run continues")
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
    # 2026-12-13 (parent 03:43Z, the decision written here so it is not re-argued): builds 235..308 were published
    # before this guard was ever satisfied - 74 APKs sit on the apk branch with no provenance record of their own, and
    # no record of the commit each was built from exists anywhere, so a backfill would be a guess wearing a hash.
    # They are reported as `unrecorded`, once, and not judged. From build 309 on an APK published without a record of
    # the commit it was built from is exactly the defect this file exists for, and it fails as it always did.
    UNRECORDED_BEFORE = 309
    if prov_version != version and version < UNRECORDED_BEFORE and prov_version < version:
        message = ("%s is versionCode %d with no provenance record of its own; the newest record is versionCode %d. "
                   "Builds below %d are recorded as unrecorded by the owner's 2026-12-13 decision, not as a pass"
                   % (apk, version, prov_version, UNRECORDED_BEFORE))
        print("PROVENANCE: unrecorded - " + message)
        print("::warning::" + message)
        write("unrecorded", message, version=version)
        return 0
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
    if not rev:
        return fail("provenance records no git_revision, so %s cannot say which commit it is" % apk)
    if rev == "unknown":
        return fail("this apk reports its own revision as \"unknown\": it was built without a git checkout, so the binary cannot name its own source")
    if not commit.startswith(rev):
        return fail("provenance git_revision %s is not the build commit %s" % (rev, commit[:7]))

    tip, how = derive_expected_tip(prov)
    if tip is None:
        print("PROVENANCE: tip NOT checked - " + how)
        print("::warning::no expected tip could be derived, so %s was not compared with any branch tip" % commit[:7])
        write("unchecked-tip", "the tip was not compared: " + how, version=version, commit=commit)
        return 0
    state, message = compare_to_tip(commit, tip, how, prov)
    if state == "blocked":
        return fail_hard(message)
    if state == "unchecked":
        print("PROVENANCE: tip NOT checked - " + message)
        print("::warning::" + message)
        write("unchecked-tip", message, version=version, commit=commit)
        return 0
    print("PROVENANCE: ok - %s is versionCode %d, %s" % (apk, version, message))
    write("ok", "", version=version, commit=commit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
