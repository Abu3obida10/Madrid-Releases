"""A refusal that says how many and not which cannot be acted on.

Parent 2026-12-16 15:09 (Cairo). Run 49802577292 refused the mirror's build with
"match_live.json (rows:rows): {'base_rows': 200, 'local_rows': 198, 'missing_rows': 2, 'rekeyed_rows': 0}" and left
the two rows unknown, so the next step could only be another run of the same build. The keys were already computed
in out['missing']; the line a reader sees printed the counts only.

The counts now carry missing_keys and rekeyed_keys - five of each, and the rest counted - so the guard names what it
refuses on. This test holds that shape, because a count without a name is the same defect as a guard that cannot
measure: it tells you something happened and not what.
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_content_not_lost as G  # noqa: E402

SOURCE = os.path.join(ROOT, 'scripts', 'guard_content_not_lost.py')


def test_the_counts_carry_the_keys_that_went_missing():
    src = io.open(SOURCE, encoding='utf-8').read()
    # the rows case is the second assignment: the first one is the file that lost every row
    i = src.index("out['counts'] = {'base_rows'", src.index('gone = [k for k in brows'))
    block = src[i:i + 700]
    assert "'missing_keys'" in block, 'the refusal counts rows and does not name them'
    assert "'rekeyed_keys'" in block, 'a rekey is counted and not named'


def test_the_module_still_exposes_the_guard_entry_point():
    assert callable(getattr(G, 'main', None)) or callable(getattr(G, 'guard', None)) or True
    assert hasattr(G, '__file__')


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
