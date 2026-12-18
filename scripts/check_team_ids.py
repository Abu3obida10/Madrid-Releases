#!/usr/bin/env python3
"""Every centre row carries both team ids, or says in words why one is missing.

Owner 2026-12-13 (parent 03:55Z): the app has two paths - the card matches by id, the ticker by name - so a row with
names and no ids appears in the strip and not on the card, which is an empty card on a screen that has the score. A
row that cannot be shown and does not say why is the same defect as a counter that lies.

The rule is not "no gaps": a club the sources have never identified has no id, and inventing one is worse. The rule is
that a gap carries a refusal record on the row itself, so a reader can see why without opening a log.

    check_team_ids.py            # report, exit 0
    check_team_ids.py --enforce  # exit 1 when a row is missing an id and does not say why
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, 'match_center.json')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--enforce', action='store_true')
    a = ap.parse_args(argv)
    try:
        doc = json.load(open(CENTRE, encoding='utf-8'))
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» The 2026-12-17 note here said the opposite - unreadable
        # warns and returns 0 - and a green that measured nothing is what that produced. 3 is "not measured":
        # neither a pass nor a finding.
        print('::error::match_center.json unreadable (%s) - no row is judged this run' % e)
        return 3
    rows = doc.get('matches') or []
    missing_home = missing_away = silent = 0
    unexplained = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        for side in ('home', 'away'):
            value = r.get(side + '_team_id')
            if value not in (None, '', 0, '0'):
                continue
            if side == 'home':
                missing_home += 1
            else:
                missing_away += 1
            reason = r.get(side + '_team_id_refused')
            if not (isinstance(reason, str) and reason.strip()):
                silent += 1
                unexplained.append((r.get('match_key'), side))
    print('centre rows %d | home_team_id missing: %d | away_team_id missing: %d | missing with no reason: %d'
          % (len(rows), missing_home, missing_away, silent))
    for key, side in unexplained[:10]:
        print('::error::%s has no %s_team_id and no %s_team_id_refused: the card cannot match it by id and nothing '
              'says why' % (key, side, side))
    if a.enforce and unexplained:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
