#!/usr/bin/env python3
"""Publish a tree of files to Madrid-Releases in ONE commit, keeping their repo paths.

pub_api.py commits by basename, which is right for the lane's root-level data files and useless for a
directory tree (pipeline/**, .github/workflows/**). This does the same job for nested paths: blobs, one
tree with base_tree, one commit, one ref update. Same token, same rules - nothing is committed unless
its bytes differ from the remote blob.

Usage: python3 pub_tree.py <local-root> <repo-prefix> <message>
  e.g. python3 pub_tree.py /tmp/pipechk/pipeline pipeline "pipeline: kickoff_map build tree"
"""
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

OWNER, REPO, BRANCH = "Abu3obida10", "Madrid-Releases", "main"
API = "https://api.github.com"


def token():
    return open("/home/sandbox/.vault/github-token-abu3obida10-cc7bdf/password").read().strip()


def call(method, path, body=None, tok=None, ok=(200, 201)):
    url = API + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", "Bearer " + tok)
    req.add_header("Accept", "application/vnd.github+json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def blob_sha(data):
    h = __import__("hashlib").sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def main():
    if len(sys.argv) < 4:
        sys.exit("usage: pub_tree.py <local-root> <repo-prefix> <message> [--dry-run]")
    root, prefix, message = sys.argv[1], sys.argv[2].strip("/"), sys.argv[3]
    dry = "--dry-run" in sys.argv
    tok = token()

    st, ref = call("GET", f"/repos/{OWNER}/{REPO}/git/ref/heads/{BRANCH}", tok=tok)
    if st != 200:
        sys.exit(f"REF FAILED {st}: {ref.get('message')}")
    head = ref["object"]["sha"]
    st, commit = call("GET", f"/repos/{OWNER}/{REPO}/git/commits/{head}", tok=tok)
    base_tree = commit["tree"]["sha"]
    st, tree = call("GET", f"/repos/{OWNER}/{REPO}/git/trees/{base_tree}?recursive=1", tok=tok)
    remote = {e["path"]: e["sha"] for e in tree.get("tree", []) if e.get("type") == "blob"}

    entries, added, same = [], 0, 0
    for dirpath, _, names in os.walk(root):
        for n in sorted(names):
            full = os.path.join(dirpath, n)
            rel = os.path.relpath(full, root)
            path = f"{prefix}/{rel}" if prefix else rel
            data = open(full, "rb").read()
            sha = blob_sha(data)
            if remote.get(path) == sha:
                same += 1
                continue
            if dry:
                print(f"WOULD PUT {path} {len(data)}B {sha[:10]}")
                added += 1
                continue
            st, blob = call("POST", f"/repos/{OWNER}/{REPO}/git/blobs",
                            {"content": base64.b64encode(data).decode(), "encoding": "base64"}, tok=tok)
            if st != 201:
                sys.exit(f"BLOB FAILED {path} {st}: {blob.get('message')}")
            if blob["sha"] != sha:
                sys.exit(f"BLOB MISMATCH {path}")
            print(f"BLOB {path} {len(data)}B {sha[:10]}")
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
            added += 1
    print(f"files: {added} changed, {same} already identical")
    if dry:
        print(f"DRY RUN: {added} file(s) would be committed")
        return 0
    if not entries:
        print("NOTHING TO PUBLISH (every file already matches the remote)")
        return 0
    st, new_tree = call("POST", f"/repos/{OWNER}/{REPO}/git/trees",
                        {"base_tree": base_tree, "tree": entries}, tok=tok)
    if st != 201:
        sys.exit(f"TREE WRITE FAILED {st}: {new_tree.get('message')}")
    st, new_commit = call("POST", f"/repos/{OWNER}/{REPO}/git/commits",
                          {"message": message, "tree": new_tree["sha"], "parents": [head]}, tok=tok)
    if st != 201:
        sys.exit(f"COMMIT FAILED {st}: {new_commit.get('message')}")
    st, upd = call("PATCH", f"/repos/{OWNER}/{REPO}/git/refs/heads/{BRANCH}",
                   {"sha": new_commit["sha"], "force": False}, tok=tok)
    if st != 200:
        sys.exit(f"REF UPDATE FAILED {st}: {upd.get('message')}")
    print(f"COMMIT {new_commit['sha']} {message.splitlines()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
