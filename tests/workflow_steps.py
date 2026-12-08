"""Read one step's shell script out of a workflow file.

Owner 2026-12-08 (parent): both push-loop tests found their step with a regex that assumed `run:` sat on the line
directly under `- name:`. A freshness guard then added an `if:` between the two, and both tests died inside
extraction - they did not fail an assertion, they stopped testing anything at all, and the loop they guard ran
unguarded for a night. A regex that silently stops matching is worse than no test, because the green it leaves
behind is not green.

This reads the step the way the file is actually written: find the step by its name, then take its `run: |` block
up to the first line that is not indented inside it, whatever keys sit in between and in whatever order they come.
No YAML dependency - the only rule it leans on is the block scalar's own indentation.
"""


def step_script(path, name):
    """The shell body of the step called `name` in the workflow at `path`: dedented, trailing newline."""
    with open(path, encoding='utf-8') as fh:
        lines = fh.read().splitlines()
    head = '- name: %s' % name
    starts = [i for i, ln in enumerate(lines) if ln.strip() == head]
    if len(starts) != 1:
        raise AssertionError('%s: expected one step named %r, found %d' % (path, name, len(starts)))
    i = starts[0]
    step_indent = len(lines[i]) - len(lines[i].lstrip())
    j = i + 1
    while j < len(lines):
        ln = lines[j]
        if ln.strip() and (len(ln) - len(ln.lstrip())) <= step_indent:
            break  # the step ended before any run block: a step with no script, or the next step
        if ln.strip() == 'run: |':
            break
        j += 1
    if j >= len(lines) or lines[j].strip() != 'run: |':
        raise AssertionError('%s: the step %r carries no `run: |` block' % (path, name))
    body, k, body_indent = [], j + 1, None
    while k < len(lines):
        ln = lines[k]
        if not ln.strip():
            body.append('')
            k += 1
            continue
        ind = len(ln) - len(ln.lstrip())
        if body_indent is None:
            if ind <= step_indent:
                break
            body_indent = ind
        if ind < body_indent:
            break
        body.append(ln[body_indent:])
        k += 1
    while body and not body[-1]:
        body.pop()
    return '\n'.join(body) + '\n'


def command_lines(body):
    """The lines of a step body that actually run something: comments and blank lines dropped.

    Owner 2026-12-08: the order tests used `text.index('scripts/x.py')` on the raw workflow, which a comment naming
    the script satisfies just as well as the line that runs it. A comment cannot run a script, so it is not evidence
    of order, and the only lines that count are the ones bash would execute.
    """
    return [ln for ln in (body or '').splitlines() if ln.strip() and not ln.lstrip().startswith('#')]


def steps(path):
    """Every step of every job in the workflow at `path`, with the keys that decide whether it runs.

    Owner 2026-12-08 (parent): step_script() can find a step it is told the name of, which is not the same as
    knowing that it can find every step. A reader that quietly stops matching one step is the failure this module
    exists to prevent, so this returns the whole list and test_workflow_steps_execute.py compares it against the
    file. Each entry: job, line, name, id, uses, if_ (the condition as written), run (the shell body or None).
    """
    with open(path, encoding='utf-8') as fh:
        lines = fh.read().splitlines()

    def ind(ln):
        return len(ln) - len(ln.lstrip())

    out, job, in_jobs = [], None, False
    i = 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if s == 'jobs:':
            in_jobs = True
            i += 1
            continue
        if in_jobs and ind(ln) == 0 and s and not s.startswith('#'):
            in_jobs = False
        if in_jobs and ind(ln) == 2 and s.endswith(':') and not s.startswith('-'):
            job = s[:-1]
            i += 1
            continue
        if job and ind(ln) >= 6 and s.startswith('- ') and ('name:' in s or 'uses:' in s or 'run:' in s
                                                            or 'id:' in s or s == '-'):
            step = {'job': job, 'line': i + 1, 'name': None, 'id': None, 'uses': None, 'if_': None, 'run': None}
            out.append(step)
            head = s[2:].strip()
            for key in ('name', 'uses', 'id'):
                if head.startswith(key + ':'):
                    step[key] = head[len(key) + 1:].strip().strip('"\'')
            i += 1
            continue
        if out and job and ind(ln) >= 8 and s:
            cur = out[-1]
            if s.startswith('name:') and cur['name'] is None:
                cur['name'] = s[5:].strip().strip('"\'')
            elif s.startswith('id:') and cur['id'] is None:
                cur['id'] = s[3:].strip()
            elif s.startswith('if:') and cur['if_'] is None:
                cur['if_'] = s[3:].strip()
            elif s.startswith('uses:') and cur['uses'] is None:
                cur['uses'] = s[5:].strip()
            elif s in ('run: |', 'run: >'):
                body, j, base = [], i + 1, None
                while j < len(lines):
                    b = lines[j]
                    if not b.strip():
                        body.append('')
                        j += 1
                        continue
                    if base is None:
                        if ind(b) <= ind(ln):
                            break
                        base = ind(b)
                    if ind(b) < base:
                        break
                    body.append(b[base:])
                    j += 1
                while body and not body[-1]:
                    body.pop()
                cur['run'] = '\n'.join(body)
                i = j
                continue
            elif s.startswith('run:') and cur['run'] is None:
                cur['run'] = s[4:].strip()
        i += 1
    return out
