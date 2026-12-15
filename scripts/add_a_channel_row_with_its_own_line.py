#!/usr/bin/env python3
"""Add a channel row that carries its own line, and give a row that has no line the one its own feed states.

Owner 2026-12-15 (parent): a guide listed two different channels under one label - `Sport TV 1 (Å TV 1)`. The
Portuguese `Sport TV 1` is on Hispasat 30W-5 30.0W 12360 H and the parenthetical name is a Slovenian channel on
Eutelsat 16D 16.0E 11231 V (`sat_feeds.json`, which reads its satellites from `sat_frequencies.json`). The registry
carried one `discovered` row named `Sport TV 1 (Å TV 1)` with no satellites, so the clean Portuguese name either
resolved to nothing or resolved onto a row that could never show it was that channel.

Two operations, and nothing else: a row is created with the one line its feed states, and a row that carries no line
takes the one its feed states. Both are named by `channel_id`, both refuse to overwrite a line that is already there,
and `normalize_channel_names.apply()` rebuilds `name_index` and the derived counts from the rows afterwards, so the
file cannot end up claiming a name the index does not carry. `--write` goes through `feed_stamp.save_feed`, the one
writer that moves the file's stamp only when the body moved.

    python3 scripts/add_a_channel_row_with_its_own_line.py --add sporttv1 --name "Sport TV 1" \
        --satellite "Hispasat 30W-5" --position 30.0W --frequency 12360 --polarity H --symbol-rate 27500 \
        --source "sat_feeds.json (live-feed.net/tv-guide read 2026-12-10T23:50:31Z), satellite from sat_frequencies.json" \
        --why "the Portuguese Sport TV 1, listed apart from the Slovenian Sport TV 1 (Å TV 1)" --write
    python3 scripts/add_a_channel_row_with_its_own_line.py --line-for sporttv1tv1 \
        --satellite "Eutelsat 16D" --position 16.0E --frequency 11231 --polarity V --symbol-rate 42000 \
        --source "sat_feeds.json (live-feed.net/tv-guide read 2026-12-10T23:50:31Z), satellite from sat_frequencies.json" \
        --write
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import channel_name_key as nk  # noqa: E402
import normalize_channel_names as normalize  # noqa: E402

DEFAULT_FILE = os.path.join(os.path.dirname(HERE), 'channels_frequencies.json')


def line_from_a_feed(satellite, position, frequency, polarity, symbol_rate, source, country=None):
    """One line, in the shape the registry's own rows carry, with the source it came from written on it.

    `status` is `recorded`: the feed states the transponder and no round has verified it against a second reader, so
    the line must not read as confirmed. `verified_in_round` is false for the same reason.
    """
    for name, value in (('satellite', satellite), ('position', position), ('frequency', frequency),
                        ('polarity', polarity), ('source', source)):
        if not str(value or '').strip():
            raise ValueError('a line needs a %s' % name)
    line = {'satellite': str(satellite).strip(),
            'position': str(position).strip(),
            'frequency': frequency,
            'polarity': str(polarity).strip(),
            'sources': [str(source).strip()],
            'status': 'recorded',
            'verified_in_round': False,
            'primary_line': True,
            'source_count': 1}
    if symbol_rate not in (None, ''):
        line['symbol_rate'] = symbol_rate
    if country:
        line['country'] = country
    return line


def _row(doc, channel_id):
    rows = doc.get('channels') or []
    row = next((c for c in rows if str(c.get('channel_id') or '').strip() == str(channel_id or '').strip()), None)
    if row is None:
        raise KeyError('the registry carries no row with channel_id %r' % channel_id)
    return row


def _resolves(doc, name):
    by_key, _conflicts = nk.index(doc.get('channels') or [])
    return by_key.get(nk.key(name))


def add_row(doc, channel_id, name, line, aliases=(), kind='tv', why=None, line_absent_why=None, added_at=None):
    """Create the row with its one line and rebuild the index. A row that already exists raises.

    `line` may be None, and then the row is created with no line and records why no source states one. That is the
    honest shape for a name the sources carry and no transponder: the row exists so the name resolves to it, and
    `line_absent` says what was looked at. It is never a place to borrow another channel's line.
    """
    channel_id = str(channel_id or '').strip()
    name = str(name or '').strip()
    if not channel_id or not name:
        raise ValueError('a row needs a channel_id and a name')
    rows = doc.setdefault('channels', [])
    if any(str(r.get('channel_id') or '').strip() == channel_id for r in rows):
        raise KeyError('the registry already carries a row with channel_id %r' % channel_id)
    row = {'channel_id': channel_id,
           'channel_ar': name,
           'kind': kind,
           'platform': None,
           'in_our_data': False,
           'aliases_ar': [str(a).strip() for a in aliases if str(a or '').strip()],
           'satellites': [line] if line else [],
           'source_count': 1 if line else 0,
           'name_key': nk.key(name)}
    if line is None:
        row['line_absent'] = {'why': line_absent_why or 'no source read for this row states a transponder'}
    if why:
        row['added'] = {'at': added_at or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'why': why}
        doc.setdefault('rows_added', []).append(
            {'channel_id': channel_id, 'channel_ar': name, 'named_as': name,
             'added_at': (added_at or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))[:10],
             'why': why})
    rows.append(row)
    normalize.apply(doc)
    return {'channel_id': channel_id, 'name': name, 'added': True, 'lines': len(row['satellites']),
            'resolves_to': _resolves(doc, name),
            'names': (doc.get('counts') or {}).get('names'),
            'name_keys': (doc.get('counts') or {}).get('name_keys')}


def give_a_row_its_line(doc, channel_id, line):
    """Give a row that carries no line the one its feed states. A row that already carries one raises."""
    row = _row(doc, channel_id)
    if row.get('satellites'):
        raise ValueError('%s already carries %d line(s); this script does not replace a line'
                         % (row.get('channel_id'), len(row['satellites'])))
    row['satellites'] = [line]
    row['source_count'] = 1
    normalize.apply(doc)
    return {'channel_id': row.get('channel_id'), 'name': row.get('channel_ar'), 'lines': 1,
            'resolves_to': _resolves(doc, row.get('channel_ar')),
            'names': (doc.get('counts') or {}).get('names'),
            'name_keys': (doc.get('counts') or {}).get('name_keys')}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--add', help='the channel_id of a row to create')
    ap.add_argument('--line-for', help='the channel_id of an existing row that carries no line')
    ap.add_argument('--name', help='the new row\'s own name, as the source prints it')
    ap.add_argument('--alias', action='append', default=[], help='a spelling the new row carries (repeatable)')
    ap.add_argument('--satellite')
    ap.add_argument('--position')
    ap.add_argument('--frequency', type=float)
    ap.add_argument('--polarity')
    ap.add_argument('--symbol-rate', type=int)
    ap.add_argument('--source', help='where the line came from, written on the line')
    ap.add_argument('--country')
    ap.add_argument('--no-line', action='store_true',
                    help='create a row the sources carry no transponder for, and record why')
    ap.add_argument('--line-absent-why', help='what was read and carried no line for the new row')
    ap.add_argument('--kind', default='tv')
    ap.add_argument('--why', help='why the row exists, recorded beside it')
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if not a.add and not a.line_for:
        raise SystemExit('either --add or --line-for')
    with open(a.file, encoding='utf-8') as f:
        doc = json.load(f)
    if a.no_line:
        if not a.add:
            raise SystemExit('--no-line only makes a row; it cannot take a line off one')
        line = None
    else:
        missing = [f for f in ('satellite', 'position', 'frequency', 'polarity', 'source')
                   if getattr(a, f) in (None, '')]
        if missing:
            raise SystemExit('a line needs %s, or pass --no-line'
                             % ', '.join('--' + m.replace('_', '-') for m in missing))
        line = line_from_a_feed(a.satellite, a.position, a.frequency, a.polarity, a.symbol_rate, a.source, a.country)
    if a.add:
        report = add_row(doc, a.add, a.name, line, aliases=a.alias, kind=a.kind, why=a.why,
                         line_absent_why=a.line_absent_why)
    else:
        report = give_a_row_its_line(doc, a.line_for, line)
    if a.write:
        import feed_stamp  # noqa: PLC0415
        changed, stamp = feed_stamp.save_feed(a.file, doc)
        report['written'] = {'changed': changed, 'stamp': stamp}
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print('%(channel_id)s: %(name)r -> %(lines)d line(s), resolves to %(resolves_to)s | names %(names)s | '
              'name_keys %(name_keys)s' % report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
