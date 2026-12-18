"""The crosswalk is built once a day from a lane that runs, and goes red on its own age.

Owner 2026-12-16 16:26 (parent): move the work to live-lane-mirror, gate it on the file's own generated_at, keep the
cron as a bonus, and guard the age rather than the existence. The file on main says generated_at 2026-12-10T23:20:26Z,
which is six days old, so the guard is red from its first run - that is the real number, not a bug.
"""
import datetime as dt
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_crosswalk_is_fresh as G  # noqa: E402
import refresh_crosswalk_once_a_day as R  # noqa: E402

NOW = '2026-12-16T14:30:00Z'


def a_root(generated_at, stats=None):
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, 'scripts'), exist_ok=True)
    doc = {'generated_at': generated_at, 'stats': stats if stats is not None else
           {'pairs': 393, 'carried': 400, 'carried_dropped': 7, 'rejected': 333}}
    open(os.path.join(root, 'ys_365_crosswalk.json'), 'w', encoding='utf-8').write(json.dumps(doc))
    return root


def test_a_file_built_today_is_not_built_again():
    calls = []
    R.subprocess.call = lambda *a, **k: calls.append(a) or 0
    root = a_root('2026-12-16T09:00:00Z')
    assert R.main(['--root', root, '--now', NOW]) == 0
    assert not calls, 'the builder ran even though the file says it was built today'


def test_a_file_built_yesterday_is_built_once():
    calls = []
    R.subprocess.call = lambda *a, **k: calls.append(a) or 0
    root = a_root('2026-12-15T09:00:00Z')
    assert R.main(['--root', root, '--now', NOW]) == 0
    assert len(calls) == 1, 'expected exactly one build, got %d' % len(calls)
    assert '--days' in calls[0][0] and '--merge-existing' in calls[0][0], calls[0][0]


def test_a_missing_file_is_not_rebuilt_blind():
    calls = []
    R.subprocess.call = lambda *a, **k: calls.append(a) or 0
    root = tempfile.mkdtemp()
    assert R.main(['--root', root, '--now', NOW]) == 2, 'a missing file was rebuilt blind instead of reported'
    assert not calls


def test_a_fresh_crosswalk_is_green():
    assert G.main(a_root('2026-12-16T13:00:00Z'), now=dt.datetime(2026, 12, 16, 14, 30)) == 0


def test_the_six_day_old_file_on_main_is_red():
    assert G.main(a_root('2026-12-10T23:20:26Z'), now=dt.datetime(2026, 12, 16, 14, 30)) == 2


def test_a_missing_crosswalk_is_red_not_green():
    # This demanded 2 and the guard returned 0 - a missing crosswalk read as a pass, which is the defect the test was
    # written for and why it was red on main. Owner 2026-12-18 (parent 08:38 Cairo): a file that is not there is NOT
    # MEASURED, which is 3 («ملف مش موجود ... يتصلح لـ3 مع ::error::»). Not green either way, and the reason is printed.
    assert G.main(tempfile.mkdtemp(), now=dt.datetime(2026, 12, 16, 14, 30)) == 3


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
