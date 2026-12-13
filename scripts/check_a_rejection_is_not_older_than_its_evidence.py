#!/usr/bin/env python3
"""A commentator rejection carries the date it was last checked, and a restored name is on the card.

2026-12-13 (parent 23:21): six names were held off the card by a review whose evidence was read on 2026-12-11 and
2026-12-12 while the fill had read the same fixtures again on 2026-12-13 at 18:45 and 20:44. The build compared no
dates, so a newer read could never win - and the rule that decides it now lives in the build. This is the line that
keeps the rule honest:

  * a row carrying `commentator_replaced` must also carry `commentator_recheck.rechecked_at` (the newest read of the
    same fixture). A rejection nobody re-checked is a permanent one by accident.
  * a row whose recheck says `restored: true` must carry the name. A restored name that is missing from the card is
    the same defect one build later.
"""
import argparse
import json
import sys


def check(doc):
    rows = doc.get('matches') or doc.get('rows') or []
    if isinstance(rows, dict):
        rows = list(rows.values())
    bad, rechecked, restored = [], 0, 0
    for rec in rows:
        if not isinstance(rec, dict):
            continue
        rep = rec.get('commentator_replaced')
        chk = rec.get('commentator_recheck')
        if isinstance(chk, dict):
            if chk.get('rechecked_at') or chk.get('read_at'):
                rechecked += 1
            if chk.get('restored'):
                restored += 1
                if not str(rec.get('commentator_ar') or '').strip():
                    bad.append('%s restored by a read at %s but carries no name'
                               % (rec.get('match_key'), chk.get('read_at')))
        if isinstance(rep, dict) and rep.get('reason') == 'unverified_on_own_source':
            if not isinstance(chk, dict) or not (chk.get('rechecked_at') or chk.get('read_at')):
                bad.append('%s rejected on evidence read at %s and never re-checked'
                           % (rec.get('match_key'), rep.get('evidence_read_at')))
    print('rejections: %d re-checked | %d restored by a newer read | %d defect(s)'
          % (rechecked, restored, len(bad)))
    if bad:
        return '%d rejection(s) older than their evidence or restored without a name: %s' % (
            len(bad), '; '.join(bad[:6]))
    return None


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    a = ap.parse_args()
    err = check(json.load(open(a.path, encoding='utf-8')))
    if err:
        print('::error title=a rejection is not older than its evidence::' + err)
    sys.exit(1 if err else 0)
