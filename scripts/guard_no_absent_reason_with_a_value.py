#!/usr/bin/env python3
"""A field that carries a value may not also carry the reason it was absent - counted on the published centre.

Owner 2026-12-18 (parent 02:11 Cairo): "لما الحقل يتملى، سبب الغياب يتمسح في نفس الكتابة - مش يتساب. وعدّاد: صف فيه
قيمة وسبب غياب = 0، يفشل لو رجع."

Measured on the served centre before this guard existed (2026-12-18T00:03:32Z, 880 rows):

    referee_ar filled 363 · filled AND absent_reason 103   (no_source 61, read_carried_nothing 30,
                                                            no_read_issued 7, not_appointed_yet 4)
    stadium_ar filled 773 · filled AND absent_reason  76   (no_source 67, arabic_name_not_published 4,
                                                            source_has_no_name 3, read_carried_nothing 2)

Every coverage counter that reads these fields counted a gap the file had already closed. The build now clears the
reason where the value exists (build_match_center.clear_the_reason_the_value_answered) and this reads the file it
wrote: a green build is not a statement about the file.

Exit 0 when no row carries both; 1 when any does, with the field names and the first rows named.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, 'match_center.json')


def rows_with_both(doc):
    """{field: [match_key, ...]} for every row whose field has a value and the reason it was absent."""
    out = {}
    for rec in (doc or {}).get('matches') or []:
        if not isinstance(rec, dict):
            continue
        for key in list(rec):
            if not key.endswith('_absent_reason'):
                continue
            field = key[:-len('_absent_reason')]
            if rec.get(field) in (None, '', [], {}):
                continue
            out.setdefault(field, []).append(rec.get('match_key'))
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    path = argv[0] if argv else CENTRE
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        print('::error::absent reason guard: %s could not be read (%r) - a file that cannot be checked is not a pass'
              % (path, e))
        return 1
    rows = len((doc or {}).get('matches') or [])
    found = rows_with_both(doc)
    total = sum(len(v) for v in found.values())
    detail = ', '.join('%s %d' % (f, len(v)) for f, v in sorted(found.items())) or 'none'
    print('absent reason with a value: %d row(s) of %d carry both (%s)' % (total, rows, detail))
    if not total:
        return 0
    for field, keys in sorted(found.items()):
        print('  %s: %d row(s), first %s' % (field, len(keys), ', '.join(str(k) for k in keys[:5])))
    print('::error::absent reason guard: %d row(s) carry a value and the reason it was absent - the reason is cleared '
          'where the value is written (build_match_center.clear_the_reason_the_value_answered)' % total)
    return 1


if __name__ == '__main__':
    sys.exit(main())
