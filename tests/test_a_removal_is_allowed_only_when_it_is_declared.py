"""A row that leaves is allowed only when the commit message declares it by name.

Owner 2026-12-17 (parent 07:16 EET). The builder drops a row once the keep-hours rule runs out, and until now it
dropped it silently: the content guard read that as deleting published work and refused every push (run #2545: ten
2026-12-15 rows, ceiling 3). The guard's declaration lives in the COMMIT MESSAGE, not the log
(`guard_content_not_lost.py:405`), so the builder prints the line and the lane puts it in the message.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import guard_content_not_lost as g  # noqa: E402

KEYS = ['match_key=2026-12-15|%02d:00|ys:%d|ys:%d' % (17 + i, 100 + i, 200 + i) for i in range(5)]


def _message(declared):
    lines = ['lineups: rebuild today and tomorrow']
    for k in declared:
        lines.append('removed: expected_lineups.json %s' % k)
    return '\n'.join(lines)


def _covers(message, key, path='expected_lineups.json'):
    """`removal_allowance` returns {path: [keys]}; `allowance_covers` takes the key list for that path."""
    declared = g.removal_allowance(message)
    return g.allowance_covers(path, key, declared.get(path) or [])


def test_five_declared_removals_are_allowed():
    for k in KEYS:
        assert _covers(_message(KEYS), k), k


def test_five_undeclared_removals_are_refused():
    for k in KEYS:
        assert not _covers(_message([]), k), k


def test_a_declaration_for_another_file_does_not_cover_this_one():
    assert not _covers('removed: match_center.json %s' % KEYS[0], KEYS[0])
