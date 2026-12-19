"""The publisher's `removed:` line must be generated from the rows the commit drops, not kept by hand.

Owner 2026-12-19 14:57 EET (parent): run 50489180097 (match-channels-file #495) was refused with
«content guard: REFUSED - 4 removal(s) that no `removed:` line declares, in 1 file(s)» for the four
2026-12-19|12:30 rows that had just kicked off. The commit carried a `removed:` line naming three keys written on
2026-12-16 - a fixed list for a file that is a working set, rebuilt every cycle. The guard was right both times;
the declaration could not name today's rows.

The line now comes from scripts/declare_the_rows_this_commit_removes.py, the tool the channels lane already uses,
so a declaration the guard cannot match is no longer possible.
"""
import os
import subprocess
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml')
TOOL = os.path.join(ROOT, 'scripts', 'declare_the_rows_this_commit_removes.py')


def _step():
    doc = yaml.safe_load(open(WORKFLOW, encoding='utf-8'))
    for step in doc['jobs']['channels-file']['steps']:
        if str(step.get('name', '')).startswith('State, commit, push'):
            return step['run']
    raise AssertionError('the publisher no longer carries a step named «State, commit, push»')


def test_the_commit_line_is_generated_by_the_shared_tool():
    body = _step()
    assert 'declare_the_rows_this_commit_removes.py' in body
    assert 'match_satellite_verified.json match_channels.json' in body or \
           ('match_satellite_verified.json' in body and 'match_channels.json' in body)
    assert 'ys:8472|ys:9826' not in body, 'the hand-written list must not come back'
    assert 'REMOVED_LINES' in body


def test_the_generated_line_names_every_row_the_commit_drops(tmp_path):
    """The four keys from run 50489180097, through the real tool, on a throwaway repo."""
    work = str(tmp_path / 'repo')
    os.makedirs(work)
    run = lambda *a, **k: subprocess.run(['git'] + list(a), cwd=work, capture_output=True, text=True, **k)
    run('init', '-q', '-b', 'main')
    run('config', 'user.name', 't')
    run('config', 'user.email', 't@invalid')
    os.makedirs(os.path.join(work, 'scripts'), exist_ok=True)
    for name in ('declare_the_rows_this_commit_removes.py', 'guard_content_not_lost.py'):
        src = os.path.join(ROOT, 'scripts', name)
        open(os.path.join(work, 'scripts', name), 'w', encoding='utf-8').write(open(src, encoding='utf-8').read())
    keys = ['2026-12-19|12:30|ys:10003|ys:8411', '2026-12-19|12:30|ys:10004|ys:8451',
            '2026-12-19|12:30|ys:8427|ys:8344', '2026-12-19|12:30|ys:9817|ys:8559',
            '2026-12-19|13:30|ys:1|ys:2']
    path = os.path.join(work, 'match_satellite_verified.json')
    open(path, 'w', encoding='utf-8').write(
        '{"matches": [%s]}\n' % ', '.join('{"match_key": "%s"}' % k for k in keys))
    run('add', '-A')
    run('commit', '-q', '-m', 'base')
    run('update-ref', 'refs/remotes/origin/main', 'HEAD')
    # the build drops the four that kicked off at 12:30
    open(path, 'w', encoding='utf-8').write('{"matches": [{"match_key": "%s"}]}\n' % keys[-1])
    out = subprocess.run([sys.executable, os.path.join(work, 'scripts', 'declare_the_rows_this_commit_removes.py'),
                          'match_satellite_verified.json', '--base', 'origin/main'],
                         cwd=work, capture_output=True, text=True)
    line = out.stdout.strip()
    assert line.startswith('removed: match_satellite_verified.json'), (line, out.stderr)
    for key in keys[:4]:
        assert key in line, (key, line)
    assert keys[-1] not in line, 'a row that is still there must not be declared removed'
