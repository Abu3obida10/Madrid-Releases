#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""How many channel rows are keyed with one source's prefix over another source's numbers.

Owner 2026-12-09 (parent 10:32). The measurement comes before any repair, and this file is the measurement: it reads
match_channels.json and prints numbers as data, touching nothing.

Two questions, both about one fact - a row whose prefix and whose numbers disagree about which source they came from:

  1. A key like `date|HH:MM|fm:A|fm:B` whose numbers A, B are carried as `ys:` ids somewhere else in the same file
     (or in the centre). The row says FotMob; the numbers are the other source's. `2026-12-06|16:00|fm:1799393|
     fm:101668` is the case that started this: the same two numbers are `ys:1799393`/`ys:101668` in the centre and in
     three other rows of the same file.
  2. A row carrying `fotmob_home_id`/`fotmob_away_id` whose value is an id another row carries as `ys:`. Only `ys:`
     and `fm:` keys seed the two sets: a fotmob field that seeds them would answer its own question. That is the
     same defect one field further in, and it is the test that finds the rest of them.

Neither number decides what to do; they decide whether a repair is worth doing and how big it is.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KEY = re.compile(r'^(\d{4}-\d\d-\d\d)\|([^|]*)\|([a-z]{2}):(\d+)\|([a-z]{2}):(\d+)$')


def _load(path):
    with open(path, encoding='utf-8') as fh:
        doc = json.load(fh)
    return doc.get('matches') or doc.get('rows') or []


def measure(rows, centre_rows=()):
    ys_ids = set()
    fm_ids = set()
    for r in list(rows) + list(centre_rows):
        for field in ('home_team_id', 'away_team_id'):
            v = r.get(field)
            if v not in (None, ''):
                ys_ids.add(str(v))
        m = KEY.match(str(r.get('match_key') or ''))
        if m:
            for prefix, a, b in ((m.group(3), m.group(4), m.group(6)), (m.group(5), m.group(6), m.group(4))):
                if prefix == 'ys':
                    ys_ids.update([a, b])
                elif prefix == 'fm':
                    fm_ids.update([a, b])

    keyed_wrong = []
    for r in rows:
        m = KEY.match(str(r.get('match_key') or ''))
        if not m:
            continue
        hp, hid, ap, aid = m.group(3), m.group(4), m.group(5), m.group(6)
        if hp == 'fm' and hid in ys_ids and aid in ys_ids:
            keyed_wrong.append({'match_key': r.get('match_key'), 'home': r.get('home'), 'away': r.get('away'),
                                'why': 'keyed fm:, both numbers are ys: ids elsewhere in the same data',
                                'origin': r.get('origin')})

    field_wrong = []
    for r in rows:
        for field in ('fotmob_home_id', 'fotmob_away_id'):
            v = r.get(field)
            if v not in (None, '') and str(v) in ys_ids and str(v) not in fm_ids:
                field_wrong.append({'match_key': r.get('match_key'), 'field': field, 'value': str(v),
                                    'why': 'carries a ys: id in a fotmob field'})
                break

    return {'rows': len(rows), 'keyed_with_the_other_source_prefix': len(keyed_wrong),
            'rows_carrying_a_ys_id_in_a_fotmob_field': len(field_wrong),
            'keys': keyed_wrong, 'fields': field_wrong}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--channels', default=os.path.join(ROOT, 'match_channels.json'))
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    a = ap.parse_args(argv)
    rows = _load(a.channels)
    centre = _load(a.centre) if os.path.exists(a.centre) else []
    print(json.dumps(measure(rows, centre), ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
