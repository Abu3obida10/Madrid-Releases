#!/usr/bin/env python3
"""Red when the newest live-score check is more than 24 hours old.

Parent 2026-12-16 16:00 (Cairo): "الحارس على التاريخ مش على الوجود: لو الملف أقدم من ٢٤ ساعة → أحمر. ملف قديم موجود
بيقرأ اشتغل، وده بالظبط اللي ضيّع النهاردة ٤ ساعات."

So the age comes from the file's own checked_utc - when the measurement happened - never from the file existing, and
never from the file's name. A missing file is red too: a check that never ran has nothing to be fresh about, and this
guard's green means "measured and recent", not "could not tell".
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMIT_H = 24


def main(root=ROOT, now=None):
    import datetime as dt
    now = now or dt.datetime.utcnow()
    files = sorted(glob.glob(os.path.join(root, 'live_history', 'check-*.json')))
    if not files:
        print('NOT A PASS: no live_history/check-*.json exists, so no day was ever measured')
        return 2
    newest = None
    for p in files:
        try:
            doc = json.load(open(p, encoding='utf8'))
            at = dt.datetime.strptime(str(doc.get('checked_utc'))[:19], '%Y-%m-%dT%H:%M:%S')
        except (ValueError, OSError):
            print("WARN guard_score_check_is_fresh: an input could not be read; nothing measured here, and the run continues")
            continue
        if newest is None or at > newest[0]:
            newest = (at, p, doc)
    if newest is None:
        print('NOT A PASS: %d check file(s) exist but none carries a readable checked_utc' % len(files))
        return 2
    at, p, doc = newest
    age_h = (now - at).total_seconds() / 3600.0
    if age_h > LIMIT_H:
        print('NOT A PASS: the newest score check is %.1f h old (%s, checked_utc %s), limit %d h'
              % (age_h, os.path.basename(p), doc.get('checked_utc'), LIMIT_H))
        return 2
    print('score check fresh: %s, checked_utc %s (%.1f h old) | %d checked | %d same | %d differ | %d unmatched'
          % (os.path.basename(p), doc.get('checked_utc'), age_h, doc.get('checked', 0), doc.get('same', 0),
             len(doc.get('differ') or []), doc.get('unmatched', 0)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
