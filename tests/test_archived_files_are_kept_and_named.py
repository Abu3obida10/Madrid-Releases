"""The 27 published files with no writer that runs are recorded, not removed.

manifest.json is rebuilt from `ls -1 *.json` on every commit by refresh-stats.yml, so it cannot carry the record:
an annotation there is erased by the next commit, and its readers expect a list of names. The record lives in
scripts/archived_files.py instead, and this file holds it to the two things that matter: every archived name is
still in the tree and still in manifest.json (nothing was removed), and the guard no longer fails a lane because
the worker stopped serving a file that nothing writes.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import archived_files as A  # noqa: E402
import file_manifest_guard as G  # noqa: E402


def test_the_table_is_the_27_and_each_one_states_why():
    assert len(A.ARCHIVED) == 27, len(A.ARCHIVED)
    for name, (state, why) in A.ARCHIVED.items():
        assert state in ('none', 'manual', 'not-run'), (name, state)
        assert why and len(why) > 20, (name, why)


def test_nothing_was_removed_from_the_tree_or_the_manifest():
    manifest = json.load(open(os.path.join(ROOT, 'manifest.json'), encoding='utf-8'))
    assert isinstance(manifest, list) and all(isinstance(n, str) for n in manifest)
    for name in A.ARCHIVED:
        assert name in manifest, '%s was removed from manifest.json' % name
        assert os.path.exists(os.path.join(ROOT, name)), '%s was removed from the tree' % name


def test_split_keeps_the_two_questions_apart():
    archived, live = A.split(['team_stats.json', 'match_center.json', 'ds_cards.json'])
    assert archived == ['ds_cards.json', 'team_stats.json']
    assert live == ['match_center.json']


def test_the_guard_does_not_fail_on_a_file_nothing_writes(monkeypatch, capsys):
    served = {'files': [{'file': 'match_center.json'}], 'repo_file_count': 2}
    monkeypatch.setattr(G, 'read_served', lambda base: (served, None))
    monkeypatch.setattr(G, 'repo_file_list', lambda *a: (['match_center.json', 'team_stats.json'], 'stub'))
    monkeypatch.setattr(sys, 'argv', ['file_manifest_guard.py'])
    rc = G.main()
    out = capsys.readouterr().out
    assert 'team_stats.json' in out, out
    assert rc == 0, out


def test_the_guard_still_fails_on_a_file_a_lane_writes(monkeypatch, capsys):
    served = {'files': [{'file': 'match_center.json'}], 'repo_file_count': 2}
    monkeypatch.setattr(G, 'read_served', lambda base: (served, None))
    monkeypatch.setattr(G, 'repo_file_list', lambda *a: (['match_center.json', 'ys_lineups.json'], 'stub'))
    monkeypatch.setattr(sys, 'argv', ['file_manifest_guard.py'])
    rc = G.main()
    out = capsys.readouterr().out
    assert rc == 1, out
    assert 'ys_lineups.json' in out, out
