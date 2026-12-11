#!/usr/bin/env python3
"""Which JSON files the scripts read and nothing in the repo writes.

Owner 2026-12-11 (parent): `lineup_alias_evidence.json` is read in production and no script produces it - the lane
found the pairs, wrote them to /tmp, and a person copied them in. That is a real shape and not always a defect: a
hand-kept evidence file is allowed, as long as something judges its age and the file says who verified it. What is
not allowed is nobody noticing, so this prints the list instead of leaving it to whoever reads the imports.

A file counts as read when a script names it and loads it, and as written when a script names it and writes it. The
scan is textual and by name, which is deliberate: the question is "does this file have a producer in this repo",
and a producer that builds the name at runtime is a producer nobody can point at.

usage: files_read_without_writer.py [--json] [--root DIR]
"""
import argparse
import ast
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAME = re.compile(r"""['"]([A-Za-z0-9_./-]+\.json)['"]""")
WRITE = re.compile(r"""json\.dump\(|\.write\(|write_text\(|open\([^)]*['"]w""")
# The writer that is a person, not a script. Allowed, and each one says why it is a person and what judges it -
# 2026-12-12 (parent): the set carried the names and nothing else, so "declared" answered which files and never why,
# and the next reader could not tell a decision from a gap. A name without a reason here is the defect this file
# exists to report.
HAND_WRITTEN = {
    'limits.json': ('feed-gate thresholds, set by a person from what the layers actually do: scripts/feed_gate/'
                    'limits.json is read by validate_feeds.py and check_layer_freshness.py --all, both in guards.yml '
                    'and feed-gate.yml. Not evidence with an age: a number a lane would have to invent.'),
    'lineup_alias_evidence.json': ('verified lineup name pairs: the pairs were read from source pages and copied in by '
                                   'a person. Judged by scripts/lineup_alias_evidence_guard.py (age of the newest '
                                   'pair, --max-age-days) in guards.yml, and read in production by unmapped_coverage.py.'),
    'served_readers_evidence.json': ('who reads each served file, confirmed by a person once. Judged by '
                                     'scripts/served_readers_guard.py in guards.yml, and read by make_state.py and '
                                     'publish_integrity.py.'),
}


def _names(node, consts):
    """The .json names a call or expression names, resolving module constants one level deep.

    2026-12-12 (parent): `consts` now also carries `name = CONST` and `name = other_name` assignments from
    anywhere in the module, not only its top level. `build_player_names_ar.py` writes
    `os.replace(tmp, path)` with `path = OUT` two lines up, and a scan that read only module constants called the
    file's writer unknown - the ledger then reported a file rebuilt every cycle as written outside the repo.
    """
    out = []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if node.value.endswith('.json'):
            out.append(os.path.basename(node.value))
    elif isinstance(node, ast.Name):
        v = consts.get(node.id)
        if isinstance(v, str) and v.endswith('.json'):
            out.append(os.path.basename(v))
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        out.extend(_names(node.left, consts))
        out.extend(_names(node.right, consts))
    elif isinstance(node, ast.Call):
        for a in node.args:
            out.extend(_names(a, consts))
    return out


WRITERS = {'write', 'write_json', 'save', 'save_feed', 'dump_json', 'write_text', 'write_doc', 'publish'}
# 2026-12-12 (parent): writing a temporary file and moving it into place is the correct way to publish one - a
# reader never sees half a file. A scan that only knows open(..., 'w') calls that writer's output "written outside
# the repo": player_names_ar.json is rebuilt every cycle and the ledger called it external. The destination is the
# second argument of os.replace / os.rename / shutil.move.
ATOMIC_MOVES = {'replace', 'rename', 'move'}


def scan(root=ROOT):
    """{file name: {'readers': [...], 'writers': [...]}} for every .json a script names, by AST."""
    found = {}
    scripts = []
    for dirpath, dirnames, names in os.walk(os.path.join(root, 'scripts')):
        dirnames[:] = [d for d in dirnames if d != '__pycache__']
        scripts.extend(os.path.join(dirpath, n) for n in names if n.endswith('.py'))
    for path in sorted(scripts):
        rel = os.path.relpath(path, root)
        try:
            with open(path, encoding='utf-8') as fh:
                tree = ast.parse(fh.read())
        except (OSError, UnicodeDecodeError, SyntaxError):
            continue
        consts = {}
        # every assignment in the module, not only the top level: `path = OUT` two lines above
        # `os.replace(tmp, path)` is where the destination actually lives.
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            if isinstance(node.value, ast.Name) and node.value.id in consts:
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        consts.setdefault(t.id, consts[node.value.id])
                continue
            value = node.value
            name = None
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                name = value.value
            elif isinstance(value, ast.Call):
                # `EVIDENCE = os.path.join(HERE, 'lineup_alias_evidence.json')`: the path is built, so the literal
                # is one of the arguments. Without this the file this tool exists for was invisible to it.
                for a in value.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.endswith('.json'):
                        name = a.value
            if name:
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        consts[t.id] = name
        # A path kept in a module constant and handed to a loader as a default argument (`def load(path=EVIDENCE)`)
        # is read as surely as one passed to open(); the identifier appearing anywhere but its own assignment is
        # the evidence that the module uses it.
        for name, value in consts.items():
            if not value.endswith('.json'):
                continue
            uses = sum(1 for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == name)
            if uses > 1:
                entry = found.setdefault(os.path.basename(value), {'readers': [], 'writers': [], 'paths': set()})
                entry['paths'].add(value)
                if rel not in entry['readers']:
                    entry['readers'].append(rel)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fname = node.func.id if isinstance(node.func, ast.Name) else (
                node.func.attr if isinstance(node.func, ast.Attribute) else '')
            if fname == 'open':
                names = _names(node.args[0], consts) if node.args else []
                mode = ''
                if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                    mode = str(node.args[1].value)
                kind = 'writers' if 'w' in mode or 'a' in mode else 'readers'
            elif fname in WRITERS:
                names = _names(node.args[0], consts) if node.args else []
                kind = 'writers'
            elif fname in ATOMIC_MOVES:
                names = _names(node.args[1], consts) if len(node.args) > 1 else []
                kind = 'writers'
            else:
                names = []
                kind = None
            raw = None
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                raw = node.args[0].value
            for name in names:
                entry = found.setdefault(name, {'readers': [], 'writers': [], 'paths': set()})
                if raw:
                    entry['paths'].add(raw)
                if rel not in entry[kind]:
                    entry[kind].append(rel)
    return found, len(scripts)


def _tree_files(root=ROOT):
    """Every file name in the repo, whatever directory it sits in.

    The first version of this checked `name`, `scripts/name` and `data/name` only, and called 38 files dead that were
    committed under `pipeline/` and `health/` - a counter that does not look at the whole tree reports its own blind
    spot as a finding, which is the same defect it exists to catch (measured 2026-12-11: `pipeline/channel_rights.json`
    and `pipeline/commentator_fill.json` were both called dead while committed).
    """
    out = set()
    for dirpath, dirnames, names in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ('.git', '__pycache__', 'node_modules')]
        out.update(names)
    return out


def _looks_like_a_file(name):
    """A string a build could open: a plain path ending in .json, not a regex fragment or a sentinel name."""
    if any(ch in name for ch in '()[]*+?|^$\\'):
        return False
    return name.endswith('.json') and not name.startswith('__')


RUNTIME_PREFIXES = ('/tmp', '/downloads', 'http://', 'https://')


def _is_runtime_path(entry, name=''):
    """A path a run reads or writes, not a file the repo is supposed to hold: `/tmp`, `/downloads`, a url.

    Owner 2026-12-11 (parent): a counter that calls a working file dead is worse than no counter, and a counter that
    decides by the file NAME cannot tell `/downloads/crests_map.json` from a path in the tree - the first version of
    this test read the name and got 12 of 14 wrong. The answer is in the literals the script wrote, so the scan keeps
    them and this asks those: a name whose every literal is a scratch path or a url is a runtime path, and a name
    that is also written as a plain relative path is not.
    """
    paths = {p for p in (entry or {}).get('paths') or () if p}
    if not paths:
        return False
    if any(' ' in p for p in paths):
        return True
    return all(p.startswith(RUNTIME_PREFIXES) for p in paths)


def _writer_function(name, root=ROOT):
    """A function whose name carries this file's stem, when the scan could not attribute the write to a module.

    `team_blocks_unread.json` is written by `write_team_blocks_unread()` through `path or UNREAD_FILE`, a shape the
    scanner does not follow, so the file is neither a dead reference nor an orphan it can name. It is counted as a
    writer the scan has not followed, and the pointer is printed rather than the file being called dead.
    """
    stem = name[:-5] if name.endswith('.json') else name
    stem = os.path.basename(stem).replace('-', '_')
    want = {'write_' + stem, 'save_' + stem, stem}
    import ast
    for dirpath, _d, names in os.walk(os.path.join(root, 'scripts')):
        for n in names:
            if not n.endswith('.py'):
                continue
            try:
                tree = ast.parse(open(os.path.join(dirpath, n), encoding='utf-8', errors='replace').read())
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name in want:
                    return os.path.relpath(os.path.join(dirpath, n), root) + ':' + node.name
    return None


def _in_tree(name, root=ROOT, files=None):
    """Whether this file exists in the repo at all: a path that names nothing is a dead reference, not an orphan."""
    files = _tree_files(root) if files is None else files
    return name in files or os.path.basename(name) in files


def curated_inputs(root=ROOT):
    """The .json files kept by hand under data/: inputs, not evidence a lane is supposed to produce."""
    out = set()
    base = os.path.join(root, 'data')
    for dirpath, _dirnames, names in os.walk(base):
        out.update(n for n in names if n.endswith('.json'))
    return out


def writer_module(name, root=ROOT):
    """The module that most likely produces this file, by the name it builds: `match_live.json` -> a live module.

    A guess by filename is a pointer, not proof: it is here so a file written through a helper names the lane that
    writes it instead of saying "unknown", and the reader can open that module and check.
    """
    stem = name[:-5]
    words = [w for w in re.split(r'[^a-z0-9]+', stem.lower()) if w and w not in ('json',)]
    best = None
    for dirpath, dirnames, names in os.walk(os.path.join(root, 'scripts')):
        dirnames[:] = [d for d in dirnames if d != '__pycache__']
        for fn in names:
            if not fn.endswith('.py'):
                continue
            base = fn[:-3]
            score = sum(1 for w in words if w in base)
            if score and (best is None or score > best[0]):
                best = (score, os.path.join(os.path.relpath(dirpath, root), fn).replace(os.sep, '/'))
    return best[1] if best else 'unknown'


def report(root=ROOT):
    """(files with readers and no writer, hand-written ones, how many scripts were scanned)."""
    found, scanned = scan(root)
    inputs = curated_inputs(root)
    orphans, hand, dead, runtime, writer_unseen = {}, {}, {}, {}, {}
    files = _tree_files(root)
    for name, entry in found.items():
        if not entry['readers'] or entry['writers']:
            continue
        if name in inputs or name == '.json':
            continue          # a curated input under data/, or a fragment of a built path
        if name in HAND_WRITTEN:
            hand[name] = entry
        elif not _looks_like_a_file(name):
            entry['writer_module'] = None
            continue
        elif _is_runtime_path(entry, name):
            entry['writer_module'] = None
            runtime[name] = entry
        elif _in_tree(name, root, files):
            entry['writer_module'] = writer_module(name, root)
            orphans[name] = entry
        else:
            fn = _writer_function(name, root)
            entry['writer_module'] = fn
            if fn:
                writer_unseen[name] = entry
            else:
                dead[name] = entry
    return orphans, hand, dead, scanned, runtime, writer_unseen


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--root', default=ROOT)
    args = ap.parse_args(argv)
    orphans, hand, dead, scanned, runtime, writer_unseen = report(args.root)
    if args.json:
        print(json.dumps({'scanned_scripts': scanned,
                          'candidates': len([k for k, v in orphans.items() if v.get('writer_module') in (None, 'unknown')]),
                          'writers_via_helper': len(orphans),
                          'dead_paths_removed': len(dead),
                          'runtime_paths': sorted(runtime),
                          'writers_not_followed': {k: v.get('writer_module') for k, v in sorted(writer_unseen.items())},
                          'hand_written_and_declared': len(hand),
                          'orphans': {k: {'readers': v['readers'], 'writer_module': v.get('writer_module')}
                                      for k, v in sorted(orphans.items())},
                          'dead_paths': sorted(dead),
                          'hand_written': {k: v['readers'] for k, v in sorted(hand.items())}},
                         ensure_ascii=False, indent=1))
        return 0 if not [k for k, v in orphans.items() if v.get('writer_module') in (None, 'unknown')] else 1
    print('scripts scanned: %d' % scanned)
    unknown = {k: v for k, v in orphans.items() if v.get('writer_module') in (None, 'unknown')}
    print('candidates %d · writers_via_helper %d · dead_paths_removed %d · runtime_paths %d · writers_not_followed %d'
          % (len(unknown), len(orphans) - len(unknown), len(dead), len(runtime), len(writer_unseen)))
    for name, entry in sorted(writer_unseen.items()):
        print('  writer not followed: %-28s %s' % (name, entry.get('writer_module')))
    for name, entry in sorted(orphans.items()):
        print('  %-34s writer: %-34s read by %s' % (name, entry.get('writer_module'), ', '.join(entry['readers'])))
    if dead:
        print('dead paths (named by a script, present in no tree): %s' % ', '.join(sorted(dead)))
    print('hand-written and declared: %d' % len(hand))
    for name, entry in sorted(hand.items()):
        print('  %-40s read by %s' % (name, ', '.join(entry['readers'])))
        print('  %-40s why: %s' % ('', HAND_WRITTEN.get(name) or 'NOT RECORDED - a name with no reason'))
    return 0 if not unknown else 1


if __name__ == '__main__':
    sys.exit(main())
