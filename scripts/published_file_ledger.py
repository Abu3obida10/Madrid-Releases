"""One table for every published file: who writes it, who reads it, when it was last written, and its state.

Owner 2026-12-12 (parent): fifteen published files stood still at once, and three different causes turned up - a guard
failing on a file that was never published by decision, a guard failing on a file with no writer at all, and a step
that wrote a file and never `git add`ed it. The three are one question asked three ways: who writes the file, who
reads it, and what happens when one of them is missing. This builds the table from what the repo already records, and
the rule it enforces is the file's own docstring in docs/published-file-rule.md:

  every published file carries a writer, a reader and a state; a file with no writer or no reader is ARCHIVED by the
  rule, not left to stall a guard.

A state is recorded, never inferred away: a file is `archived` because `data/published_file_states.json` says so, and
`stalled` because the last write is older than the threshold. Nothing here deletes a file.

usage: published_file_ledger.py [--json] [--audit-add] [--days 3]
"""
import argparse
import ast
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
STATES = os.path.join(ROOT, 'data', 'published_file_states.json')
APP_READERS = os.path.join(ROOT, 'data', 'app_readers.json')
EVIDENCE = os.path.join(ROOT, 'scripts', 'served_readers_evidence.json')


def served_files():
    """Every path the worker is expected to serve: the served list plus the two reader records."""
    out = set()
    src = open(os.path.join(HERE, 'check_served.py'), encoding='utf-8').read()
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', '') == 'FEEDS' for t in node.targets):
            for elt in node.value.elts:
                first = elt.elts[0]
                if isinstance(first, ast.Constant):
                    out.add(first.value)
    for path in (APP_READERS, EVIDENCE):
        try:
            doc = json.load(open(path, encoding='utf-8'))
        except (OSError, ValueError):
            continue
        out.update(k for k in (doc.get('files') or doc) if isinstance(k, str) and k.endswith('.json'))
    return out


def recorded_states():
    try:
        doc = json.load(open(STATES, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in (doc.get('files') or {}).items()}


def workflow_text():
    out = {}
    if not os.path.isdir(WORKFLOWS):
        return out
    for name in sorted(os.listdir(WORKFLOWS)):
        if name.endswith(('.yml', '.yaml')):
            out[name] = open(os.path.join(WORKFLOWS, name), encoding='utf-8').read()
    return out


def staged(text):
    """The pathspecs a workflow stages, from its `git add` lines.

    `git add -A` stages everything, so a workflow that runs it stages every file it writes; the first version read only
    explicit names and reported files that `-A` had already staged.
    """
    out = set()
    for line in text.split('\n'):
        if 'git add' not in line or line.lstrip().startswith('#'):
            continue
        if re.search(r"git add (-A|\.|-A -- \.)", line):
            out.add('*')
        out.update(re.findall(r"[\w./-]+\.json", line))
    return out


def excluded(text, name):
    """A workflow that stages with `-A` and then excludes this file on purpose has not missed it."""
    return bool(re.search(r"\(exclude\)%s" % re.escape(name), text))


def executed(text):
    """The workflow's shell, not the whole file: a script named in a comment or in a `paths:` filter is not run.

    2026-12-12 (parent): `--audit-add` read every line of the file, so feed-gate "ran" channel_merge.py because a
    comment said `330850df3 rewrote match_channels.json outside channel_merge.py`, and identity-rule "ran"
    fill_channels_from_centre.py because that name is a trigger path. Both were reported to the owner as a lane that
    writes a file and never stages it, and both lanes write neither. The question is what the lane executes, so only
    `run:` blocks are read and comments are dropped. A script named in a `paths:`, `env:` or `SKIP` block is data
    about the lane, never a command it runs.
    """
    out, inside = [], None
    for line in text.replace('\\\n', ' ').split('\n'):
        stripped = line.lstrip()
        if not stripped or stripped.startswith('#'):
            continue
        indent = len(line) - len(stripped)
        m = re.match(r'\s*(?:- )?run:\s*(.*)$', line)
        if m:
            rest = m.group(1).strip()
            if rest[:1] in ('|', '>'):
                inside = indent
            else:
                out.append(rest.split(' #')[0])
                inside = None
            continue
        if inside is not None:
            if indent > inside:
                out.append(line.split(' #')[0])
            else:
                inside = None
    return '\n'.join(out)


def restored(text, name):
    """A lane that puts the file back has decided not to publish it, and wrote that decision in the file.

    kickoff-reread reads match_channels.json, corrects a kickoff into it, and then `git checkout -- match_channels.json`
    because one lane publishes that file and the correction travels in match_center.json instead. That is a decision
    with a reason above it, not a missing `git add`, and the audit reported it as one for a day.
    """
    return bool(re.search(r'git\s+(?:checkout\s+--|restore\s+(?:--source=\S+\s+)?)[^\n]*%s' % re.escape(name), text))


def commits(shell):
    """Whether the lane publishes anything at all. A lane that commits nothing cannot leave a write out of a commit."""
    return 'git commit' in shell or 'push.sh' in shell


def writer_for(name, flows, scripts, scanned=None):
    """(writer, how) from the workflow that stages it, else the script the AST scan sees writing it.

    A regex over `open(...)` missed every writer that builds its path in a constant (`OUT = os.path.join(...)`;
    `json.dump(doc, open(OUT, 'w'))`), which is most of them, so the table called nine written files "no_writer".
    `files_read_without_writer.scan` already answers this question by AST, and this asks it rather than guessing twice.
    """
    for flow, text in flows.items():
        if name in staged(text) and name in text:
            return flow, 'stages it'
    entry = (scanned or {}).get(name) or {}
    writers = entry.get('writers') or []
    if writers:
        return writers[0], 'the AST scan sees it opened for writing'
    for rel in scripts:
        if re.search(r"%s[^\n]*open\([^)]*['\"][wa]" % re.escape(name), scripts[rel]):
            return rel, 'opens it for writing'
    return None, None


def readers_for(name, app, evidence, scripts, scanned=None):
    out = []
    for src in app.get(name) or []:
        out.append(('app', src))
    ev = (evidence.get('files') or {}).get(name) or {}
    if ev.get('app_reads'):
        out.append(('app', 'served_readers_evidence.json'))
    for r in ev.get('readers') or []:
        out.append(('script', r.get('path')))
    for rel in ((scanned or {}).get(name) or {}).get('readers') or []:
        out.append(('script', rel))
    for rel, text in scripts.items():
        if rel in (r[1] for r in out):
            continue
        if re.search(r"open\([^)]*%s[^)]*['\"][r]" % re.escape(name), text) or ('load(%r)' % name) in text:
            out.append(('script', rel))
    return out


def last_write(name):
    try:
        out = subprocess.run(['git', 'log', '-1', '--format=%cI', '--', name], cwd=ROOT,
                             capture_output=True, text=True, timeout=20)
        return (out.stdout or '').strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def state_of(name, writer, readers, last, recorded, days):
    if recorded.get(name):
        return recorded[name].get('state') if isinstance(recorded[name], dict) else recorded[name]
    if not writer:
        return 'no_writer'
    if not readers:
        return 'no_reader'
    if last is None:
        return 'not_in_tree'
    try:
        import datetime
        when = datetime.datetime.fromisoformat(last.replace('Z', '+00:00'))
        age = (datetime.datetime.now(datetime.timezone.utc) - when).days
    except ValueError:
        return 'unknown'
    return 'stalled' if age > days else 'live'


def audit_add(flows, scanned):
    """Workflows that run a script which writes a file, and never stage that file.

    The first version listed every `.json` named anywhere in a workflow and reported 161 - comments and read-only
    inputs counted as writes. The second read the whole file for a script name, so a comment or a trigger path made a
    lane look like a writer, and it did not know that `git checkout -- <file>` is a lane saying out loud that it will
    not publish that file: on 2026-12-12 it reported 13 and the owner spent a review on lanes that were already right.

    A finding is now: the lane commits, a script it **executes** writes the file, and the lane neither stages it, nor
    puts it back, nor excludes it by name. What the lane puts back is printed with its count, because a decision to
    discard a write is a fact about the pipeline and not a silent pass.
    """
    bad, put_back, rows = [], [], 0
    for flow, text in flows.items():
        shell = executed(text)
        if not commits(shell):
            continue
        staged_now = staged(shell)
        all_staged = '*' in staged_now
        for name, entry in scanned.items():
            writers = set(entry.get('writers') or [])
            if not writers:
                continue
            runs = {w for w in writers if w in shell or os.path.basename(w) in shell}
            if not runs:
                continue
            rows += 1
            if restored(text, name):
                put_back.append({'workflow': flow, 'file': name, 'writer': sorted(runs)[0]})
                continue
            if name in staged_now:
                continue
            if all_staged and not excluded(text, name):
                continue
            if excluded(text, name):
                bad.append({'workflow': flow, 'file': name, 'writer': sorted(runs)[0],
                            'why': 'staged with -A and then excluded by name: written every run, committed by no run'})
                continue
            if not os.path.exists(os.path.join(ROOT, name)):
                continue
            bad.append({'workflow': flow, 'file': name, 'writer': sorted(runs)[0],
                        'why': 'the workflow runs the script that writes it and no git add line stages it'})
    return bad, put_back, rows


def scanned_writers(scanned):
    out = set()
    for entry in scanned.values():
        out.update(entry.get('writers') or [])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--audit-add', action='store_true')
    ap.add_argument('--days', type=int, default=3)
    a = ap.parse_args(argv)
    flows = workflow_text()
    scripts = {}
    for dirpath, dirnames, names in os.walk(HERE):
        dirnames[:] = [d for d in dirnames if d != '__pycache__']
        for n in names:
            if n.endswith('.py'):
                rel = os.path.relpath(os.path.join(dirpath, n), ROOT)
                try:
                    scripts[rel] = open(os.path.join(dirpath, n), encoding='utf-8', errors='replace').read()
                except OSError:
                    pass
    try:
        app = json.load(open(APP_READERS, encoding='utf-8'))
    except (OSError, ValueError):
        app = {}
    try:
        evidence = json.load(open(EVIDENCE, encoding='utf-8'))
    except (OSError, ValueError):
        evidence = {}
    recorded = recorded_states()
    try:
        sys.path.insert(0, HERE)
        import files_read_without_writer as scan_tool
        scanned = scan_tool.scan(ROOT)[0]
    except Exception:
        # A missing scanner is not an empty answer. Without it the writer column falls back to a regex and
        # `--audit-add` cannot answer at all, and printing "0 writes never staged" would be the silent zero this
        # whole file exists to stop.
        scanned = {}
        print('the AST scan is not available (scripts/files_read_without_writer.py): the writer column falls back to '
              'a regex and --audit-add cannot answer', file=sys.stderr)
        if a.audit_add:
            return 2
    rows = []
    for name in sorted(served_files()):
        writer, how = writer_for(name, flows, scripts, scanned)
        readers = readers_for(name, app, evidence, scripts, scanned)
        last = last_write(name)
        rows.append({'file': name, 'writer': writer, 'writer_how': how,
                     'app_reader': any(k == 'app' for k, _ in readers),
                     'readers': sorted({r for _, r in readers if r}),
                     'last_write': last,
                     'state': state_of(name, writer, readers, last, recorded, a.days)})
    if a.audit_add:
        bad, put_back, rows = audit_add(flows, scanned)
        if a.json:
            print(json.dumps({'unstaged': bad, 'put_back_on_purpose': put_back,
                              'counts': {'unstaged': len(bad), 'put_back_on_purpose': len(put_back),
                                         'writer_and_commits_pairs': rows,
                                         'workflows': len(flows)}}, ensure_ascii=False, indent=1))
        else:
            print('writes a tracked file and never stages it: %d  (looked at %d workflows, %d file-writer pairs in a '
                  'lane that commits)' % (len(bad), len(flows), rows))
            for b in bad:
                print('  %-34s %s' % (b['workflow'], b['file']))
            print('put back on purpose, not a finding: %d' % len(put_back))
            for b in put_back:
                print('  %-34s %s  (writer %s)' % (b['workflow'], b['file'], b['writer']))
        return 1 if bad else 0
    counts = {}
    for r in rows:
        counts[r['state']] = counts.get(r['state'], 0) + 1
    if a.json:
        print(json.dumps({'files': rows, 'counts': counts, 'total': len(rows)}, ensure_ascii=False, indent=1))
        return 0
    print('%-34s %-30s %-5s %-9s %s' % ('file', 'writer', 'app', 'last', 'state'))
    for r in rows:
        print('%-34s %-30s %-5s %-9s %s' % (r['file'], (r['writer'] or '-')[:30], 'yes' if r['app_reader'] else 'no',
                                             (r['last_write'] or '-')[:9], r['state']))
    print('files %d · %s' % (len(rows), ' · '.join('%s %d' % (k, v) for k, v in sorted(counts.items()))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
