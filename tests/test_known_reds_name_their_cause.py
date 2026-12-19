"""A recorded red with no reason is a postponement, and the guard has to be seen saying so.

Owner 2026-12-19 (parent): each of the reds in `scripts/guards_baseline.json` carries a sentence saying
what is wrong and the lane responsible for it. This is the guard's own failure case - the same family as
`known_failures.txt`, where 96 of 104 entries had no cause written.
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_known_reds_name_their_cause as G  # noqa: E402

GOOD = {'scripts/x.py': {'rc': 1, 'measured': True, 'cause': 'the file it reads went stale', 'owner': 'centre lane'}}


def run_guard(baseline):
    """Run the guard against a written baseline, the way the lane runs it."""
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'guards_baseline.json')
    if baseline is not None:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(baseline if isinstance(baseline, str) else json.dumps(baseline))
    code = subprocess.call([sys.executable, '-c',
                            'import sys; sys.argv=["g"]; '
                            'import importlib.util as u; '
                            'spec=u.spec_from_file_location("g", %r); m=u.module_from_spec(spec); '
                            'spec.loader.exec_module(m); m.BASELINE=%r; sys.exit(m.main())'
                            % (os.path.join(ROOT, 'scripts', 'check_known_reds_name_their_cause.py'), path)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return code


def test_an_entry_with_a_cause_and_an_owner_passes():
    assert G.problems(GOOD) == []


def test_an_entry_with_no_cause_is_reported():
    entries = {'scripts/x.py': {'rc': 1, 'owner': 'centre lane'}}
    assert G.problems(entries) == [('scripts/x.py', 'no cause written')]


def test_an_entry_with_no_owner_is_reported():
    entries = {'scripts/x.py': {'rc': 1, 'cause': 'the file it reads went stale'}}
    assert G.problems(entries) == [('scripts/x.py', 'no owner named')]


def test_cause_unknown_is_not_a_cause():
    entries = {'scripts/x.py': {'rc': 1, 'cause': 'cause unknown', 'owner': 'centre lane'}}
    assert ('scripts/x.py', 'no cause written') in G.problems(entries)


def test_the_guard_exits_one_on_a_bare_entry_and_zero_on_a_full_one():
    assert run_guard({'scripts/x.py': {'rc': 1}}) == 1
    assert run_guard(GOOD) == 0


def test_the_guard_exits_three_when_it_cannot_read_the_baseline():
    assert run_guard(None) == 3
    assert run_guard('not json') == 3


def test_the_real_baseline_passes_its_own_rule_today():
    with open(os.path.join(ROOT, 'scripts', 'guards_baseline.json'), encoding='utf-8') as fh:
        entries = json.load(fh)
    assert G.problems(entries) == []
