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
