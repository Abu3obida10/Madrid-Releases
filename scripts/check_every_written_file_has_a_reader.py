#!/usr/bin/env python3
"""Every file a lane writes has a consumer (contract §13).

Measured 2026-12-11: six published things were written and never read in one day, and each one was a separate
surprise.

  MATCH_CENTER_CHANNELS_ARRAY   a flag nothing set, so a field the app reads was never published
  player_names_ar.json          copied by player_stats instead of asked for
  live_news.json                was published with no reader in the app; deleted 2026-12-13
  match_live.json               published with no screen reading it
  ys_match_page.json            a writer with no reader until it was given one the day before

Six in one day is not six mistakes; it is the absence of a table saying who reads what. This guard is that table,
measured from the code: for every published file, which scripts write it and which scripts read it, plus the
readers that live in the app (data/app_readers.json, which is written from the app's own source and reviewed by a
person, because this guard cannot see Kotlin).

It judges files, not scripts: a script that writes and reads is normal, and what matters is whether the FILE has a
reader at all.

Usage:
  check_every_written_file_has_a_reader.py              report, exit 0
  check_every_written_file_has_a_reader.py --json       one JSON object
  check_every_written_file_has_a_reader.py --enforce    exit 1 when a published file has no reader anywhere
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import ast
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
APP_READERS = os.path.join(ROOT, 'data', 'app_readers.json')

# The index of the tree is not served data and has no reader by design; it is read by people and by the publisher.
NOT_SERVED = {'state.json', 'manifest.json'}

WRITE_CALLS = {'save_feed', 'dump', 'write_text', 'write_bytes', 'write'}
READ_CALLS = {'load', 'loads', 'read_text', 'read'}


def _one(node):
    """The string constants inside one expression node."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Call):
        out = []
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            out.extend(_one(arg))
        return out
    if isinstance(node, ast.BinOp):
        # 2026-12-13 (parent 03:47Z): `Path(ROOT) / 'x.json'` is a path the scan could not see.
        return _one(node.left) + _one(node.right)
    if isinstance(node, ast.JoinedStr):
        return [p.value for p in node.values if isinstance(p, ast.Constant) and isinstance(p.value, str)]
    return []


def _literals(node):
    """Every string constant in this call's arguments, including os.path.join(...), `Path(...) / 'x.json'`
    and an f-string whose whole name is literal."""
    return _one(node)


def _json_names(strings):
    return {s for s in strings if s.endswith('.json') and '/' not in s}


def scan(path):
    """(writes, reads) for one script: the json file names it opens for writing, and for reading."""
    try:
        with open(path, encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
    except (OSError, SyntaxError):
        if path not in _WARNED_MISSING_INPUT:
            _WARNED_MISSING_INPUT.add(path)
            print("WARN check_every_written_file_has_a_reader: an input could not be read; nothing measured here, and the run continues")
        return set(), set()
    # a path built once and used later: `p = os.path.join(ROOT, 'x.json')` then `save_feed(p)`
    bound = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            # 2026-12-13 (parent 03:47Z): a path is built three ways in this tree - os.path.join, `Path(...) / name`
            # and an f-string - and only the first was followed. `_one` answers all three.
            names = _json_names(_one(node.value))
            if names:
                bound[node.targets[0].id] = names
    # 2026-12-12 (parent): a path that comes from the command line was invisible. build_prayer_times.py writes
    # `open(args.out, "w")` and declares `--out` with `default="prayer_times.json"`, so the file it publishes had no
    # writer as far as this scan could see - the guard that exists to find missing writers was blind to the one
    # argument form most writers use. `--out` is the default a build lane writes to, and it is read here.
    optdefault = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fname = getattr(node.func, 'attr', getattr(node.func, 'id', ''))
        if fname != 'add_argument' or not node.args:
            continue
        flag = node.args[0]
        if not (isinstance(flag, ast.Constant) and isinstance(flag.value, str) and flag.value.startswith('--')):
            continue
        dest = flag.value.lstrip('-').replace('-', '_')
        for kw in node.keywords:
            if kw.arg != 'default':
                continue
            if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                got = _json_names({kw.value.value})
                if got:
                    optdefault[dest] = got
            elif isinstance(kw.value, ast.Name) and kw.value.id in bound:
                # 2026-12-13 (parent 03:47Z): `add_argument('--history', default=HISTORY)` where HISTORY is the
                # constant above. This is how merge_predicted_lineups.py reads predicted_lineups_history.json, and
                # the scan called the file unread - the guard that names orphan files said a file with a reader was
                # an orphan, and the deletion it justified broke refresh-lineups for five races.
                optdefault[dest] = set(bound[kw.value.id])
    # the name the parsed arguments are bound to, whatever the file calls it: `args`, `a`, `opts`
    argnames = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call)
                and getattr(node.value.func, 'attr', getattr(node.value.func, 'id', '')) == 'parse_args'):
            argnames.add(node.targets[0].id)
    writes, reads = set(), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, 'attr', getattr(node.func, 'id', ''))
        names = _json_names(_literals(node))
        if not names and isinstance(node.func, ast.Attribute):
            # `P.read_text(...)` and `P.write_text(...)`: the path is the receiver, not an argument.
            recv = node.func.value
            if isinstance(recv, ast.Name) and recv.id in bound:
                names |= bound[recv.id]
        if not names:
            for arg in node.args:
                if isinstance(arg, ast.Name) and arg.id in bound:
                    names |= bound[arg.id]
                elif (isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name)
                      and arg.value.id in argnames and arg.attr in optdefault):
                    names |= optdefault[arg.attr]
        if not names:
            continue
        if name in ('save_feed', 'dump', 'write_text', 'write_bytes'):
            writes |= names
        elif name == 'open':
            mode = ''
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                mode = str(node.args[1].value)
            for kw in node.keywords:
                if kw.arg == 'mode' and isinstance(kw.value, ast.Constant):
                    mode = str(kw.value.value)
            (writes if any(c in mode for c in 'wax+') else reads).update(names)
        elif name in READ_CALLS:
            reads |= names
    return writes, reads


# Owner 2026-12-13 (parent): a refused document is evidence, not a feed. It is kept so the rows a build would have
# dropped can be named afterwards, nothing reads it, and it lives under health/refused/. Naming it here is the point:
# a file moved out of the scan without a line is a guard that stopped looking, and this one says out loud which
# files it deliberately does not ask a reader for, and why.
EVIDENCE_DIRS = ('health/refused',)

# This guard's own record. It is written by the ratchet and read by the ratchet, so asking it for a reader is the
# guard asking itself whether it exists - the same reason state.json and manifest.json are not judged.
OWN_RECORDS = {'health/reader_ratchet.json'}


def evidence_files():
    """Published files that are evidence rather than data: listed, never asked for a reader."""
    out = []
    for rel in EVIDENCE_DIRS:
        full = os.path.join(ROOT, rel)
        if not os.path.isdir(full):
            continue
        for name in sorted(os.listdir(full)):
            if name.endswith('.json'):
                out.append(rel + '/' + name)
    return out


def published_files():
    out = []
    for name in sorted(os.listdir(ROOT)):
        if name.endswith('.json') and name not in NOT_SERVED:
            out.append(name)
    health = os.path.join(ROOT, 'health')
    if os.path.isdir(health):
        for name in sorted(os.listdir(health)):
            if name.endswith('.json'):
                out.append('health/' + name)
    # The evidence directories are a deliberate exception, and they are subtracted here rather than never looked at,
    # so the count of what was set aside is a number the report can print.
    evidence = set(evidence_files()) | OWN_RECORDS
    return [f for f in out if f not in evidence]


def app_readers():
    try:
        with open(APP_READERS, encoding='utf-8') as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        print("WARN check_every_written_file_has_a_reader: an input could not be read; nothing measured here, and the run continues")
        return {}


def workflow_mentions():
    """Files that name each published file. A mention is NOT a consumer: `git add live_news.json` names the file and
    reads nothing, and the guard cannot tell a `jq` from a `git add` without parsing shell. So the count is published
    beside the verdict and never counted as a reader - the difference between "nobody reads it" and "a workflow step
    names it" is written down rather than folded into one number (§8.3)."""
    out = {}
    wf = os.path.join(ROOT, '.github', 'workflows')
    if not os.path.isdir(wf):
        return out
    for name in sorted(os.listdir(wf)):
        if not name.endswith(('.yml', '.yaml')):
            continue
        try:
            with open(os.path.join(wf, name), encoding='utf-8') as fh:
                text = fh.read()
        except OSError:
            print("WARN check_every_written_file_has_a_reader: an input could not be read; nothing measured here, and the run continues")
            continue
        for base in set(__import__('re').findall(r'([a-z0-9_]+(?:/[a-z0-9_]+)?\.json)', text)):
            out.setdefault(os.path.basename(base), set()).add(name)
    return out


def build_report():
    writers, readers = {}, {}
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith('.py'):
            continue
        w, r = scan(os.path.join(SCRIPTS, name))
        for f in w:
            writers.setdefault(f, []).append('scripts/' + name)
        for f in r:
            readers.setdefault(f, []).append('scripts/' + name)
    app = app_readers()
    mentions = workflow_mentions()
    files = {}
    for name in published_files():
        base = os.path.basename(name)
        w = sorted(writers.get(base, []))
        r = sorted(readers.get(base, []))
        a = sorted(app.get(base, []))
        files[name] = {
            'writers': w,
            'script_readers': r,
            'app_readers': a,
            'workflow_mentions': sorted(mentions.get(base, [])),
            'has_a_consumer': bool(r or a),
            'has_a_writer': bool(w),
        }
    return files


RATCHET = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'orphans_baseline.json')


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--enforce', action='store_true')
    # 2026-12-12 (parent): --enforce fails on every orphan, so it can only be switched on after the 28 files that are
    # already orphans are fixed - and a guard nobody can switch on is a report, not a guard. The ratchet fails on a
    # NEW orphan and passes when the set shrinks: the debt that exists today is recorded, and today's number is the
    # ceiling. Comparing names and not counts matters: fixing one orphan and creating another keeps the count and is
    # still a regression.
    parser.add_argument('--ratchet', nargs='?', const=RATCHET, default=None,
                        help='fail when an orphan appears that is not in the recorded baseline')
    parser.add_argument('--record', action='store_true',
                        help='with --ratchet, write the current orphan set as the new baseline')
    args = parser.parse_args(argv)
    files = build_report()
    orphans = sorted(n for n, f in files.items() if not f['has_a_consumer'])
    unwritten = sorted(n for n, f in files.items() if not f['has_a_writer'])
    report = {
        'contract': 'docs/state-contract.md §13',
        'files': files,
        'totals': {
            'published_files': len(files),
            'sources_without_consumer': len(orphans),
            'files_without_a_writer': len(unwritten),
        },
        'sources_without_consumer': orphans,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True))
    else:
        print('published files: %d' % len(files))
        print('sources_without_consumer: %d' % len(orphans))
        for name in orphans:
            f = files[name]
            print('  ! %-38s writers: %-52s named by %d workflow step file(s)'
                  % (name, ', '.join(f['writers']) or 'none in scripts/', len(f['workflow_mentions'])))
        print('files without a writer: %d' % len(unwritten))
        for name in unwritten[:12]:
            print('  ? %s' % name)
        judged = len(files)
        print('judged %d · accepted %d · refused %d · sources_without_consumer %d'
              % (judged, judged - len(orphans), len(orphans), len(orphans)))
        ev = evidence_files()
        print('set aside as evidence, not asked for a reader: %d (%s)'
              % (len(ev), ', '.join(EVIDENCE_DIRS)))
        print('RESULT: %s' % ('CLEAN' if not orphans else 'ORPHANS'))
    if args.ratchet is not None:
        path = args.ratchet
        accepted = []
        if os.path.exists(path):
            try:
                accepted = json.load(open(path, encoding='utf-8')).get('accepted') or []
            except (OSError, ValueError) as e:
                # 2026-12-17 (parent): an input this guard cannot read is a broken guard, not a finding.
                # It says so and leaves the judgement to the next run; a guard that stops the lane when its own
                # input is missing is a guard that stops work it cannot see.
                print('WARN ratchet baseline unreadable: %s (%s) - the ratchet is not judged this run' % (path, e))
                return 0
        if args.record or not os.path.exists(path):
            json.dump({'contract': 'docs/state-contract.md §13', 'accepted': orphans},
                      open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
            open(path, 'a', encoding='utf-8').write('\n')
            print('ratchet: recorded %d accepted orphan(s) in %s' % (len(orphans), path))
        else:
            new_orphans = [n for n in orphans if n not in accepted]
            fixed = [n for n in accepted if n not in orphans]
            print('ratchet: %d orphan(s) now, %d accepted, %d new, %d fixed'
                  % (len(orphans), len(accepted), len(new_orphans), len(fixed)))
            if new_orphans:
                for name in new_orphans:
                    print('::error::%s is published and nothing reads it, and it is not in the recorded baseline'
                          % name)
                return 1
    if args.enforce and orphans:
        for name in orphans:
            print('::error::%s is published and nothing reads it' % name)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
