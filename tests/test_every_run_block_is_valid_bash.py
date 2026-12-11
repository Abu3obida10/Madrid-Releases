"""Every `run:` block in every workflow is valid bash, and no line is a bare python module path.

Owner 2026-12-11 (parent), after three workflow edits in one day produced valid YAML and broken bash and every check
in the chain passed them. `yaml.safe_load` parses them because YAML does not care what the script says; `bash -n` says
fine for the shape that actually bit, because

    tests.test_one_lane_publishes_match_channels

on its own line is syntactically perfect shell - a word, in command position, valid - and it fails only at runtime,
with "command not found", in the success branch of a push, which is the one place a lane is most likely to be believed.

So there are two tests and they cover different halves of the class:

  * `bash -n` over every extracted block catches the syntax half: an unquoted `$`, a stray `&&`, a heredoc that
    swallows the rest of the block. It never lies and it is cheap.
  * the bare-module lint catches the half no parser sees: a dotted python module path sitting alone where a command
    belongs. That is what a name looks like when it has escaped its sentence.

The extraction dedents each block the way YAML does. Without that, a heredoc's closing delimiter keeps its
indentation and `bash -n` reports an unterminated heredoc that does not exist - which is how this test's first draft
accused the publisher lane of a syntax error it never had.
"""
import glob
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')

BLOCK = re.compile(r'^(\s*)(?:-\s+)?run:\s*(\||>|-)?\s*(.*)$')
HEREDOC = re.compile(r'<<-?\s*[\'"]?([A-Za-z_][A-Za-z0-9_]*)[\'"]?')
MODULE_LINE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$')


def run_blocks(text):
    """Every `run:` body in a workflow, dedented the way YAML dedents a block scalar."""
    out = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = BLOCK.match(lines[i])
        if not m:
            i += 1
            continue
        indent, style, inline = len(m.group(1)), m.group(2), m.group(3)
        if style not in ('|', '>', '|-', '>-'):
            out.append(inline)
            i += 1
            continue
        body = []
        i += 1
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                body.append('')
                i += 1
                continue
            if len(line) - len(line.lstrip()) <= indent:
                break
            body.append(line)
            i += 1
        cuts = [len(b) - len(b.lstrip()) for b in body if b.strip()]
        cut = min(cuts) if cuts else 0
        out.append('\n'.join(b[cut:] if len(b) >= cut else b for b in body))
    return out


def bare_module_lines(block):
    """Lines that are nothing but a dotted module path, outside every heredoc and every continuation.

    Two exclusions, both learned from the tree rather than imagined. A heredoc body is python, not shell, so a dotted
    word in it is a value. And a line that continues the previous one with a backslash is an argument to a command
    that started earlier - `python3 scripts/run_tests.py \` followed by three module names is the ordinary way this
    repo writes a suite, and flagging the last of them would have failed cycle-stamp and publish-integrity for a
    construct they get right.
    """
    out = []
    inside = None
    continued = False
    for n, line in enumerate(block.splitlines(), 1):
        stripped = line.strip()
        if inside:
            if stripped == inside:
                inside = None
            continue
        m = HEREDOC.search(line)
        if m:
            inside = m.group(1)
            continued = line.rstrip().endswith('\\')
            continue
        if not continued and MODULE_LINE.match(stripped):
            out.append((n, stripped))
        continued = line.rstrip().endswith('\\')
    return out


def workflows():
    return sorted(glob.glob(os.path.join(WORKFLOWS, '*.yml')))


class EveryRunBlockIsValidBash(unittest.TestCase):
    def test_every_block_parses(self):
        offenders = []
        for path in workflows():
            with open(path, encoding='utf-8') as fh:
                for block in run_blocks(fh.read()):
                    # a GitHub expression is not shell; it is substituted before the shell ever sees the line
                    script = re.sub(r'\$\{\{[^}]*\}\}', 'EXPR', block)
                    with tempfile.NamedTemporaryFile('w', suffix='.sh', delete=False) as fh2:
                        fh2.write(script)
                    try:
                        r = subprocess.run(['bash', '-n', fh2.name], capture_output=True, text=True)
                    finally:
                        os.unlink(fh2.name)
                    if r.returncode != 0:
                        first = (r.stderr or '').strip().splitlines()
                        offenders.append('%s: %s' % (os.path.basename(path), first[0] if first else 'bash -n failed'))
        self.assertEqual(offenders, [], 'these run blocks are not valid bash:\n' + '\n'.join(offenders))

    def test_no_line_is_a_bare_module_path(self):
        offenders = []
        for path in workflows():
            with open(path, encoding='utf-8') as fh:
                for block in run_blocks(fh.read()):
                    for n, line in bare_module_lines(block):
                        offenders.append('%s: line %d of a run block is only %r'
                                         % (os.path.basename(path), n, line))
        self.assertEqual(offenders, [],
                         'a dotted module path on its own is a word in command position, so bash runs it as a '
                         'command and the step fails at runtime in whichever branch it sits in:\n'
                         + '\n'.join(offenders))

    def test_the_lint_sees_the_shape_that_bit(self):
        """The control: the exact line that shipped on main from 83c58d01 has to be caught."""
        block = ('if PUSH_CMD=\'git push origin HEAD:main\' SUITE_CMD=\'python3 scripts/run_tests.py tests.test_a\' '
                 'bash scripts/push.sh; then exit 0; fi tests.test_one_lane_publishes_match_channels\n')
        found = bare_module_lines('echo ok\n' + 'tests.test_one_lane_publishes_match_channels\n')
        self.assertEqual(found, [(2, 'tests.test_one_lane_publishes_match_channels')])
        # and a dotted word inside a heredoc body is python, not a command
        self.assertEqual(bare_module_lines("python3 - <<'PY'\nimport json\nos.path\nPY\n"), [])
        # and the last name of a continued command is an argument, not a command
        self.assertEqual(bare_module_lines('python3 scripts/run_tests.py \\\n  tests.test_a \\\n  tests.test_b\n'), [])

    def test_the_extraction_dedents_like_yaml(self):
        """Without the dedent a heredoc's closing word keeps its indentation and every heredoc looks unterminated."""
        text = ('      - name: x\n        run: |\n          A=$(python3 - <<\'PY\'\n          print(1)\n          PY\n'
                '          )\n          echo "$A"\n')
        block = run_blocks(text)[0]
        self.assertIn('\nPY\n', '\n' + block + '\n')


if __name__ == '__main__':
    unittest.main()
