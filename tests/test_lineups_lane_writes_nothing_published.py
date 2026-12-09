"""No lane script writes a file the publisher serves, except the step that hands it to the publisher.

Owner 2026-12-09 14:53 Cairo (parent): "مفيش سكريبت في اللين بيكتب على ملف بنشره، إلا من خلال الخطوة اللي بتنشره."
The rule is about any published path, not about one folder: a guard that only watches /downloads/lineups protects a
directory, and the mistake it is meant to catch is a script writing the file that is served.

So this reads every lane script, resolves what it writes, and sorts each write into one of six kinds:

  work        under /tmp, or the .prev.json sibling - the lane's own scratch, nobody serves it
  handoff     the export file the exporter writes for the publisher: allowed, and only from export_lineups.py
  published   the delivered copy of the published document: never allowed from a script
  repo_env    a path built from LINEUPS_REPO: allowed in no file at all. build_shards.py was the one that did it and
              it is deleted; the kind stays here so the next file that tries is named rather than missed
  repo        a literal path inside this checkout: never allowed
  unresolved  a target this test cannot name: a failure, not a pass

"Could not see what it writes" is not the same answer as "it writes nothing", so an unresolved write fails here. The
scanner is also exercised on made-up snippets in the last class: a scanner that stopped catching anything fails there
rather than going quietly green.
"""
import ast
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LANE = os.path.join(ROOT, 'scripts', 'lineups_lane')
sys.path.insert(0, LANE)

import run_cycle  # noqa: E402

HANDOFF = '/downloads/lineups/expected_lineups_export.json'
PUBLISHED = '/downloads/lineups/expected_lineups.json'
PREV = '/downloads/lineups/expected_lineups.prev.json'
WRITE_MODES = ('w', 'a', 'x', '+')
ENV = '<LINEUPS_REPO>'
# the one file allowed to write inside LINEUPS_REPO, with the reason kept beside it
# Owner 2026-12-09 14:57 Cairo (parent): zero exceptions. build_shards.py was the one file that wrote a repo-relative
# path (lineups_index.json, lineups/), it was dead - no workflow, no script, not a cycle step - and it is deleted
# rather than allowlisted. If a future lane file needs to write inside the checkout, the answer is the export step,
# not a name in this set.
REPO_ENV_WRITERS = {}


def _resolve(node, consts, defaults, namespaces, locals_=None):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in consts:
            return consts[node.id]
        # a local like `out_path = a.out` or `p = os.path.join(CACHE, ...)`: one hop is enough to name the prefix.
        # The same short name is reused for different things in one file (`p` is a cache file in one function and a
        # previous row in another), so every assignment is tried and the most serious one wins: a guard should err
        # towards naming a published path, never towards missing one.
        if locals_ and node.id in locals_:
            resolved = [r for r in (_resolve(v, consts, defaults, namespaces, None) for v in locals_[node.id])
                        if r is not None]
            if not resolved:
                return None
            return max(resolved, key=_severity)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.attr in defaults:
        # `a.out` where --out was declared with default=OUT: the flag's default is the path that will be written
        return _resolve(defaults[node.attr], consts, defaults, namespaces)
    if isinstance(node, ast.Call):
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else '')
        if name == 'join':
            parts = [_resolve(a, consts, defaults, namespaces, locals_) for a in node.args]
            if parts and parts[0] is not None and all(p is None for p in parts[1:]):
                # a path cannot escape its own prefix: /tmp/cache365/<something we cannot name> is still /tmp
                return os.path.join(parts[0], '<dynamic>')
            if any(p is None for p in parts):
                return None
            if ENV in parts:
                return ENV + '/' + os.path.join(*[p for p in parts if p != ENV])
            return os.path.join(*parts)
        if name == 'get' and isinstance(fn.value, ast.Attribute) and fn.value.attr == 'environ':
            return ENV
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _resolve(node.left, consts, defaults, namespaces, locals_)
        right = _resolve(node.right, consts, defaults, namespaces, locals_)
        if left is None or right is None:
            return None
        if ENV in (left, right):
            return ENV + '/' + (left + right).replace(ENV, '')
        return left + right
    return None


def _constants(tree):
    """Module-level names, including the ones whose value is an expression (REPO = os.environ.get(...))."""
    out, pending = {}, {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except Exception:
                pending[node.targets[0].id] = node.value
    for _ in range(3):
        for name, value in list(pending.items()):
            resolved = _resolve(value, out, {}, set())
            if resolved is not None:
                out[name] = resolved
                del pending[name]
    return out


def _arg_defaults(tree):
    """`--out` with default=OUT is how the export names its own file; without this it reads as unresolvable."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'add_argument':
            flag = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
            for kw in node.keywords or []:
                if kw.arg == 'default' and isinstance(flag, str):
                    out[flag.lstrip('-').replace('-', '_')] = kw.value
    return out


def _locals(tree):
    """Local names and what they were assigned, so `out_path = a.out` and `p = os.path.join(CACHE, ...)` resolve."""
    out = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        target = node.targets[0]
        pairs = []
        if isinstance(target, ast.Name):
            pairs = [(target.id, node.value)]
        elif (isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple)
              and len(target.elts) == len(node.value.elts)):
            # `out_path, state_path = a.out, a.state` is how the export names both of its files
            pairs = [(n.id, v) for n, v in zip(target.elts, node.value.elts) if isinstance(n, ast.Name)]
        for name, value in pairs:
            out.setdefault(name, []).append(value)
    return out


def _namespaces(tree):
    out = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == 'ArgumentParser'):
            out.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return out


SEVERITY = ('published', 'repo', 'repo_env', 'handoff', 'other', 'work')


def _severity(target):
    kind = _kind(target)
    return SEVERITY.index(kind) if kind in SEVERITY else len(SEVERITY)


def _kind(target):
    if target is None:
        return 'unresolved'
    if target == HANDOFF:
        return 'handoff'
    if target == PUBLISHED:
        return 'published'
    if target.startswith(ENV):
        return 'repo_env'
    if target == ROOT or target.startswith(ROOT + os.sep):
        return 'repo'
    if target.startswith('/tmp') or target == PREV:
        return 'work'
    return 'other'


def writes_in(src):
    """Every write this source makes, as (kind, target)."""
    tree = ast.parse(src)
    consts = _constants(tree)
    defaults = _arg_defaults(tree)
    namespaces = _namespaces(tree)
    locals_ = _locals(tree)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else '')
        target = None
        if name == 'open' and len(node.args) >= 2:
            mode = _resolve(node.args[1], consts, defaults, namespaces, locals_)
            if not (isinstance(mode, str) and any(c in mode for c in WRITE_MODES)):
                continue
            target = _resolve(node.args[0], consts, defaults, namespaces, locals_)
        elif name in ('write_text', 'write_bytes'):
            target = _resolve(fn.value, consts, defaults, namespaces, locals_)
        elif name in ('copyfile', 'copy', 'move') and len(node.args) >= 2:
            target = _resolve(node.args[1], consts, defaults, namespaces, locals_)
        else:
            continue
        found.append((_kind(target), target))
    return found


class NoLaneScriptWritesAPublishedFile(unittest.TestCase):

    def setUp(self):
        # the lane's own files plus the one repo script it runs as a step: the exporter is the step that publishes,
        # so it is exactly the file whose writes have to be named rather than assumed
        paths = [os.path.join(LANE, f) for f in sorted(os.listdir(LANE)) if f.endswith('.py')]
        paths.append(os.path.join(ROOT, 'scripts', 'export_lineups.py'))
        self.results = {os.path.relpath(p, ROOT): writes_in(open(p, encoding='utf-8').read()) for p in paths}

    def test_nothing_writes_the_published_copy(self):
        for f, writes in self.results.items():
            for kind, target in writes:
                self.assertNotEqual(kind, 'published', '%s writes the published file %s' % (f, target))

    def test_nothing_writes_a_literal_path_inside_the_checkout(self):
        for f, writes in self.results.items():
            for kind, target in writes:
                self.assertNotEqual(kind, 'repo', '%s writes inside the checkout: %s' % (f, target))

    def test_the_export_handoff_has_exactly_one_writer(self):
        writers = [f for f, writes in self.results.items() if any(k == 'handoff' for k, _ in writes)]
        self.assertEqual(writers, [os.path.join('scripts', 'export_lineups.py')])

    def test_no_lane_script_touches_a_repo_relative_path(self):
        writers = sorted(f for f, writes in self.results.items() if any(k == 'repo_env' for k, _ in writes))
        self.assertEqual(writers, [])
        self.assertEqual(REPO_ENV_WRITERS, {})
        # build_shards.py was the last one, and it is deleted: if the name comes back as a cycle step, this says so
        steps = [name for name, _, _ in run_cycle.steps(repo=ROOT)]
        self.assertNotIn('build_shards', steps)

    def test_no_write_is_left_unresolved(self):
        for f, writes in self.results.items():
            for kind, target in writes:
                self.assertNotEqual(kind, 'unresolved', '%s writes something this test cannot name' % f)

    def test_the_lane_still_writes_what_it_should(self):
        # the guard has to be able to see writes at all: an empty scan would pass every test above
        kinds = {k for writes in self.results.values() for k, _ in writes}
        self.assertIn('work', kinds)
        self.assertIn('handoff', kinds)


class TheScannerCatchesWhatItIsFor(unittest.TestCase):

    def test_a_write_to_the_published_file_is_caught(self):
        src = "import json\nPUB = %r\njson.dump({}, open(PUB, 'w'))\n" % PUBLISHED
        self.assertEqual([k for k, _ in writes_in(src)], ['published'])

    def test_a_write_into_the_checkout_is_caught(self):
        src = ("import json, os\nREPO = %r\n"
               "json.dump({}, open(os.path.join(REPO, 'lineups_index.json'), 'w'))\n" % ROOT)
        self.assertEqual([k for k, _ in writes_in(src)], ['repo'])

    def test_a_write_through_lineups_repo_is_seen_as_such(self):
        src = ("import json, os\nREPO = os.environ.get('LINEUPS_REPO', '/tmp/repo')\n"
               "json.dump({}, open(os.path.join(REPO, 'lineups_index.json'), 'w'))\n")
        self.assertEqual([k for k, _ in writes_in(src)], ['repo_env'])

    def test_a_write_it_cannot_name_is_not_a_pass(self):
        src = "import json\ndef f(path):\n    json.dump({}, open(path, 'w'))\n"
        self.assertEqual([k for k, _ in writes_in(src)], ['unresolved'])

    def test_a_read_is_not_a_write(self):
        src = "import json\nd = json.load(open('/tmp/x.json'))\n"
        self.assertEqual(writes_in(src), [])


if __name__ == '__main__':
    unittest.main()
