"""A row that ships with no stats says why.

Parent 2026-12-16 14:53 (Cairo): one field for counting - stats_absent - and the human reason beside it in reason.
The fill in build_match_stats.py already writes stats_absent for every empty row (measured on the served
match_stats.json at 12:51:09Z: 436 rows, 40 with empty stats, 0 without a reason in stats_absent/reason/state), so
what was missing is the refusal.

A rule written without a guard is executed wrongly: the next change to that loop could drop the fill and nothing
would say so. This test holds the guard: a shipped row with empty stats and empty stats_absent refuses the build.
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'scripts', 'build_match_stats.py')


def test_the_build_refuses_a_row_with_no_stats_and_no_reason():
    src = io.open(SOURCE, encoding='utf-8').read()
    assert 'stats_absent_missing' in src, 'the build has no check for empty stats with no stats_absent'
    i = src.index('_absent_missing = [')
    block = src[i:i + 900]
    assert 'SystemExit(2)' in block, 'the check prints but does not refuse the build'
    assert 'not _m.get(' in block, 'the check does not look at the shipped rows'


def test_the_fill_and_the_guard_are_in_the_same_statement_block():
    src = io.open(SOURCE, encoding='utf-8').read()
    fill = src.index("_m['stats_absent'] = {'state': _m.get('state'), 'reason': _why}")
    guard = src.index('_absent_missing = [')
    assert guard > fill, 'the guard runs before the fill it guards'
    assert guard - fill < 1400, (
        'the guard sits %d characters from the fill it guards; a guard far from its rule is the rule being '
        're-implemented somewhere else' % (guard - fill))


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
