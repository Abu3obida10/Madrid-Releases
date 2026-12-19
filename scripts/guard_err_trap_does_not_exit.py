"""A failing command inside `set +e` still ends the run, because the ERR trap fires whatever errexit says.

2026-12-17 (parent 11:05 Cairo): measured across the 62 workflows on main, 32 carry an ERR trap whose body ends
the shell, 10 carry `set +e`, and 5 files carried both in the shape that breaks - a bare command inside a
`set +e` block whose status is read on the next line. The `set +e` is there so the caller can read `$?` and
decide what to do; the trap ends the run before that line, so the decision never happens and the reason that gets
recorded is the trap's line number instead of the failure's own message. Measured on the scorers lane at
2026-12-17T08:55:15Z: `reason: "line 85 exited 3"`, and the four-attempt retry loop that exists for a lost race
never ran once.

`refresh-match-details.yml` documented this rule in a comment on 2026-12-12, applied the `if`/`else` fix to one
call, and left another call bare - a comment that makes a reader believe the file was fixed is worse than no
comment. So this is a guard on the SHAPE, not on the file: it scans every workflow, and a tenth file cannot carry
it next week.

The fix at each site is the one that file already documents:
    set +e                       if cmd; then rc=0; else rc=$?; fi
    cmd                    ->
    rc=$?

Exit 0 when no site matches, 1 with one line per site.
"""
import glob
import os
import re
import sys

WORKFLOW_DIR = os.path.join('.github', 'workflows')


def err_trap_exits(text):
    """A trap on ERR whose body ends the shell."""
    for m in re.finditer(r"trap\s+'([^']*)'\s*ERR", text):
        if re.search(r'\bexit\b', m.group(1)):
            return True
    return False


def bare_commands_in_set_plus_e(text):
    """Commands inside a `set +e` region that are not guarded by `if`, whose status is read right after."""
    out = []
    lines = text.split('\n')
    for i, line in enumerate(lines):
        if not re.match(r'\s*set \+e\s*$', line):
            continue
        for j in range(i + 1, min(i + 12, len(lines))):
            s = lines[j].strip()
            if re.match(r'set -e\s*$', s):
                break
            if not s or s.startswith('#'):
                continue
            if re.match(r'(if|while|until|for|case|\}|\{|elif|else|then|fi|done|trap)\b', s):
                break
            for k in range(j + 1, min(j + 3, len(lines))):
                if re.match(r'\s*[A-Za-z_][A-Za-z0-9_]*=\$\?\s*$', lines[k]):
                    out.append((j + 1, s))
                    break
            break
    return out


def scan(root='.'):
    hits = []
    for path in sorted(glob.glob(os.path.join(root, WORKFLOW_DIR, '*.yml')) +
                       glob.glob(os.path.join(root, WORKFLOW_DIR, '*.yaml'))):
        try:
            text = open(path, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        if not err_trap_exits(text):
            continue
        for line, cmd in bare_commands_in_set_plus_e(text):
            hits.append((os.path.relpath(path, root), line, cmd))
    return hits


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    root = args[0] if args else '.'
    wf_dir = os.path.join(root, WORKFLOW_DIR)
    if not os.path.isdir(wf_dir) or not (glob.glob(os.path.join(wf_dir, '*.yml')) +
                                         glob.glob(os.path.join(wf_dir, '*.yaml'))):
        # Owner 2026-12-19 (via parent): with no workflow files this scanned nothing and printed "no site" -
        # a green for a question it never asked. Nothing to scan is exit 3, not a pass.
        print('NOT MEASURED: no workflow files under %s - nothing was scanned' % wf_dir)
        return 3
    hits = scan(root)
    for path, line, cmd in hits:
        print('%s:%d: a bare command inside `set +e` while the ERR trap exits - the line that reads $? never '
              'runs: %s' % (path, line, cmd[:120]))
    if hits:
        print('err trap and set +e: %d site(s) in %d file(s)' % (len(hits), len({h[0] for h in hits})))
        return 1
    print('err trap and set +e: no site')
    return 0


if __name__ == '__main__':
    sys.exit(main())
