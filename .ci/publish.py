#!/usr/bin/env python3
"""Publish a built APK to w550bn-built and move update.json to it, with the APK as the source of truth.

Why this exists
---------------
update.json carries `built_from_commit`. Until 16 December 2026 that field held the
commit of the *branch that carried the file* (w550bn-built), not the commit the APK
was built from. Build 670 shipped with `built_from_commit = b61ab0d2…` while the APK's
own META-INF/version-control-info.textproto said `revision: 81729503…`. A field named
"built from commit" that names something else is worse than a missing field: it reads
as an answer.

So: the APK is read, not asked. `built_from_commit` comes from the textproto inside the
APK; the branch commit gets its own name (`built_from_ref_commit`); and the publish
fails if the two disagree with what was measured.

Usage
-----
    python3 .ci/publish.py --apk PATH --version-code 671 \
        --notes "…" [--keystore …] [--dry-run]

Needs: GITHUB_TOKEN in the environment, the signing keystore and its password, and
apksigner/aapt on PATH (or passed explicitly).
"""

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

OWNER = "Abu3obida10"
REPO = "Madrid-Releases"
APK_BRANCH = "w550bn-built"
JSON_BRANCH = "apk"


def api(path, token, method="GET", body=None):
    url = f"https://api.github.com{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"token {token}")
    req.add_header("Accept", "application/vnd.github+json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def apk_revision(apk):
    """The commit the APK says it was built from, read out of the APK itself."""
    with zipfile.ZipFile(apk) as z:
        try:
            text = z.read("META-INF/version-control-info.textproto").decode("utf-8", "replace")
        except KeyError:
            raise SystemExit(
                "no META-INF/version-control-info.textproto in the APK: this build cannot say "
                "what commit it came from, so it cannot be published with a built_from_commit"
            )
    m = re.search(r'revision:\s*"([0-9a-f]{7,40})"', text)
    if not m:
        raise SystemExit(f"the textproto carries no revision line:\n{text}")
    return m.group(1)


def apk_version_code(apk, aapt):
    out = subprocess.run([aapt, "dump", "badging", apk], capture_output=True, text=True)
    m = re.search(r"versionCode='(\d+)'", out.stdout)
    if not m:
        raise SystemExit(f"aapt could not read a versionCode from {apk}")
    return int(m.group(1))


def is_signed(apk):
    with open(apk, "rb") as f:
        return b"APK Sig Block 42" in f.read()


def sign(apk, keystore, password, apksigner, java):
    subprocess.run(
        [
            java, "-jar", apksigner, "sign",
            "--ks", keystore,
            "--ks-pass", f"pass:{password}",
            "--ks-key-alias", "arda",
            "--key-pass", f"pass:{password}",
            "--v1-signing-enabled", "false",
            "--v2-signing-enabled", "true",
            "--v3-signing-enabled", "true",
            apk,
        ],
        check=True,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--apk", required=True)
    p.add_argument("--version-code", type=int, required=True)
    p.add_argument("--version-name", default="0.1.445")
    p.add_argument("--notes", required=True)
    p.add_argument("--keystore", default="/tmp/arda-preflight.p12")
    p.add_argument("--keystore-password-file", default="/home/sandbox/.vault/arda-launcher-release-keystore-password-064fc2/password")
    p.add_argument("--apksigner", default="/tmp/certs/bt/android-15/lib/apksigner.jar")
    p.add_argument("--aapt", default="/tmp/certs/bt/android-15/aapt")
    p.add_argument("--java", default="/tmp/jdk-17.0.21.1+2/bin/java")
    p.add_argument("--workdir", default=None)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token and not args.dry_run:
        raise SystemExit("GITHUB_TOKEN is not set")

    work = args.workdir or tempfile.mkdtemp(prefix="publish-")
    # The build branch hands over `…-unsigned.apk`. After signing, that name is a lie: build 671
    # went out as `arda-v0.1.445-671-56271c6-unsigned.apk` with a real signature inside it, and
    # the television's updater reads a name that says the opposite of what the file is.
    published_name = re.sub(r"-unsigned(?=\.apk$)", "", os.path.basename(args.apk))
    apk = os.path.join(work, published_name)
    if os.path.abspath(args.apk) != os.path.abspath(apk):
        shutil.copy2(args.apk, apk)

    # 1. Sign if it is not signed yet, then verify the signature is really there.
    if not is_signed(apk):
        with open(args.keystore_password_file) as f:
            password = f.read().strip()
        sign(apk, args.keystore, password, args.apksigner, args.java)
    if not is_signed(apk):
        raise SystemExit("the APK is not signed after signing - refusing to publish")

    # 2. The numbers, measured on the file that will be published.
    revision = apk_revision(apk)
    version_code = apk_version_code(apk, args.aapt)
    size = os.path.getsize(apk)
    digest = sha256_file(apk)
    if version_code != args.version_code:
        raise SystemExit(f"the APK says versionCode {version_code}, the caller said {args.version_code}")
    print(f"apk: {os.path.basename(apk)}")
    print(f"  size      {size:,} B")
    print(f"  sha256    {digest}")
    print(f"  code      {version_code}")
    print(f"  revision  {revision}   (read from META-INF/version-control-info.textproto)")

    if args.dry_run:
        print("dry run: nothing pushed")
        return

    # 3. Put the APK on the built branch and take the commit that carries it.
    name = os.path.basename(apk)
    existing = None
    try:
        existing = api(f"/repos/{OWNER}/{REPO}/contents/{name}?ref={APK_BRANCH}", token)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    blob = open(apk, "rb").read()
    git_blob = hashlib.sha1(b"blob %d\0" % len(blob) + blob).hexdigest()
    if existing and existing["sha"] == git_blob:
        # The exact bytes are already on the branch. Re-uploading them would be a no-op
        # commit (or a 422), and the commit that carries this file is the one to name.
        hist = api(f"/repos/{OWNER}/{REPO}/commits?path={name}&sha={APK_BRANCH}&per_page=1", token)
        branch_commit = hist[0]["sha"]
        print(f"  already on {APK_BRANCH} byte for byte; carried by {branch_commit}")
    else:
        body = {
            "message": f"build {version_code}: {size:,} B, sha256 {digest}",
            "content": base64.b64encode(blob).decode(),
            "branch": APK_BRANCH,
        }
        if existing:
            body["sha"] = existing["sha"]
        put = api(f"/repos/{OWNER}/{REPO}/contents/{name}", token, "PUT", body)
        branch_commit = put["commit"]["sha"]
        print(f"  pushed to {APK_BRANCH}: {branch_commit}")

    # 4. update.json: built_from_commit is the APK's revision, the branch commit is named as itself.
    payload = {
        "versionCode": version_code,
        "versionName": args.version_name,
        "apkUrl": f"https://raw.githubusercontent.com/{OWNER}/{REPO}/{APK_BRANCH}/{name}",
        "sizeBytes": size,
        "sha256": digest,
        "built_from_commit": revision,
        "built_from_ref": APK_BRANCH,
        "built_from_ref_commit": branch_commit,
        "published_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notes": args.notes,
    }
    if payload["built_from_commit"] == payload["built_from_ref_commit"]:
        raise SystemExit(
            "built_from_commit and built_from_ref_commit are the same value - one of them is wrong"
        )
    cur = api(f"/repos/{OWNER}/{REPO}/contents/update.json?ref={JSON_BRANCH}", token)
    api(
        f"/repos/{OWNER}/{REPO}/contents/update.json",
        token,
        "PUT",
        {
            "message": f"update.json: {version_code}",
            "content": base64.b64encode(json.dumps(payload, indent=2).encode()).decode(),
            "sha": cur["sha"],
            "branch": JSON_BRANCH,
        },
    )
    print(f"  update.json on {JSON_BRANCH}: {version_code}")

    # 5. Re-download what the television will actually fetch, and check it against the numbers.
    #
    # Never delete a published file to tidy up a name: raw.githubusercontent serves update.json
    # with `cache-control: max-age=300`, so for five minutes after the commit the television is
    # still being handed the OLD url. Build 671 was republished under the right name and the
    # misnamed copy was deleted in the same minute - a 404 window for the television that only
    # closed because the old file was uploaded again. If a published name has to go, the old
    # file stays until the served update.json no longer points at it.
    time.sleep(5)
    with urllib.request.urlopen(payload["apkUrl"], timeout=300) as r:
        blob = r.read()
    served = hashlib.sha256(blob).hexdigest()
    problems = []
    if len(blob) != size:
        problems.append(f"served size {len(blob):,} != {size:,}")
    if served != digest:
        problems.append(f"served sha256 {served} != {digest}")
    with open(os.path.join(work, "served.apk"), "wb") as f:
        f.write(blob)
    if apk_version_code(os.path.join(work, "served.apk"), args.aapt) != version_code:
        problems.append("the served APK's versionCode is not the one published")
    if apk_revision(os.path.join(work, "served.apk")) != revision:
        problems.append("the served APK's revision is not the one published")
    served_json = json.loads(
        urllib.request.urlopen(
            f"https://raw.githubusercontent.com/{OWNER}/{REPO}/{JSON_BRANCH}/update.json", timeout=120
        ).read().decode()
    )
    if served_json.get("built_from_commit") != revision:
        problems.append("served update.json built_from_commit is not the APK's revision")
    if problems:
        raise SystemExit("published, but the re-download does not match:\n  " + "\n  ".join(problems))
    print("  re-downloaded and verified: size, sha256, versionCode, revision, update.json")


if __name__ == "__main__":
    main()
