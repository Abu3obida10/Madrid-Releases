#!/usr/bin/env python3
"""No published row puts a fixture on Arabsat Badr 4, and the count says which question it answered.

Owner 2026-12-13 (parent 03:54Z): a report said "Badr 4 = 0" while 63 rows in `match_center.json` contained the word
"Badr" - every one of them `Arabsat Badr 8`. A counter that matches a word answers a different question from a counter
that matches a value, and the difference is a satellite 26 degrees from the one the channel is on. So this reads the
satellite field and compares the value:

    satellite == "Arabsat Badr 4"   -> a finding: the fixture is on a slot the audience cannot receive
    satellite contains "Badr"       -> counted and printed, never a finding on its own

    check_no_badr4_rows.py            # report, exit 0
    check_no_badr4_rows.py --enforce  # exit 1 when a row names Badr 4
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, 'match_center.json')
BADR4 = ('Arabsat Badr 4', 'عربسات بدر ٤', 'Badr 4', 'بدر ٤')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--enforce', action='store_true')
    a = ap.parse_args(argv)
    try:
        doc = json.load(open(CENTRE, encoding='utf-8'))
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» 3 is NOT MEASURED: not a pass, not a finding.
        print('::error::match_center.json unreadable (%s) - no row is judged this run' % e)
        return 3
    rows = doc.get('matches') or []
    satellite_fields = 0
    badr_any = 0
    badr4 = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        for ch in (r.get('channels') or []):
            if not isinstance(ch, dict):
                continue
            for sat in (ch.get('satellites') or []):
                if not isinstance(sat, dict):
                    continue
                name = sat.get('satellite')
                if not isinstance(name, str) or not name.strip():
                    continue
                satellite_fields += 1
                if name.strip() in BADR4:
                    badr4.append((r.get('match_key'), ch.get('channel'), name))
                elif 'badr' in name.lower() or 'بدر' in name:
                    badr_any += 1
    print('centre rows %d | satellite fields %d | exact Badr 4: %d | other satellites containing "Badr": %d'
          % (len(rows), satellite_fields, len(badr4), badr_any))
    for key, channel, name in badr4[:10]:
        print('::error::%s on %s names %r, a slot the audience cannot receive' % (key, channel, name))
    if a.enforce and badr4:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
