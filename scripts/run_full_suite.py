#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""The whole suite, in groups, resumable across invocations, judged by the same baseline.

CI IS AUTHORITATIVE. The full `python3 scripts/run_tests.py` on a runner is the real gate, and it has
minutes. This script exists because the operator that has to gate a push may have a per-command budget
shorter than the suite: an agent whose command dies at 120 seconds cannot run a 250-second suite, so every
shared-module push would be done blind or not at all. A local green here is NOT equal to a CI green, and
nobody should read it as one.

What it does, and what it does not do:

- It splits the suite BY MODULE, so nothing inside a module runs out of order, and runs each group through
  `scripts/run_tests.py` itself - the same runner, the same scripts/known_failures.txt, the same exit rule.
  It has no opinion about what passes.
- Groups run one at a time, in this process's own TMPDIR, and the temp directory is NOT overridden per group.
  2026-12-11: it was, and that was wrong - `tests/test_stage_guard.py` writes a snapshot into TMPDIR and reads
  it back through a path built elsewhere, so a per-group TMPDIR turned a passing module into one failure and
  one error. Sequential groups cannot collide with each other; the isolation was buying nothing and costing
  correctness. A test that cannot run in a second temp directory is its own defect, noted and not fixed here.
- Results are cached per group, keyed on the CONTENT of the working tree (HEAD, the diff against it, and the
  untracked files that are not ignored). A changed tree is a different key: nothing carries over.
- An invocation runs groups until its time budget is spent, records each result the moment it exists, and
  exits 2 while any group for this tree is still missing. **A partial cache never exits 0.** Only a complete
  run prints the aggregate and exits 0 (all green) or 1 (red).
- A group that prints no summary, or whose rc is not zero, or that reports a NEW failure, is red - the same
  exit rule as scripts/run_tests.py, which warns about a stale baseline entry without failing on it. Stale
  entries are counted and printed by name here, because a baseline line that is passing now is a line
  somebody has to take out, not a line to keep quiet about. A module that crashes on import is counted as an
  error by the runner and fails here too.
- The suite rewrites a tracked data file while it runs (match_satellite_verified.json is rewritten by the
  satellite writer the tests exercise). Those writes are recorded and put back at the start of the next
  invocation, so the tree the cache is keyed on is the tree the groups were measured against. A file this
  script did not see the suite write is never touched.

Usage:
    python3 scripts/run_full_suite.py                 # run what fits, exit 2 until complete, then 0/1
    python3 scripts/run_full_suite.py --status        # what the cache holds for this tree
    python3 scripts/run_full_suite.py --only-group 3 --force   # one group, ignore its cached result
    python3 scripts/run_full_suite.py --reset         # drop the cache for this tree
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "scripts", "run_tests.py")
TESTS = os.path.join(ROOT, "tests")
GROUPS = 6

# 2026-12-11 (0294): the runner prints a skipped count between passed and failed. A skip is not a pass, so it
# is matched and summed on its own line rather than being read as a missing summary.
SUMMARY = re.compile(r"^tests: (\d+) passed, (?:(\d+) skipped, )?(\d+) failed, (\d+) errors", re.M)
BASELINE = re.compile(r"^known: (\d+), new: (\d+), stale: (\d+)", re.M)


def git(*args):
    return subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True, text=True)


def tree_key():
    """The content of the working tree, not its commit: a commit changes HEAD and must not miss the cache."""
    h = hashlib.sha256()
    h.update(git("rev-parse", "HEAD").stdout.strip().encode())
    h.update(hashlib.sha256(git("diff", "HEAD", "--binary").stdout.encode()).digest())
    for path in sorted(git("ls-files", "--others", "--exclude-standard").stdout.split("\n")):
        if not path:
            continue
        full = os.path.join(ROOT, path)
        h.update(path.encode())
        if os.path.isfile(full):
            with open(full, "rb") as fh:
                h.update(hashlib.sha256(fh.read()).digest())
    return h.hexdigest()[:16]


def dirt_now():
    """Tracked files the working tree differs on, with their content hash."""
    out = {}
    for path in git("diff", "--name-only", "HEAD").stdout.split("\n"):
        if not path:
            continue
        full = os.path.join(ROOT, path)
        if os.path.isfile(full):
            with open(full, "rb") as fh:
                out[path] = hashlib.sha256(fh.read()).hexdigest()
    return out


def restore_own_dirt(base):
    """Put back only what a previous run of this script watched the suite write."""
    path = os.path.join(base, "dirt.json")
    if not os.path.exists(path):
        return
    try:
        with open(path) as fh:
            recorded = json.load(fh)
    except ValueError:
        return
    now = dirt_now()
    for rel, digest in recorded.items():
        if now.get(rel) == digest:
            git("checkout", "--", rel)
    os.remove(path)


def state_dir(key):
    common = git("rev-parse", "--git-common-dir").stdout.strip() or ".git"
    base = os.path.join(ROOT, common, "full_suite_state")
    path = os.path.join(base, key)
    os.makedirs(path, exist_ok=True)
    prune(base, key)
    return path


def prune(base, keep):
    try:
        entries = [d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d)) and d != keep]
    except OSError:
        return
    entries.sort(key=lambda d: os.path.getmtime(os.path.join(base, d)), reverse=True)
    for old in entries[2:]:
        shutil.rmtree(os.path.join(base, old), ignore_errors=True)


def modules():
    names = sorted(n[:-3] for n in os.listdir(TESTS)
                   if n.startswith("test_") and n.endswith(".py"))
    if not names:
        raise SystemExit("run_full_suite: no test modules found under %s" % TESTS)
    return ["tests." + n for n in names]


def plan_for(sdir):
    path = os.path.join(sdir, "plan.json")
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    mods = modules()
    buckets = [[] for _ in range(GROUPS)]
    for i, m in enumerate(mods):
        buckets[i % GROUPS].append(m)
    plan = {"modules": mods, "groups": buckets}
    write_atomic(path, plan)
    return plan


def write_atomic(path, payload):
    tmp = path + ".part"
    with open(tmp, "w") as fh:
        json.dump(payload, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def result_path(sdir, index):
    return os.path.join(sdir, "group-%d.json" % index)


def run_group(sdir, index, mods):
    env = dict(os.environ)
    # Bytecode is not a result: two groups importing the same module must not race over one .pyc file.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    started = time.time()
    r = subprocess.run([sys.executable, RUNNER] + mods, cwd=ROOT, env=env,
                       capture_output=True, text=True)
    out, err, rc = r.stdout, r.stderr, r.returncode
    s = SUMMARY.search(out)
    b = BASELINE.search(out)
    res = {
        "index": index,
        "modules": mods,
        "rc": rc,
        "seconds": round(time.time() - started, 1),
        "passed": int(s.group(1)) if s else 0,
        "skipped": int(s.group(2) or 0) if s else 0,
        "failed": int(s.group(3)) if s else 0,
        "errors": int(s.group(4)) if s else 0,
        "known": int(b.group(1)) if b else 0,
        "new": int(b.group(2)) if b else 0,
        "stale": int(b.group(3)) if b else 0,
        "stale_names": [ln.strip() for ln in out.splitlines() if ln.strip().startswith("stale  ")],
        "measured": bool(s and b),
        "tail": (out + err).strip().splitlines()[-12:],
    }
    write_atomic(result_path(sdir, index), res)
    return res


def record_own_dirt(base, baseline):
    """Remember what the suite wrote this time, so the next invocation can put it back."""
    now = dirt_now()
    new = {rel: digest for rel, digest in now.items() if rel not in baseline}
    if new:
        write_atomic(os.path.join(base, "dirt.json"), new)


def load_results(sdir, count):
    out = {}
    for i in range(count):
        p = result_path(sdir, i)
        if os.path.exists(p):
            try:
                with open(p) as fh:
                    out[i] = json.load(fh)
            except ValueError:
                pass
    return out


def describe(res):
    return "group %d: %d passed, %d failed, %d errors | known %d, new %d, stale %d | rc=%d %.1fs" % (
        res["index"], res["passed"], res["failed"], res["errors"],
        res["known"], res["new"], res["stale"], res["rc"], res["seconds"])


def green(res):
    return res["measured"] and res["rc"] == 0 and not res["new"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=float, default=95.0,
                    help="seconds of work to do in this invocation (default 95)")
    ap.add_argument("--only-group", type=int, default=None)
    ap.add_argument("--force", action="store_true", help="ignore a cached result for the group being run")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    # The cache lives under the git directory, so the key has to be computed before anything is created.
    common = git("rev-parse", "--git-common-dir").stdout.strip() or ".git"
    base = os.path.join(ROOT, common, "full_suite_state")
    os.makedirs(base, exist_ok=True)
    restore_own_dirt(base)
    key = tree_key()
    sdir = state_dir(key)
    restore_own_dirt(sdir)
    baseline_dirt = set(dirt_now())
    if args.reset:
        for name in os.listdir(sdir):
            os.remove(os.path.join(sdir, name))
        print("cleared the cache for tree %s" % key)
        return 0

    plan = plan_for(sdir)
    groups = plan["groups"]
    print("tree %s | %d modules in %d groups | %s" % (key, len(plan["modules"]), len(groups), sdir))

    if args.status:
        done = load_results(sdir, len(groups))
        for i, g in enumerate(groups):
            if i in done:
                print(describe(done[i]))
            else:
                print("group %d: not run yet (%d modules)" % (i, len(g)))
        return 0 if len(done) == len(groups) else 2

    if args.only_group is not None:
        i = args.only_group
        if not args.force and os.path.exists(result_path(sdir, i)):
            res = load_results(sdir, len(groups))[i]
            print(describe(res))
            return 0 if green(res) else 1
        res = run_group(sdir, i, groups[i])
        print(describe(res))
        if not res["measured"]:
            print("group %d did not report a summary; counted as failed" % i)
            for line in res["tail"]:
                print("  " + line)
        return 0 if green(res) else 1

    started = time.time()
    ran = 0
    for i in range(len(groups)):
        if os.path.exists(result_path(sdir, i)):
            continue
        if ran and time.time() - started > args.budget:
            break
        res = run_group(sdir, i, groups[i])
        record_own_dirt(base, baseline_dirt)
        print(describe(res))
        if not res["measured"]:
            print("group %d did not report a summary; counted as failed" % i)
        ran += 1

    done = load_results(sdir, len(groups))
    if len(done) < len(groups):
        missing = [i for i in range(len(groups)) if i not in done]
        print("STATE: incomplete, %d of %d groups recorded for tree %s, missing %s - run again" % (
            len(done), len(groups), key, ",".join(str(i) for i in missing)))
        return 2

    totals = {k: sum(done[i].get(k, 0) for i in done) for k in
              ("passed", "skipped", "failed", "errors", "known", "new", "stale")}
    print("tests: %d passed, %d skipped, %d failed, %d errors" % (
        totals["passed"], totals["skipped"], totals["failed"], totals["errors"]))
    print("known: %d, new: %d, stale: %d" % (totals["known"], totals["new"], totals["stale"]))
    print("STATE: complete, %d groups, %.0fs of work this invocation" % (len(groups), time.time() - started))
    stale_names = [n for i in done for n in done[i].get("stale_names", [])]
    if stale_names:
        print("STALE: %d baseline entries are passing now and have to be taken out" % len(stale_names))
        for name in stale_names:
            print("  " + name)
    bad = [i for i in done if not green(done[i])]
    if bad:
        for i in bad:
            print("failed " + describe(done[i]))
            for line in done[i]["tail"]:
                print("  " + line)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
