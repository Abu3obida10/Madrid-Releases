"""A score-check file that exists but is old is red, because an old file reads "it ran" and that is what cost four hours.

Parent 2026-12-16 16:00 (Cairo): "الحارس على التاريخ مش على الوجود: لو الملف أقدم من ٢٤ ساعة → أحمر. ملف قديم موجود
بيقرأ اشتغل، وده بالظبط اللي ضيّع النهاردة ٤ ساعات."
"""
import datetime as dt
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_score_check_is_fresh as G  # noqa: E402


def a_root(checked_utc):
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, 'live_history'))
    day = checked_utc[:10]
    open(os.path.join(root, 'live_history', 'check-%s.json' % day), 'w', encoding='utf-8').write(
        json.dumps({'date': day, 'checked_utc': checked_utc, 'checked': 168, 'same': 164, 'differ': [{}],
                    'unmatched': 108, 'complete': True}))
    return root


NOW = dt.datetime(2026, 12, 16, 14, 0, 0)


def test_a_fresh_check_is_green():
    assert G.main(a_root('2026-12-16T13:00:00Z'), now=NOW) == 0


def test_an_old_check_file_that_still_exists_is_red():
    assert G.main(a_root('2026-12-15T09:00:00Z'), now=NOW) == 2, \
        'a 29-hour-old check file passed because the file exists'


def test_no_check_file_at_all_is_red_not_green():
    root = tempfile.mkdtemp()
    assert G.main(root, now=NOW) == 2, 'a repo where the check never ran was green'


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
