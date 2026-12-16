#!/usr/bin/env python3
"""A ratchet on parsing inside the served-file layer.

2026-12-16. One Object.keys(JSON.parse(text)) added to __lvRepoPassthrough took the whole worker down:
the Workers free plan gives an invocation 10 ms of CPU, the tick was already spending it, the tick threw,
and with it every route that reads the Durable Object - while the one file too large to parse still
answered 200, which reads like a partial outage and is not one.

"no JSON.parse anywhere in the serve layer" is not the rule, and a guard that says so fails on the payload
that works: __lvLoad and __lvRepoFresh parse today and the worker serves. The rule is that the set of parse
sites does not grow. Each site that exists is recorded here with the reason it is safe, and any site not on
this list is a failure that names the function and the line.

Removing a site is not a failure - a cleanup that deletes one is a good change. Adding one is a decision,
and the decision has to be written down here, with the size of the document it parses and where it runs.

Usage: python3 scripts/guard_no_new_parse_on_the_serve_path.py [--payload PATH]
Exit 1 naming every new site, or 0 with the count of known sites still present.
"""
import argparse
import re
import sys

# (function, substring that identifies the line, why it is safe)
KNOWN_SITES = [
    ("__lvLoad", "JSON.parse(v)",
     "parses the KV record of one file; the record is the worker's own {file, sha256, bytes, updated_at, content} "
     "envelope, and this runs on a read of one file, not over a list"),
    ("__lvRepoFresh", "const j = JSON.parse(text); stamp = j.updated_at",
     "parses one repo file to read its stamp, and __REPO_FRESH is a short named list, not every served file"),
]

SERVE_PREFIXES = ("__lv", "__ghRaw")
SERVE_FLOOR = 4


def function_body(text, name):
    m = re.search(r"(?:async\s+)?function\s+" + re.escape(name) + r"\s*\(", text)
    if not m:
        return None
    start = text.find("{", m.end())
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def serve_functions(text):
    return [m.group(1) for m in re.finditer(r"(?:async\s+)?function\s+(__lv\w+|__ghRaw\w*)\s*\(", text)]


def parse_sites(text):
    """Every JSON.parse inside the serve layer, as (function, line)."""
    sites = []
    for name in serve_functions(text):
        body = function_body(text, name)
        if body is None:
            continue
        for m in re.finditer(r"JSON\.parse\s*\(", body):
            ls = body.rfind("\n", 0, m.start()) + 1
            le = body.find("\n", m.start())
            sites.append((name, body[ls : le if le >= 0 else len(body)].strip()))
    return sites


def check(text):
    problems = []
    notes = []
    sites = parse_sites(text)
    names = serve_functions(text)
    if len(names) < SERVE_FLOOR:
        problems.append("only %d serve-path function(s) found, floor is %d - the naming changed and this guard "
                        "is no longer looking at the path it was built for" % (len(names), SERVE_FLOOR))
    for fn, line in sites:
        known = [k for k in KNOWN_SITES if k[0] == fn and k[1] in line]
        if not known:
            problems.append("NEW parse site in %s: %s" % (fn, line[:110]))
    for kfn, ksub, _why in KNOWN_SITES:
        if not any(fn == kfn and ksub in line for fn, line in sites):
            notes.append("known site gone from %s (%s) - fine if it was removed on purpose" % (kfn, ksub))
    return len(sites), len(names), problems, notes


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload", default="worker/madrid-live.deployed")
    a = ap.parse_args(argv)
    with open(a.payload, encoding="utf-8") as f:
        text = f.read()
    n_sites, n_fns, problems, notes = check(text)
    for p in problems:
        print("FAIL  " + p)
    for n in notes:
        print("note  " + n)
    if problems:
        return 1
    print("ok  %d parse site(s) in %d serve-path function(s), all known" % (n_sites, n_fns))
    return 0


if __name__ == "__main__":
    sys.exit(main())
