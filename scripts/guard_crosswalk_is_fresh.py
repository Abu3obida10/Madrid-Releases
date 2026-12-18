#!/usr/bin/env python3
"""Red when ys_365_crosswalk.json was not built in the last 24 hours.

Owner 2026-12-16 16:26 (parent): "الحارس على العمر مش الوجود: generated_at أقدم من 24 ساعة → أحمر. وملف
generated_at 2026-12-10T23:20:26Z دلوقتي = 6 أيام، فالحارس ده هيكون أحمر من أول تشغيل - وده صح، ده الرقم الحقيقي."

The age comes from the file's own generated_at, never from the file existing and never from a commit date. Green means
"built and recent", not "could not tell": a missing file and an unreadable generated_at are both red.
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = 'ys_365_crosswalk.json'
LIMIT_H = 24


def main(root=ROOT, now=None):
    now = now or dt.datetime.utcnow()
    path = os.path.join(root, FILE)
    try:
        doc = json.load(open(path, encoding='utf8'))
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» 3 is NOT MEASURED: not a pass, not a finding.
        print('::error::NOT A PASS: %s cannot be read (%s), so its age is unknown this run' % (FILE, e))
        return 3
    raw = str(doc.get('generated_at') or '')
    try:
        at = dt.datetime.strptime(raw[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        print('NOT A PASS: %s carries generated_at %r, which is not a UTC instant' % (FILE, raw))
        return 2
    age_h = (now - at).total_seconds() / 3600.0
    stats = doc.get('stats') or {}
    if age_h > LIMIT_H:
        print('NOT A PASS: %s was built %.1f h ago (generated_at %s), limit %d h | pairs %s | rejected %s'
              % (FILE, age_h, raw, LIMIT_H, stats.get('pairs', 'absent'), stats.get('rejected', 'absent')))
        return 2
    print('crosswalk fresh: generated_at %s (%.1f h old) | pairs %s | carried %s | carried_dropped %s | rejected %s'
          % (raw, age_h, stats.get('pairs', 'absent'), stats.get('carried', 'absent'),
             stats.get('carried_dropped', 'absent'), stats.get('rejected', 'absent')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
