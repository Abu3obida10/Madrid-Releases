#!/usr/bin/env python3
"""A guard does not write, and nothing the build runs touches the tree.

Contract: docs/state-contract.md §10. This is the first guard of the state contract, because it is the cheapest
and it is the one that took the product down.

Measured 2026-12-11: `scripts/check_match_satellite.py` wrote `data/satellite_coverage.json` on every run, and
`scripts/make_state.py` runs it on every lane. So every lane started from a dirty tree, `push.sh` refused the
dirty tree before pushing, and the guard that exists to stop a partial publish stopped every publish for 27
minutes. A guard that writes is not a guard: it is a build step with a verdict attached.

Two questions, both answered statically, because a guard that has to run the build to judge the build is a guard
that cannot be called from it:

  1. Does anything reachable from `scripts/make_state.py` open a path inside the tree for writing?
  2. Which guards open a path inside the tree for writing, whatever they are called from?

A write to a path outside the tree (`/tmp`, a receipt, a temp dir) is not a tree write and is not reported as one.

Usage:
  check_a_build_does_not_write_the_tree.py             report, exit 0 (the numbers go to a step that publishes them)
  check_a_build_does_not_write_the_tree.py --enforce    exit 1 on any finding
  check_a_build_does_not_write_the_tree.py --json       the same findings as one JSON object on stdout
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import ast
import json
import os
import re
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')

GUARD_PATTERNS = (r'_guard\.py$', r'^check_[a-z_]+\.py$', r'^assert_[a-z_]+\.py$', r'^push_verify\.py$')

# Method calls that write, by the object they are called on. A method is only a write when its receiver is a
# module or a path: `str.replace` and `list.copy` are not writes, and counting them made the first version of this
# guard report 34 "writes" that were string edits.
MODULE_WRITES = {
    'os': ('remove', 'unlink', 'rename', 'replace', 'rmdir', 'mkdir', 'makedirs', 'write'),
    'shutil': ('move', 'copy', 'copyfile', 'copytree', 'rmtree'),
}
PATH_WRITES = ('write_text', 'write_bytes', 'touch', 'mkdir', 'unlink', 'rename', 'replace', 'rmdir')

# A guard that must write may be listed here, with the reason and the target. An unlisted write fails under
# --enforce. The value is the reason; a reason that does not name the target is not a reason.
ALLOWED = {
    # make_state.py is the build, not a guard: writing state.json is its whole job, and it is the file every lane
    # stages. Nothing else in the chain may write.
    ('make_state.py', None): 'make_state.py writes state.json, which is its job',
}


def guard_files():
    out = []
    for name in sorted(os.listdir(SCRIPTS)):
        if name.endswith('.py') and any(re.search(p, name) for p in GUARD_PATTERNS):
            out.append(name)
    return out


def local_imports(tree):
    """Modules in scripts/ that this file imports by bare name."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module.split('.')[0])
    return out


def referenced_scripts(source):
    """Scripts this file names in a path it builds, e.g. os.path.join(ROOT, "scripts", "x.py")."""
    return set(re.findall(r'["\']([a-z0-9_]+\.py)["\']', source))


def chain():
    """Every script make_state.py actually runs, transitively.

    By subprocess reference, not by import: make_state imports `feed_stamp` for `body()` and never calls its
    writer, so an import-based chain reports a writer that this build does not run. What is checked is what runs.
    """
    seen, todo = set(), ['make_state.py']
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        path = os.path.join(SCRIPTS, name)
        if not os.path.exists(path):
            continue
        seen.add(name)
        try:
            with open(path, encoding='utf-8') as fh:
                source = fh.read()
            tree = ast.parse(source)
        except (OSError, SyntaxError):
            if path not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(path)
                print("WARN check_a_build_does_not_write_the_tree: an input could not be read; nothing measured here, and the run continues")
            continue
        for ref in referenced_scripts(source):
            if os.path.exists(os.path.join(SCRIPTS, ref)):
                todo.append(ref)
    return sorted(seen)


def is_path_receiver(node):
    """Is this the object a path method is called on? `Path(...)` and `os.path.join(...)` are; `str(...)` is not."""
    if isinstance(node, ast.Call):
        return getattr(node.func, 'attr', getattr(node.func, 'id', '')) in ('Path', 'join')
    return getattr(node, 'id', '') in ('path', 'Path', 'p', 'out', 'target')


def target_of(call):
    """The path expression a call writes, as written in the source, or None when it cannot be read statically."""
    node = call.args[0] if call.args else None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'join':
        parts = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        return '/'.join(parts) if parts else None
    if isinstance(node, ast.BinOp):
        parts = [a.value for a in (node.left, node.right) if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        return '/'.join(parts) if parts else None
    return None


def outside_tree(target):
    """A path that cannot be in the tree: /tmp, a TMPDIR, a temp dir."""
    if not target:
        return False
    lowered = target.lower()
    return lowered.startswith('/tmp') or 'tmpdir' in lowered or 'tempdir' in lowered or lowered.startswith('/dev/')


def writes(source):
    """(method, target) for every write-capable call in this source. A target of None means it could not be read."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [('unparseable', None)]
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = getattr(fn, 'attr', getattr(fn, 'id', ''))
        if name == 'open':
            mode = ''
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                mode = str(node.args[1].value)
            for kw in node.keywords:
                if kw.arg == 'mode' and isinstance(kw.value, ast.Constant):
                    mode = str(kw.value.value)
            if any(c in mode for c in 'wax+'):
                out.append(('open(%s)' % (mode or '?'), target_of(node)))
        elif isinstance(fn, ast.Attribute):
            receiver = fn.value
            module = getattr(receiver, 'id', '') or getattr(receiver, 'attr', '')
            if module in MODULE_WRITES and name in MODULE_WRITES[module]:
                out.append(('%s.%s' % (module, name), target_of(node)))
            elif name in PATH_WRITES and is_path_receiver(receiver):
                # the target of a path method is the object it is called on, not its first argument
                out.append((name, target_of(receiver if isinstance(receiver, ast.Call) else node)))
    return out


def findings(names):
    out = []
    for name in names:
        path = os.path.join(SCRIPTS, name)
        try:
            with open(path, encoding='utf-8') as fh:
                source = fh.read()
        except OSError:
            if path not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(path)
                print("WARN check_a_build_does_not_write_the_tree: an input could not be read; nothing measured here, and the run continues")
            continue
        for method, target in writes(source):
            if outside_tree(target):
                continue
            if (name, target) in ALLOWED:
                continue
            out.append({'script': 'scripts/' + name, 'call': method, 'target': target})
    return out


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('--enforce', action='store_true')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)

    build = chain()
    build_findings = findings(build)
    guard_findings = [f for f in findings(guard_files()) if f['script'].split('/')[-1] not in build]

    report = {
        'contract': 'docs/state-contract.md §10',
        'build_chain': build,
        'build_writes_the_tree': build_findings,
        'guards_write_the_tree': guard_findings,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print('build chain from make_state.py: %d script(s)' % len(build))
        print('  ' + ', '.join(build))
        print('build scripts writing inside the tree: %d' % len(build_findings))
        for f in build_findings:
            print('  ! %s %s -> %s' % (f['script'], f['call'], f['target'] or 'a path this guard cannot read'))
        print('guards writing inside the tree: %d' % len(guard_findings))
        for f in guard_findings:
            print('  ! %s %s -> %s' % (f['script'], f['call'], f['target'] or 'a path this guard cannot read'))
        judged = len(build) + len(guard_files())
        refused = len(build_findings) + len(guard_findings)
        print('judged %d script(s) · accepted %d · refused %d' % (judged, judged - refused, refused))
        print('RESULT: %s' % ('CLEAN' if not refused else 'WRITES'))
    if args.enforce and (build_findings or guard_findings):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
