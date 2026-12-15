#!/usr/bin/env python3
"""Add a channel row that carries its own line, give a row that has no line the one its feed states, and record the
rows where no source states a line at all.

Owner 2026-12-15 (parent): a guide listed two different channels under one label - `Sport TV 1 (Å TV 1)`. The
Portuguese `Sport TV 1` is on Hispasat 30W-5 30.0W 12360 H and the parenthetical name is a Slovenian channel on
Eutelsat 16D 16.0E 11231 V (`sat_feeds.json`, which reads its satellites from `sat_frequencies.json`). The registry
carried one `discovered` row named `Sport TV 1 (Å TV 1)` with no satellites, so the clean Portuguese name either
resolved to nothing or resolved onto a row that could never show it was that channel.

Three operations, and nothing else. Every one is named by `channel_id`, every one refuses to overwrite a line that is
already there, and every one rebuilds `name_index` through `normalize_channel_names.apply()` so the file cannot end
up claiming a name the index does not carry. `--write` goes through `feed_stamp.save_feed`, the one writer that moves
the file's stamp only when the body moved.

  --add ID --name NAME --satellite ...    create a row with the one line its feed states
  --add ID --name NAME --no-line          create a row the sources carry no transponder for, and record why
  --line-for ID --satellite ...           give a row that carries no line the one stated
  --from-feed ID                          ask the three feed files for that row's line, take it if one states it,
                                          and otherwise record `line_absent` naming what was read
  --absent-for ID --why ...               record that no source states a line for a row, with the reason

The feeds are read in this order and the first that states a satellite name wins: `pipeline/kingofsat_channels.json`
by `channel_id`, `channel_sat_map.json` by `id`, `frequencies.json` by exact name. A line is never borrowed from a
sibling channel, and a transponder is never inferred from a frequency.

    python3 scripts/add_a_channel_row_with_its_own_line.py --add sporttv1 --name "Sport TV 1" \
        --satellite "Hispasat 30W-5" --position 30.0W --frequency 12360 --polarity H --symbol-rate 27500 \
        --source "sat_feeds.json (live-feed.net/tv-guide read 2026-12-10T23:50:31Z), satellite from sat_frequencies.json" \
        --why "the Portuguese Sport TV 1, listed apart from the Slovenian Sport TV 1 (Å TV 1)" --write
    python3 scripts/add_a_channel_row_with_its_own_line.py --from-feed premiersport1 --write --json
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import channel_name_key as nk  # noqa: E402
import normalize_channel_names as normalize  # noqa: E402

DEFAULT_FILE = os.path.join(os.path.dirname(HERE), 'channels_frequencies.json')
KINGOFSAT = os.path.join('pipeline', 'kingofsat_channels.json')
SATMAP = 'channel_sat_map.json'
FREQUENCIES = 'frequencies.json'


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


def _squash(text):
    return re.sub(r'[^0-9a-z\u0600-\u06ff]', '', str(text or '').lower())


def _position_from(text):
    m = re.search(r'(\d+(?:\.\d+)?)\s*([EW])\b', str(text or ''), re.I)
    if not m:
        return None
    return '%s%s' % (m.group(1) if '.' in m.group(1) else m.group(1) + '.0', m.group(2).upper())


def _read(root, rel):
    path = os.path.join(root, rel)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def line_from_the_feeds(channel_id, name, aliases=(), root=None):
    """(line, source) when a feed states a satellite name for this row, else (None, why).

    The row is asked for by `channel_id` first: an id match is the row talking about itself. Only then is the name
    asked, and only an exact name after `channel_name_key` squashing. An entry that carries a position and a
    frequency but no satellite name is not used - the label the card prints would be a position pretending to be a
    satellite - and the search moves on.
    """
    root = root or os.path.dirname(HERE)
    looked = []

    kos = _read(root, KINGOFSAT) or {}
    entry = next((c for c in (kos.get('our_channels') or []) if c.get('channel_id') == channel_id), None)
    if entry:
        for e in entry.get('entries') or []:
            sat = e.get('satellite') or e.get('satellite_name')
            if sat and e.get('frequency_mhz'):
                src = '%s (channel_id %s, entry %s %s %s)' % (
                    KINGOFSAT, channel_id, e.get('position'), e.get('frequency_mhz'), e.get('polarity'))
                return line_from_a_feed(sat, e.get('position'), e.get('frequency_mhz'), e.get('polarity'),
                                        e.get('symbol_rate'), src, e.get('country')), src
        looked.append('%s: %s' % (KINGOFSAT, entry.get('note') or 'no entry with a satellite name'))

    satmap = _read(root, SATMAP) or {}
    sm = next((c for c in (satmap.get('channels') or []) if c.get('id') == channel_id), None)
    if sm:
        for s in sm.get('satellites') or []:
            if s.get('satellite') and s.get('frequency_mhz'):
                src = '%s (id %s, %s %s %s)' % (SATMAP, channel_id, s.get('position'), s.get('frequency_mhz'),
                                                s.get('polarity'))
                return line_from_a_feed(s.get('satellite'), s.get('position'), s.get('frequency_mhz'),
                                        s.get('polarity'), s.get('symbol_rate'), src, sm.get('country')), src
        looked.append('%s: row %s carries no satellite with a frequency' % (SATMAP, channel_id))

    freqs = (_read(root, FREQUENCIES) or {}).get('rows') or []
    for cand in [name] + list(aliases or []):
        if not cand:
            continue
        hit = next((f for f in freqs if _squash(f.get('name')) == _squash(cand)), None)
        if hit:
            pos = _position_from(hit.get('sat'))
            if not pos:
                looked.append('%s: a row named %r states no position in %r' % (FREQUENCIES, cand, hit.get('sat')))
                continue
            src = '%s (row name %r: %s %s %s %s)' % (FREQUENCIES, hit.get('name'), hit.get('sat'), hit.get('freq'),
                                                     hit.get('pol'), hit.get('sr'))
            return line_from_a_feed(hit.get('sat'), pos, float(hit.get('freq')), hit.get('pol'),
                                    int(hit.get('sr')) if str(hit.get('sr') or '').isdigit() else hit.get('sr'),
                                    src), src
    looked.append('%s: no row named %r or its aliases' % (FREQUENCIES, name))
    return None, '; '.join(looked)


def _row(doc, channel_id):
    rows = doc.get('channels') or []
    row = next((c for c in rows if str(c.get('channel_id') or '').strip() == str(channel_id or '').strip()), None)
    if row is None:
        raise KeyError('the registry carries no row with channel_id %r' % channel_id)
    return row


def _resolves(doc, name):
    by_key, _conflicts = nk.index(doc.get('channels') or [])
    return by_key.get(nk.key(name))


def _counts(doc):
    return {'names': (doc.get('counts') or {}).get('names'), 'name_keys': (doc.get('counts') or {}).get('name_keys')}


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
        stamp = added_at or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        row['added'] = {'at': stamp, 'why': why}
        doc.setdefault('rows_added', []).append(
            {'channel_id': channel_id, 'channel_ar': name, 'named_as': name, 'added_at': stamp[:10], 'why': why})
    rows.append(row)
    normalize.apply(doc)
    report = {'channel_id': channel_id, 'name': name, 'added': True, 'lines': len(row['satellites']),
              'resolves_to': _resolves(doc, name)}
    report.update(_counts(doc))
    return report


def give_a_row_its_line(doc, channel_id, line):
    """Give a row that carries no line the one its feed states. A row that already carries one raises."""
    row = _row(doc, channel_id)
    if row.get('satellites'):
        raise ValueError('%s already carries %d line(s); this script does not replace a line'
                         % (row.get('channel_id'), len(row['satellites'])))
    row['satellites'] = [line]
    row['source_count'] = 1
    row.pop('line_absent', None)
    normalize.apply(doc)
    report = {'channel_id': row.get('channel_id'), 'name': row.get('channel_ar'), 'lines': 1,
              'resolves_to': _resolves(doc, row.get('channel_ar'))}
    report.update(_counts(doc))
    return report


def record_line_absent(doc, channel_id, why):
    """Record that no source states a line for this row. A row that carries a line raises."""
    row = _row(doc, channel_id)
    if row.get('satellites'):
        raise ValueError('%s carries a line; absence is not recorded over one' % row.get('channel_id'))
    if not str(why or '').strip():
        raise ValueError('an absence needs the reason it was found')
    row['line_absent'] = {'why': str(why).strip()}
    normalize.apply(doc)
    report = {'channel_id': row.get('channel_id'), 'name': row.get('channel_ar'), 'lines': 0,
              'line_absent': row['line_absent']['why'][:160]}
    report.update(_counts(doc))
    return report


def fill_from_the_feeds(doc, channel_id, root=None):
    """Take the line the feeds state for this row, or record why there is none. Never both, never a borrowed line."""
    row = _row(doc, channel_id)
    if row.get('satellites'):
        raise ValueError('%s already carries %d line(s)' % (row.get('channel_id'), len(row['satellites'])))
    line, detail = line_from_the_feeds(channel_id, row.get('channel_ar'), row.get('aliases_ar'), root=root)
    if line:
        report = give_a_row_its_line(doc, channel_id, line)
        report['source'] = line['sources'][0]
        return report
    report = record_line_absent(doc, channel_id, detail)
    report['source'] = None
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--add', help='the channel_id of a row to create')
    ap.add_argument('--line-for', help='the channel_id of an existing row that carries no line')
    ap.add_argument('--from-feed', help='the channel_id of a row to fill from the feed files, or record absent')
    ap.add_argument('--absent-for', help='the channel_id of a row to record as carrying no line')
    ap.add_argument('--name', help="the new row's own name, as the source prints it")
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
    ap.add_argument('--why', help='why the row exists, or why the absence was found')
    ap.add_argument('--kind', default='tv')
    ap.add_argument('--root', help='the repository root the feed files are read from')
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if not any((a.add, a.line_for, a.from_feed, a.absent_for)):
        raise SystemExit('one of --add, --line-for, --from-feed, --absent-for')
    with open(a.file, encoding='utf-8') as f:
        doc = json.load(f)
    if a.from_feed:
        report = fill_from_the_feeds(doc, a.from_feed, root=a.root)
    elif a.absent_for:
        report = record_line_absent(doc, a.absent_for, a.why)
    elif a.no_line:
        if not a.add:
            raise SystemExit('--no-line only makes a row; it cannot take a line off one')
        report = add_row(doc, a.add, a.name, None, aliases=a.alias, kind=a.kind, why=a.why,
                         line_absent_why=a.line_absent_why)
    else:
        missing = [f for f in ('satellite', 'position', 'frequency', 'polarity', 'source')
                   if getattr(a, f) in (None, '')]
        if missing:
            raise SystemExit('a line needs %s, or pass --no-line / --from-feed'
                             % ', '.join('--' + m.replace('_', '-') for m in missing))
        line = line_from_a_feed(a.satellite, a.position, a.frequency, a.polarity, a.symbol_rate, a.source, a.country)
        if a.add:
            report = add_row(doc, a.add, a.name, line, aliases=a.alias, kind=a.kind, why=a.why)
        else:
            report = give_a_row_its_line(doc, a.line_for, line)
    if a.write:
        import feed_stamp  # noqa: PLC0415
        changed, stamp = feed_stamp.save_feed(a.file, doc)
        report['written'] = {'changed': changed, 'stamp': stamp}
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print('%(channel_id)s: %(name)r -> %(lines)d line(s)' % report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
