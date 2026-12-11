"""One table of Arabic name corrections, read by every lane that prints a name.

Owner 2026-12-08 (parent): `data/name_corrections.json` was applied in the centre lane only, so the same fixture
printed a corrected name on one card and the old one on the other - `فيلم تيلبورغ II` on the channels row against
`فيلم تيلبورغ ٢` on the centre row, both filed under `2026-12-05|15:30|ys:8525|ys:10235`. A correction that lands
in one file and not in the others that read the same field is a correction the other file contradicts.

The table and the rule that applies it live here. Each lane calls `apply`; a lane whose field names differ maps
them with `field_alias` instead of keeping a second copy of the table. The value the centre prints is the
canonical one (owner, 2026-12-08: the centre is the one source per match, so its value is the decision, not a
preference), which is why the table's `field` values are the centre's field names.
"""
import json
import os
import re
import unicodedata
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATH = os.path.join(ROOT, 'data', 'name_corrections.json')

# the fields whose correction is also a provenance fact: a stadium or a referee name that was replaced says so
PROVENANCE_FIELDS = ('stadium_ar', 'referee_ar')

# bookkeeping the rule writes; a second run must not read its own output as a name to correct
_WRITTEN = ('_renamed_from', '_provenance', '_notes')


def norm(s):
    return ar.fold(s, marks=ar.MARKS_FULL, keep='all')


def load(path=None):
    """The table, keyed by (field, normalised value it replaces). Empty when the file is missing or unreadable."""
    path = path or PATH
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    by = {}
    for c in doc.get('rows') or []:
        if c.get('field') and c.get('from') and c.get('to'):
            by[(c['field'], norm(c['from']))] = c
    return by


def apply(rows, table=None, field_alias=None):
    """Apply the table to every row and return how many values changed.

    `field_alias` maps a lane's own field name onto the table's, so the channels lane's `home_name_ar` reads the
    same rows as the centre lane's `home_ar`. The replaced value stays on the row, and the row keeps the method the
    correction was obtained by, so a judgement is written down as a judgement.
    """
    table = load() if table is None else table
    field_alias = field_alias or {}
    by_field = {}
    for (field, key), c in table.items():
        by_field.setdefault(field, {})[key] = c
    fixed = 0
    for r in rows:
        for row_field, value in list(r.items()):
            if not isinstance(value, str) or not value or row_field.endswith(_WRITTEN):
                continue
            field = field_alias.get(row_field, row_field)
            c = (by_field.get(field) or {}).get(norm(value))
            if not c or value == c['to']:
                continue
            r[row_field + '_renamed_from'] = value
            r[row_field] = c['to']
            if str(c.get('method') or '') == 'transliteration':
                # A name built by a rule is not a name a page stated. The row carries that fact to the document,
                # where the strip reads it and refuses to draw it - the same door the generated names went through.
                r[row_field + '_source'] = 'transliteration'
            if field in PROVENANCE_FIELDS:
                # A correction is a statement somebody made on a page, so the page travels with it. Without the
                # url and the read time the row says a human replaced the name and not one word about where the
                # replacement came from, which is the same defect as a value with no provenance at all.
                _prov = {'source': 'name_correction' if str(c.get('method') or '') != 'transliteration'
                         else 'name_correction_transliteration',
                         'source_label': 'data/name_corrections.json'}
                if c.get('source_url'):
                    _prov['source_url'] = c['source_url']
                if c.get('read_at_utc'):
                    _prov['read_at_utc'] = c['read_at_utc']
                r[row_field + '_provenance'] = _prov
            notes = r.get('name_correction_notes')
            if not isinstance(notes, list):
                notes = []
                r['name_correction_notes'] = notes
            notes.append({'field': row_field, 'from': value, 'to': c['to'],
                          'method': c.get('method'), 'note': c.get('note')})
            fixed += 1
    return fixed
