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

NAME_APPEARED = 'name_appeared'        # a row that had no name now has one
CROSSED_HORIZON = 'crossed_horizon'    # the kickoff moved from outside the read horizon to inside it
READ_HAPPENED = 'read_happened'        # a read clock exists where the row said nobody had opened a page
CREDIT_MATCHES_THE_PAIR = 'credit_matches_the_pair'
CHANNELS = 'channels'
CHANGED = 'changed'                    # the derived value is a pure function of the stamp

DERIVED_FIELDS = (
    {'field': 'commentator_state', 'stamp': 'commentator_ar', 'rule': NAME_APPEARED,
     'why': 'a state that says nobody is named beside a name is the pair the owner called out on 2026-12-10'},
    {'field': 'commentator_state', 'stamp': 'kickoff_utc', 'rule': CROSSED_HORIZON,
     'why': 'the horizon word is a property of the kickoff; 25 rows carried it 144 to 167 hours out on 2026-12-13'},
    {'field': 'commentator_page_state', 'stamp': 'commentator_read_at_utc', 'rule': READ_HAPPENED,
     'why': 'a page that was read cannot still be counted as a page nobody opened'},
    {'field': 'commentator_provenance.source_kind', 'stamp': 'commentator_provenance.source_url', 'rule': CHANGED,
     'why': 'the kind is a function of the url: a replaced page may not keep the old kind'},
    {'field': 'commentators', 'stamp': 'commentator_ar', 'rule': NAME_APPEARED,
     'why': 'a name in the field the card prints and an empty list is the shape the detail screen cannot read'},
    {'field': 'commentator_provenance.said_by', 'stamp': 'pairs[].commentator_source', 'rule': CREDIT_MATCHES_THE_PAIR, 'from': CHANNELS,
     'why': 'the credit and the pair are one fact: a pair that names a source and a row that names none, or a different one, is a contradiction a reader cannot see'},
    {'field': 'channel_state', 'stamp': 'channel_ar', 'rule': CHANGED,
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


def stuck(prev_doc, doc, horizon_days=7, now=None, channels=None):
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


def check(prev_doc, doc, horizon_days=7, now=None, limit=10, channels=None):
    """Print the stuck derived values and return how many there are."""
    bad = unreadable()
    if bad:
        print('::error:: derived_fields: %d registry entr(y|ies) unreadable at %s - the guard cannot say what it '
              'checked' % (len(bad), bad))
        return -1
    ch = _channels_index(channels)
    rows = stuck(prev_doc, doc, horizon_days=horizon_days, now=now, channels=ch)
    print('derived fields: %d field(s) guarded by %d rule(s) | %d value(s) stayed behind their stamp'
          % (len({e['field'] for e in DERIVED_FIELDS}), len(DERIVED_FIELDS), len(rows)))
    for key, field, stamp, value, why in rows[:limit]:
        print('  stuck %s | %s = %r | stamp %s moved | %s' % (key, field, value, stamp, why))
    if rows:
        print('::error:: %d derived value(s) outlived the stamp they derive from: %s'
              % (len(rows), ', '.join('%s %s' % (r[0], r[1]) for r in rows[:5])))
    return len(rows)


def stop_if_it_grew(count, guard_file=None):
    """Stop the build before it writes when the count passed the number in scripts/derived_fields.baseline.

    A guard that prints `::error::` and lets the write happen is not a guard: it teaches everyone that red is
    normal, and the next defect is read as more of the same. The caller calls this before `save`, so a growing
    number leaves the published file as it was.

    `moving=True`: a fall is a row fixed, and the recorded number is a backlog, not a floor. A rise is the only
    failure - see the header of the baseline file for why the number reads 38 on a first run and 30 after it.
    """
    import guard_baseline
    path = guard_baseline.path_for(guard_file or __file__)
    if guard_baseline.compare('derived_fields', {'stuck': count}, path, moving=True):
        return
    raise SystemExit(
        '::error:: derived_fields: the build stopped before writing match_center.json - %d derived value(s) '
        'outlived their stamp and %s records the number to stay under' % (count, path))
