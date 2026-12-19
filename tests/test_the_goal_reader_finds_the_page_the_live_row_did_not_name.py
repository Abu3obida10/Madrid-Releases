#!/usr/bin/env python3
"""A fixture the live file published without a ysscores id is still read, and a run that cannot read ys says why.

Measured 2026-12-19 (parent 17:42 Cairo) on data/live_goals_sources.json of 2026-12-17T14:40:36Z: ys_read 0, ys_ok 0,
goals_ys 0, with 39 of 43 rows carrying `no_ys_match_id` - the reader was never called, because the only place it
looked for the page id was the live row, and the live lane had published those rows with no id at all. The lane was
not broken and the matching was not the problem; the id was.

Two fallbacks close it: ys_match_page.json already keys the same id on our own match_key, and the fixtures page the
live lane reads prints the two team ids the match_key carries on the same anchor as the match url. The second is the
exact join - no name folding and no kickoff guessing.

Run: python3 tests/test_the_goal_reader_finds_the_page_the_live_row_did_not_name.py
"""
import contextlib
import importlib
import io
import json
import os
import shutil
import sys
import tempfile

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts')
KEY = '2026-12-19|15:00|ys:8678|ys:8669'


def _reader():
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    return importlib.import_module('fetch_live_goal_pages')


def _root(pages=None):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, 'data'))
    with open(os.path.join(d, 'match_live.json'), 'w', encoding='utf-8') as f:
        json.dump({'rows': [{'match_key': KEY, 'kickoff_utc': '2026-12-19T15:00:00Z', 'status': 'live',
                             'score_home': 1, 'score_away': 0}]}, f)
    with open(os.path.join(d, 'ys_match_page.json'), 'w', encoding='utf-8') as f:
        json.dump({'pages': pages or {}}, f)
    with open(os.path.join(d, 'data', 'live_goals_sources.json'), 'w', encoding='utf-8') as f:
        json.dump({'matches': {}}, f)
    return d


def _run(root):
    mod = _reader()
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            mod.main(['--root', root, '--offline', '--pause', '0', '--now', '2026-12-19T15:30:00Z'])
        with open(os.path.join(root, 'data', 'live_goals_sources.json'), encoding='utf-8') as f:
            doc = json.load(f)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return doc, json.loads(buf.getvalue())


def test_the_page_store_names_the_id_when_the_live_row_has_none():
    root = _root({'5795565': {'for_match_key': KEY, 'read_at_utc': '2026-12-19T03:43:42Z'}})
    doc, counts = _run(root)
    row = doc['matches'][KEY]
    assert row['ys_match_id'] == '5795565', row
    assert row['ys_match_id_from'] == 'page_map', row
    assert counts['ys_id_from_page_map'] == 1, counts
    assert counts['ys_no_id'] == 0, counts
    assert 'ys' not in row['unreadable'], row


def test_a_run_that_could_not_name_the_page_says_why_instead_of_a_silent_zero():
    doc, counts = _run(_root())
    row = doc['matches'][KEY]
    assert row['ys_match_id'] is None, row
    assert counts['ys_read'] == 0 and counts['goals_ys'] == 0, counts
    assert counts['ys_no_id'] == 1, counts
    assert counts['ys_unreadable'] == {'no_ys_match_id': 1}, counts


def test_the_fixtures_listing_pair_is_the_pair_the_match_key_carries():
    mod = _reader()
    assert mod.ys_pair_of_key(KEY) == ('8678', '8669')
    assert mod.ys_pair_of_key('2026-12-19|15:00|unbound') is None


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('OK ' + name)
    sys.exit(0)
