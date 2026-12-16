"""A guard with nothing to compare is not green.

Parent 2026-12-16 14:13 (Cairo). check_served_matches_committed.py printed
"every served path compared matches the committed file (0 compared)" and
returned 0 when the route table produced no path at all. That sentence is
vacuously true and reads as a pass, which is the same defect as a manifest it
could not read - and a guard that cannot measure and passes is what let six
differing worker modules stay invisible.

The rule: measured and clean is green; nothing measured is UNMEASURED (exit 2,
NOT A PASS). Both directions are tested here, so the fix cannot pass by never
returning 0.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_served_matches_committed as C  # noqa: E402
import guard_verdict as V  # noqa: E402


def run(monkey, targets_pairs):
    old = {}
    for name, fn in monkey.items():
        old[name] = getattr(C, name)
        setattr(C, name, fn)
    try:
        return C.main([])
    finally:
        for name, fn in old.items():
            setattr(C, name, fn)


def test_no_path_to_compare_is_unmeasured_not_green():
    rc = run({'served_paths': lambda: ([], []), 'manifest': lambda: {'a.json': 1},
              'drift_probe': lambda: None}, [])
    assert rc == V.UNMEASURED, 'a run with nothing to compare returned %r, expected UNMEASURED (%r)' % (
        rc, V.UNMEASURED)


def test_a_compared_and_clean_path_is_green():
    calls = {'n': 0}

    def fake_compare(*a, **k):
        calls['n'] += 1
        return (None, False)  # (row, did_fetch): a clean comparison contributes no row

    rc = run({'served_paths': lambda: ([('state.json', 'state.json')], []),
              'manifest': lambda: {'state.json': 1},
              'drift_probe': lambda: None,
              'compare_known': fake_compare}, [])
    assert rc == V.OK, 'a clean comparison returned %r, expected OK (%r)' % (rc, V.OK)


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
