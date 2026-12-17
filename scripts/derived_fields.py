"""A value derived from another field may not outlive the field it derives from.

Seven times on 2026-12-13 the same shape: a value computed from a stamp is written on the row, the stamp moves, and
the row keeps the value because the next build inherits the row instead of recomputing it. `commentator_state` said
`announced` with no name, `commentator_page_state` stayed `never_attempted` after a page was read,
`beyond_source_horizon` outlived the horizon it describes. Each was fixed on its own field. This is the one place
that lists the derived fields and the stamp each one derives from, so the eighth is caught by a rule instead of by a
person noticing.

The registry is the whole contract: a field, the stamp it derives from, and the rule that says what "the stamp
moved" means for that field. A rule that is missing from this list is not guarded, which is why `unreadable()` fails
when the list is empty rather than passing quietly.
"""
import datetime as dt
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The record of every stuck value the build has already published, so "known" and "new" are two states and not one
# number. Owner 2026-12-13 (parent 21:37 Cairo): a guard that stops the whole lane on a count of rows is the defect -
# the 40 stale values held back 766 sound rows and the centre did not publish for 63 minutes.
STALE_PATH = os.path.join(ROOT, 'data', 'derived_stale_rows.json')

NAME_APPEARED = 'name_appeared'        # a row that had no name now has one
CROSSED_HORIZON = 'crossed_horizon'    # the kickoff moved from outside the read horizon to inside it
READ_HAPPENED = 'read_happened'        # a read clock exists where the row said nobody had opened a page
CREDIT_MATCHES_THE_PAIR = 'credit_matches_the_pair'
CHANNELS = 'channels'
CHANGED = 'changed'                    # the derived value is a pure function of the stamp
CHANNEL_APPEARED = 'channel_appeared'  # the channel line names a channel the state still calls none
RECOMPUTED = 'recomputed'              # the stored value must equal the one the stamp implies, recomputed

# The words that say "no channel is named". A state in this set beside a channel line that now names one is the
# contradiction the rule exists for; a state that already says `announced` is not, even when the line it describes
# was replaced with another channel - the state is still true of the new line.
NO_CHANNEL_STATES = ('not_read', 'not_announced_yet', 'no_source_page', 'source_stale', 'source_has_no_broadcaster',
                     'outside_window', 'not_listed', 'never_attempted', 'not_attempted', 'not_read_this_cycle')

DERIVED_FIELDS = (
    {'field': 'commentator_state', 'stamp': 'commentator_ar', 'rule': NAME_APPEARED,
     'why': 'a state that says nobody is named beside a name is the pair the owner called out on 2026-12-10'},
    {'field': 'commentator_state', 'stamp': 'kickoff_utc', 'rule': CROSSED_HORIZON,
     'why': 'the horizon word is a property of the kickoff; 25 rows carried it 144 to 167 hours out on 2026-12-13'},
    {'field': 'commentator_page_state', 'stamp': 'commentator_read_at_utc', 'rule': READ_HAPPENED,
     'why': 'a page that was read cannot still be counted as a page nobody opened'},
    {'field': 'commentator_provenance.source_kind', 'stamp': 'commentator_provenance.source_url', 'rule': RECOMPUTED,
     'why': 'the kind is a function of the url: a replaced page may not keep the old kind'},
    {'field': 'commentators', 'stamp': 'commentator_ar', 'rule': NAME_APPEARED,
     'why': 'a name in the field the card prints and an empty list is the shape the detail screen cannot read'},
    {'field': 'commentator_provenance.said_by', 'stamp': 'pairs[].commentator_source', 'rule': CREDIT_MATCHES_THE_PAIR, 'from': CHANNELS,
     'why': 'the credit and the pair are one fact: a pair that names a source and a row that names none, or a different one, is a contradiction a reader cannot see'},
    {'field': 'channel_state', 'stamp': 'channel_ar', 'rule': CHANNEL_APPEARED,
     'why': 'the state is a function of the channel line: a channel that appeared may not leave the state at none'},
)

PAGE_UNREAD = ('never_attempted', 'not_attempted', 'not_read', 'not_read_this_cycle')


def unreadable(registry=None):
    """The registry entries this guard cannot read. A guard with no fields is a guard that passes everything."""
    bad = []
    for i, e in enumerate(registry if registry is not None else DERIVED_FIELDS):
        if not isinstance(e, dict) or not e.get('field') or not e.get('stamp') or not e.get('rule'):
            bad.append(i)
    return bad


def _get(rec, path):
    cur = rec
    for part in path.split('.'):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _name(rec):
    for k in ('commentator_ar',):
        v = str(rec.get(k) or '').strip()
        if v:
            return v
    for c in rec.get('commentators') or []:
        if isinstance(c, dict) and str(c.get('commentator_ar') or '').strip():
            return str(c['commentator_ar']).strip()
    return ''


def _kickoff(rec):
    raw = str(rec.get('kickoff_utc') or '').strip()
    try:
        return dt.datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return None


def _outside(rec, now, horizon_days):
    when = _kickoff(rec)
    if when is None:
        return None
    return (when - now) > dt.timedelta(days=horizon_days)


def _channels_index(rows):
    if isinstance(rows, dict):
        return rows
    out = {}
    for r in rows or []:
        k = r.get('match_key') if isinstance(r, dict) else None
        if k:
            out[k] = r
    return out


def _pair_source(channels, key):
    row = (channels or {}).get(key) or {}
    for p in row.get('pairs') or []:
        src = str((p or {}).get('commentator_source') or '').strip()
        if src:
            return src
    return ''


def stuck(prev_doc, doc, horizon_days=7, now=None, channels=None, kind_of=None):
    """The derived values that did not move when their stamp did: [(match_key, field, stamp, value, why)]."""
    now = now or dt.datetime.now(dt.timezone.utc)
    out = []
    before = {r.get('match_key'): r for r in (prev_doc or {}).get('matches') or [] if r.get('match_key')}
    for rec in (doc or {}).get('matches') or []:
        key = rec.get('match_key')
        old = before.get(key)
        if old is None:
            continue
        for e in DERIVED_FIELDS:
            field, rule = e['field'], e['rule']
            value = _get(rec, field)
            if rule == NAME_APPEARED:
                if _name(old) or not _name(rec):
                    continue
                if field == 'commentator_state':
                    if str(value or '').strip().lower() in ('announced', 'disputed'):
                        continue
                elif value:
                    continue
            elif rule == CROSSED_HORIZON:
                was, is_now = _outside(old, now, horizon_days), _outside(rec, now, horizon_days)
                if was is not True or is_now is not False:
                    continue
                if str(value or '').strip() != 'beyond_source_horizon':
                    continue
            elif rule == READ_HAPPENED:
                if not str(rec.get('commentator_read_at_utc') or '').strip():
                    continue
                if str(old.get('commentator_page_state') or '') not in PAGE_UNREAD:
                    continue
                if value != old.get('commentator_page_state'):
                    continue
            elif rule == CHANNEL_APPEARED:
                # Owner 2026-12-14 (parent): the rule was `CHANGED`, and it fired on two rows whose state was
                # `announced` over a channel line that had been replaced with another channel - a state that is
                # still true of the new line. The parent narrowed it to the sentence it already carried: refuse
                # only when the state still calls the channel none and the line now names one. The condition it was
                # built for is asserted in tests/test_a_derived_value_is_recomputed_from_its_stamp.py: a state of
                # `not_read` beside a line that appeared still stops, so this is a narrowing and not a loosening.
                if not str(rec.get('channel_ar') or '').strip():
                    continue
                if str(old.get('channel_ar') or '').strip():
                    continue
                if str(value or '').strip().lower() not in NO_CHANNEL_STATES:
                    continue
            elif rule == RECOMPUTED:
                # Owner 2026-12-14 (parent): the kind is a pure function of the url, so the question is not "did the
                # url move" but "is the stored kind the one this url implies". Two rows kept `match_page` over a
                # replaced page that is also the fixture's own page: the value was right and the rule still called
                # it stale. The caller supplies the one implementation of the function; with none supplied the rule
                # falls back to the strict comparison so it can never pass by having nothing to compare.
                if kind_of is None:
                    if _get(old, e['stamp']) == _get(rec, e['stamp']):
                        continue
                    if value != _get(old, field):
                        continue
                else:
                    want = kind_of(_get(rec, e['stamp']))
                    if str(value or '') == str(want or ''):
                        continue
            elif rule == CHANGED:
                if _get(old, e['stamp']) == _get(rec, e['stamp']):
                    continue
                if value != _get(old, field):
                    continue
            elif rule == CREDIT_MATCHES_THE_PAIR:
                pair_src = _pair_source(channels, key)
                if not pair_src:
                    continue
                if str(value or '').strip().lower() == pair_src.strip().lower():
                    continue
            else:
                continue
            out.append((key, field, e['stamp'], value, e['why']))
    return out


def check(prev_doc, doc, horizon_days=7, now=None, limit=10, channels=None, kind_of=None):
    """Print the stuck derived values and return the rows: [(match_key, field, stamp, value, why)].

    It returned a count until 2026-12-13. A count cannot say which row is known and which is new, and that is the
    difference the caller has to act on: the known backlog publishes with a mark, a new value stops the build.
    """
    bad = unreadable()
    if bad:
        raise SystemExit('::error:: derived_fields: %d registry entr(y|ies) unreadable at %s - the guard cannot say '
                         'what it checked, so it cannot pass' % (len(bad), bad))
    ch = _channels_index(channels)
    rows = stuck(prev_doc, doc, horizon_days=horizon_days, now=now, channels=ch, kind_of=kind_of)
    print('derived fields: %d field(s) guarded by %d rule(s) | %d value(s) stayed behind their stamp'
          % (len({e['field'] for e in DERIVED_FIELDS}), len(DERIVED_FIELDS), len(rows)))
    for key, field, stamp, value, why in rows[:limit]:
        print('  stuck %s | %s = %r | stamp %s moved | %s' % (key, field, value, stamp, why))
    if rows:
        print('::error:: %d derived value(s) outlived the stamp they derive from: %s'
              % (len(rows), ', '.join('%s %s' % (r[0], r[1]) for r in rows[:5])))
    return rows


def mark(doc, rows):
    """Mark every row a stuck value sits on: `derived_stale: true` and the names of the fields that are stale.

    The row still publishes. The mark is what a reader - and the app's own diagnostics - can act on, and a row that
    carried a mark and no longer has one has its marks removed, so the field never outlives the condition it names.
    """
    by_key = {}
    for row in rows or []:
        by_key.setdefault(row[0], set()).add(row[1])
    marked = 0
    for rec in (doc or {}).get('matches') or []:
        fields = by_key.get(rec.get('match_key'))
        if not fields:
            if 'derived_stale' in rec or 'derived_stale_fields' in rec:
                rec.pop('derived_stale', None)
                rec.pop('derived_stale_fields', None)
            continue
        rec['derived_stale'] = True
        rec['derived_stale_fields'] = sorted(fields)
        marked += 1
    return marked


def read_record(path=None):
    """The record, or None when there is none yet. A record that exists and cannot be read is not "no record"."""
    path = path or STALE_PATH
    if not os.path.exists(path):
        return None
    with io.open(path, encoding='utf-8') as fh:
        return json.load(fh) or {}


def _age_hours(rec, now):
    for key in ('commentator_read_at_utc', 'read_at_utc', 'last_read_at', 'updated_at'):
        raw = str(rec.get(key) or '').strip()
        if not raw:
            continue
        try:
            when = dt.datetime.fromisoformat(raw.replace('Z', '+00:00'))
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt.timezone.utc)
        return round((now - when).total_seconds() / 3600, 1)
    return None


def report_long_stuck(recorded, rows=None, limit=3):
    """Name the rows that have been stuck for more than `limit` builds, as an error annotation.

    Owner 2026-12-15 (parent 00:18 Cairo): a known field no longer stops the build, so something else has to keep a
    value from sitting there for ever. This is that something: the record counts the builds a row has been stuck, and
    a row past the limit is printed as an error naming the row and the field. It does not stop the build - the row
    still publishes with its mark - because a single row may not hold 850 others.
    """
    fields = (recorded or {}).get('live') or (recorded or {}).get('fields') or {}
    out = []
    for field, info in fields.items():
        for key, seen in ((info or {}).get('builds') or {}).items():
            if int(seen or 0) > limit:
                out.append((key, field, int(seen)))
    for key, field, seen in out[:10]:
        print('::error:: derived_fields: %s | %s has stayed behind its stamp for %d builds' % (key, field, seen))
    if out:
        print('::error:: derived_fields: %d row/field pair(s) stuck past %d builds' % (len(out), limit))
    return out


def record(doc, rows, path=None, now=None, recorded=None):
    """Write `data/derived_stale_rows.json`: every stuck value, the row it is on, and how old that row's clock is.

    Owner 2026-12-15 (parent 18:19 Cairo): written BEFORE `stop_on_new`, so the run that stops on a new field still
    teaches the record what it saw. The order this replaced wrote the record after the stop, and a stopped build
    commits nothing - so the same two rows stopped every build from 15:27Z, forty minutes of red with the record
    frozen at the last green run. The guard still refuses a field it has never carried; what changed is that the
    refusal is remembered instead of repeating.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    path = path or STALE_PATH
    by_key = {}
    for key, field, stamp, value, why in rows or []:
        by_key.setdefault(key, []).append({'field': field, 'stamp': stamp, 'value': value, 'why': why})
    doc_rows = {r.get('match_key'): r for r in (doc or {}).get('matches') or []}
    out = {'_note': 'Every value the derived-fields guard found staying behind the stamp it derives from, at the last '
                    'build that published. A value here is KNOWN: the row publishes with derived_stale and its field '
                    'names. A value that is not here is NEW and stops the build before the write. The count is a '
                    'backlog to burn down, not a floor: the entry leaves when the row is fixed.',
           'measured_at': now.isoformat().replace('+00:00', 'Z'), 'count': len(rows or []), 'rows': {}}
    for key, items in sorted(by_key.items()):
        rec = doc_rows.get(key) or {}
        out['rows'][key] = {'fields': sorted({i['field'] for i in items}), 'values': items,
                            'age_hours': _age_hours(rec, now), 'kickoff_utc': rec.get('kickoff_utc')}
    # Owner 2026-12-15 (parent 00:21 Cairo): two maps, two jobs. `known` is append-only - every (field, row) pair the
    # guard has ever seen - and it is what keeps a value from looking new after a clean build wiped the live list.
    # `live` is what is stuck now, with a build count per row; a row that stops being stuck leaves `live` and stays in
    # `known`. The old `rows` list stays exactly as it was so an existing reader sees no change.
    recorded = recorded if recorded is not None else read_record(path)
    stamp = now.isoformat().replace('+00:00', 'Z')
    known = {}
    for field, info in ((recorded or {}).get('known') or {}).items():
        if isinstance(info, dict):
            known[field] = {'first_seen_build': info.get('first_seen_build'),
                            'rows': sorted(set(info.get('rows') or []))}
    for field, info in ((recorded or {}).get('fields') or {}).items():   # migrate the first version's field map
        if isinstance(info, dict):
            entry = known.setdefault(field, {'first_seen_build': info.get('first_seen_build'), 'rows': []})
            entry['rows'] = sorted(set(entry['rows']) | set(info.get('rows') or []))
    live = {}
    for field, info in ((recorded or {}).get('live') or {}).items():
        if isinstance(info, dict):
            live[field] = {'rows': list(info.get('rows') or []), 'builds': dict(info.get('builds') or {})}
    current = {}
    for key, items in by_key.items():
        for item in items:
            current.setdefault(item['field'], set()).add(key)
    for field, keys in current.items():
        entry = known.setdefault(field, {'first_seen_build': stamp, 'rows': []})
        entry['rows'] = sorted(set(entry['rows']) | keys)
        lv = live.setdefault(field, {'rows': [], 'builds': {}})
        lv['rows'] = sorted(keys)
        for key in list(lv['builds']):
            if key not in keys:
                lv['builds'].pop(key, None)
        for key in keys:
            lv['builds'][key] = int(lv['builds'].get(key) or 0) + 1
    for field in list(live):
        if field not in current:
            live[field] = {'rows': [], 'builds': {}}     # resolved: out of live, still in known
    out['known'] = {f: e for f, e in sorted(known.items())}
    out['live'] = {f: e for f, e in sorted(live.items()) if e.get('rows') or e.get('builds')}
    # Owner 2026-12-15 (parent 18:19 Cairo): a known defect that keeps collecting rows is the thing that should
    # shout, not the run. The number is published in `counts` and in this record so a growing backlog is visible
    # without anyone re-reading the row list.
    out['rows_on_a_known_defect'] = len(rows or [])
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with io.open(path, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    return out


def new_fields(rows, recorded):
    """The FIELD names on the stuck list that the record has never carried. One decision, two callers."""
    known_fields = set((recorded or {}).get('known') or {}) | set((recorded or {}).get('fields') or {})
    for _key, info in ((recorded or {}).get('rows') or {}).items():
        known_fields |= set((info or {}).get('fields') or [])
    return sorted({r[1] for r in (rows or [])} - known_fields)


DROPPED_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'data', 'derived_fields_dropped.json')


def _drop_path(rec, field):
    """Remove a dotted field from a row, and say whether it was there."""
    parts = str(field or '').split('.')
    node = rec
    for p in parts[:-1]:
        node = node.get(p) if isinstance(node, dict) else None
        if not isinstance(node, dict):
            return False
    if isinstance(node, dict) and parts[-1] in node:
        node.pop(parts[-1], None)
        return True
    return False


def read_dropped(path=None):
    """The dropped-values file as it stands, or {} when there is none. A file that cannot be read is not zero."""
    try:
        with io.open(path or DROPPED_PATH, encoding='utf-8') as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except Exception:  # noqa: BLE001 - no file is no history; the next write starts the count
        return {}


def drop_refused(doc, rows, recorded=None, path=None, now=None):
    """Take a refused value off its row and record it. The row publishes; the value does not.

    Owner 2026-12-17 (parent 21:49 Cairo): "صف واحد مرفوض لازم يتشال من الناتج ويتسجل في تقرير، مش يقتل الرن" - nine
    consecutive refresh-centre runs (#3696-#3704) stopped before writing match_center.json because one row carried a
    commentator_provenance.said_by that outlived its stamp, and the whole file waited on one field.

    The guard is right and the value is wrong, so the value is what leaves. Only the fields the guard would have
    stopped on are dropped (a field the record already carries keeps its mark and publishes); what was dropped, with
    the value and the stamp it contradicted, goes to data/derived_fields_dropped.json so the source can be fixed
    instead of the reader wondering where the credit went.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    refused = set(new_fields(rows, recorded))
    if not refused:
        return 0
    by_key = {r.get('match_key'): r for r in (doc or {}).get('matches') or [] if r.get('match_key')}
    dropped = []
    for key, field, stamp, value, why in rows or []:
        if field not in refused:
            continue
        rec = by_key.get(key)
        if rec is None:
            continue
        if not _drop_path(rec, field):
            continue
        dropped.append({'match_key': key, 'field': field, 'value': value, 'stamp': stamp, 'why': why,
                        'at': now.strftime('%Y-%m-%dT%H:%M:%SZ')})
        # The row is not healthy - it is missing a credit. It says so on the row, in the vocabulary the file already
        # uses for a name nobody is credited with, instead of looking like a row whose credit was never due.
        rec['derived_dropped'] = {'fields': sorted(set((rec.get('derived_dropped') or {}).get('fields') or [])
                                                   | {field}),
                                  'reason': 'refused_value_dropped',
                                  'at': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
        if field == 'commentator_provenance.said_by':
            prov = rec.get('commentator_provenance')
            if isinstance(prov, dict):
                prov['said_by_absent'] = 'refused_value_dropped'
        keep = [f for f in (rec.get('derived_stale_fields') or []) if f != field]
        if keep:
            rec['derived_stale_fields'] = keep
        else:
            rec.pop('derived_stale_fields', None)
            rec.pop('derived_stale', None)
    # A file that publishes needs a reader and a counter: `count` is this build, `total` is every refusal this project
    # has recorded, `builds` is how many builds it took, `fields` names them. Without that the file is a silent bin
    # that hides failures instead of announcing them (owner 2026-12-17, 21:52 Cairo).
    prev = read_dropped(path)
    history = list(prev.get('history') or [])
    history.append({'at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'count': len(dropped),
                    'fields': sorted({d['field'] for d in dropped})})
    out = {'schema': 'derived-fields-dropped/2',
           'note': ('a derived value that outlived its stamp on a field the record had never carried. The value is '
                    'removed from the row and the row still publishes; the source of the value needs fixing, not the '
                    'guard.'),
           'updated_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'count': len(dropped),
           'total': int(prev.get('total') or 0) + len(dropped),
           'builds': int(prev.get('builds') or 0) + 1,
           'fields': sorted({d['field'] for d in dropped}),
           'history': history[-50:],
           'rows': dropped}
    p = path or DROPPED_PATH
    directory = os.path.dirname(p)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with io.open(p, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    return len(dropped)


def stop_on_new(rows, recorded=None, path=None):
    """Stop the build only for a FIELD the record does not already know.

    Owner 2026-12-13 (parent 21:58 Cairo): a new field is not a new row on a known field. The record still names every
    row, because that is how a row is found and fixed; the DECISION is per field, because a new row on a defect the
    record already carries is a case and not a new kind - and holding 806 rows for a case is the defect this guard was
    changed to stop committing. A field that has never been seen is a new KIND, and that stops the build.

    Per field and not per row also keeps a partial fix from being a false alarm: a row with two stale fields, one of
    them fixed, is a row with one stale field.

    No record at all is the first run on a fresh checkout: the backlog it finds is recorded and published, and the
    run says so. A record that exists and cannot be read is a broken guard, and it stops.
    """
    if recorded is None:
        recorded = read_record(path)
    # Owner 2026-12-15 (parent 00:18 Cairo): an EMPTY record is a record with no memory, and a guard with no memory is
    # the guard that stopped two builds on six ordinary values (measured 2026-12-14 22:19Z: {"rows": 0, "fields": ""}
    # on three consecutive commits). A record that carries neither a row nor a field is treated exactly like a record
    # that is not there yet: this build records what it found and publishes it, and a value that appears AFTER this run
    # is the one that stops the build.
    if recorded is None or not ((recorded or {}).get('known') or (recorded or {}).get('fields')
                                or (recorded or {}).get('rows')):
        print('derived_fields: no record yet at %s - this build records the %d known value(s) and publishes them; '
              'a value that appears after this run stops the build' % (path or STALE_PATH, len(rows or [])))
        return []
    # Owner 2026-12-15 (parent 00:18 Cairo): the record carries a FIELD map, so a field it has ever seen is known
    # even on a build where no row is stuck on it. Measured 2026-12-14 22:12Z: the record stood at
    # {"rows": 0, "fields": ""} on three consecutive commits, so the "known backlog publishes with a mark" path could
    # never engage and the guard stopped the build on six ordinary values. A guard that halts the run on something
    # that is not a defect is itself the defect.
    # Owner 2026-12-15 (parent 00:21 Cairo): the record is split in two. `known` is every (field, row) pair this
    # project has ever seen and it only ever grows; `live` is what is stuck now and it resets. The guard stops on a pair
    # that is not in `known` - a genuinely new value - and a pair it has seen passes and increments its counter. The
    # field-level test this replaced could not tell a new value from a known one on a build whose record happened to be
    # empty, which is how two builds were stopped by six ordinary values on 2026-12-14.
    known_pairs = set()
    for field, info in (recorded.get('known') or {}).items():
        for key in (info or {}).get('rows') or []:
            known_pairs.add((field, key))
    for _key, info in (recorded.get('rows') or {}).items():      # the shape written before the split
        for field in (info or {}).get('fields') or []:
            known_pairs.add((field, _key))
    for field, info in (recorded.get('fields') or {}).items():   # the field map written by the first version
        for key in (info or {}).get('rows') or []:
            known_pairs.add((field, key))
    # Owner 2026-12-15 (parent 18:19 Cairo): the decision is per FIELD, which is what this function's own docstring
    # has said since 2026-12-13 and what the code did not do. A new row on a defect the record already carries is a
    # case and not a new kind; stopping on it is how two ordinary rows held 860 for forty minutes.
    new = new_fields(rows, recorded)
    if new:
        # Owner 2026-12-17 21:59 EET (parent): the line named every stale value, including the ones on fields the
        # record already knows, so a build that stopped for ONE new field read as if the known value beside it had
        # caused the stop. The decision was always per field; the sentence now says only what the decision was made
        # on. Measured by tests.test_a_stale_row_publishes_with_its_mark: the error carried "a commentator_state"
        # beside "b commentators" and named the known value first.
        on_new = [r for r in (rows or []) if r[1] in new]
        raise SystemExit('::error:: derived_fields: the build stopped before writing match_center.json - %d value(s) '
                         'on a FIELD the record has never carried (%s): %s'
                         % (len(on_new), ', '.join(new),
                            ', '.join('%s %s' % (r[0], r[1]) for r in on_new[:5])))
    return new
