"""One fixture, one key: move a served file onto the centre's key space.

Owner 2026-12-08. The centre keys a fixture `date|HH:MM|ys:<home id>|ys:<away id>`. Four served files keyed some of
their rows by team *name* instead (`2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto`), and a reader that computes
the centre's key finds nothing under a name key. Measured 2026-12-08: match_events 191 of its 233 rows, match_scorers
261 of 623, ys_lineups 67 of 67, expected_lineups 30 of 107.

The map is not guessed and no name is compared. `match_center.json` already records the keys it replaced on each row
it moved - `legacy_keys` - so the centre itself says which old key belongs to which fixture. Measured coverage of the
name-keyed rows against that record: 190/191, 258/261, 67/67, 30/30. A row whose own id field carries a match id
that another file has already paired with a centre key is resolved the same way, on the id.

Three rules this module keeps:

* a row that cannot be resolved keeps its own key and is **counted**, never nulled and never dropped;
* a resolved row keeps the key it came from, on the row (`legacy_key`, `legacy_keys`) and in the document
  (`key_map`), so a reader holding the old key still finds the row;
* when the target key already exists, the two rows are the same fixture stored twice. The canonical row wins and the
  old row only fills fields it lacks; the merge is counted, and `merged_fields` on the row says what came from where.
"""
import json

CANON_MARK = 'ys:'


def is_canonical(key):
    """True for the shape the app builds: date|HH:MM|ys:home|ys:away."""
    return isinstance(key, str) and CANON_MARK in key


def legacy_map(centre_rows):
    """{old key: centre key} from the centre's own record of the keys it replaced.

    Only `legacy_keys` is read. `rejected_legacy_keys` records keys the centre refused - a refused key is not a
    mapping, and using it would join a row to a fixture the centre decided it did not belong to.
    """
    out = {}
    for r in centre_rows or ():
        mk = (r or {}).get('match_key')
        if not is_canonical(mk):
            continue
        for k in (r.get('legacy_keys') or ()):
            if isinstance(k, str) and k and k != mk:
                out.setdefault(k, mk)
    return out


def id_map(rows, field, key_field='match_key'):
    """{id: centre key} for every row that carries both. Only canonical keys are recorded."""
    out = {}
    for r in rows or ():
        v = (r or {}).get(field)
        k = r.get(key_field)
        if v not in (None, '', 0) and is_canonical(k):
            out.setdefault(str(v), k)
    return out


SCORER_GROUP = ('scorers', 'scorers_state', 'scorers_source', 'scorers_note')


def _empty(v):
    return v is None or v == '' or v == [] or v == {}


def merge_rows(canonical, old, old_key):
    """The canonical row wins, except where winning would lose a payload. Nothing is dropped silently.

    Measured 2026-12-08 on match_scorers: 229 of the name-keyed rows were the same fixture already in the file under
    the centre's key, but the canonical row was the *emptier* one - it had been seeded from the centre with
    `scorers: []` / `scorers_state: not_parsed` while the old row carried the parsed list. "Canonical wins" alone
    lost 725 scorer entries. So:

    * a payload group moves whole from the old row when the canonical row has none of it (a list and the state that
      describes it never come from two different generations);
    * when both carry a non-empty payload and they disagree, the canonical one is published and the old one is kept
      on the row as `scorers_previous` - the shape `build_match_events.py` already uses for `events_previous`;
    * everything else is canonical, and every field taken from the old row is named in `merged_fields`.
    """
    merged = dict(old)
    merged.update({k: v for k, v in canonical.items() if k != 'match_key'})
    merged['match_key'] = canonical['match_key']
    taken = [k for k in old if k != 'match_key' and k not in canonical]
    if _empty(canonical.get('scorers')) and not _empty(old.get('scorers')):
        for f in SCORER_GROUP:
            if old.get(f) not in (None, ''):
                merged[f] = old[f]
                if f not in taken:
                    taken.append(f)
    elif canonical.get('scorers') and old.get('scorers') and canonical['scorers'] != old['scorers']:
        merged['scorers_previous'] = old['scorers']
    taken = sorted(taken)
    if taken:
        merged['merged_fields'] = taken
    keys = list(canonical.get('legacy_keys') or ())
    if old_key and old_key not in keys:
        keys.append(old_key)
    merged['legacy_keys'] = keys
    merged['legacy_key'] = old_key
    return merged


def rekey_rows(rows, lmap, id_maps=None, id_fields=(), allow_merge=True):
    """Rekey `rows` in place-order. Returns (rows_out, counts, key_map).

    Resolution order per row: the centre's own legacy record, then the row's own id. A row already on a canonical
    key is left alone, so a second run changes nothing and reports every row as already_canonical.
    """
    id_maps = id_maps or {}
    out, order = {}, []
    counts = {'rows_in': len(rows), 'rows_out': 0, 'already_canonical': 0, 'duplicate_canonical': 0,
              'rekeyed_by_legacy': 0, 'rekeyed_by_id': 0, 'merged': 0, 'unkeyed_name_key': 0,
              'rows_without_key': 0, 'keyed_from_id_without_key': 0, 'superseded': 0, 'unkeyed_reasons': {},
              # sub-count of rekeyed_by_legacy: rows that already had the centre's shape but sat on a key the
              # centre replaced. Not added to `counted` - it is a bucket inside rekeyed_by_legacy, not beside it.
              'rekeyed_canonical_legacy': 0}
    key_map = {}

    def unkeyed(reason):
        counts['unkeyed_name_key'] += 1
        counts['unkeyed_reasons'][reason] = counts['unkeyed_reasons'].get(reason, 0) + 1

    for row in rows or ():
        old = row.get('match_key')
        # 2026-12-12 (parent): a key the centre replaced is not a key this file may keep, even when it has the
        # centre's shape. `2026-12-12|17:30|ys:101918|ys:101916` carries `ys:`, so the shortcut below kept it while
        # the centre had moved that fixture to 16:00 - one fixture published under two keys, and every counter built
        # on the file counted the match twice. The centre's own record of what it replaced is what decides, not the
        # shape of the string.
        moved_by_centre = isinstance(old, str) and old in lmap
        if is_canonical(old) and not moved_by_centre:
            if old in out and allow_merge:
                out[old] = merge_rows(out[old], row, old)
                counts['duplicate_canonical'] += 1
                counts['merged'] += 1
                continue
            out[old] = row
            order.append(('key', old))
            counts['already_canonical'] += 1
            continue
        if not isinstance(old, str) or not old:
            # a row with no key at all still belongs to the file. When it carries an id that resolves it is keyed
            # from that id; otherwise it is kept where it is and counted, never dropped.
            got = None
            for f in id_fields:
                v = row.get(f)
                if v in (None, '', 0):
                    continue
                t = (id_maps.get(f) or {}).get(str(v))
                if t:
                    got = t
                    break
            if not got:
                counts['rows_without_key'] += 1
                counts['unkeyed_reasons']['no_key'] = counts['unkeyed_reasons'].get('no_key', 0) + 1
                order.append(('obj', row))
                continue
            counts['keyed_from_id_without_key'] += 1
            counts['rekeyed_by_id'] += 1
            if got in out:
                out[got] = merge_rows(out[got], row, None)
                counts['merged'] += 1
                if 'scorers_previous' in out[got]:
                    counts['superseded'] += 1
                continue
            new = dict(row)
            new['match_key'] = got
            out[got] = new
            order.append(('key', got))
            continue
        target, how = lmap.get(old), 'legacy'
        if not target:
            for f in id_fields:
                v = row.get(f)
                if v in (None, '', 0):
                    continue
                t = (id_maps.get(f) or {}).get(str(v))
                if t:
                    target, how = t, 'id'
                    break
        if not target:
            has_id = any(row.get(f) not in (None, '', 0) for f in id_fields)
            unkeyed('not_in_centre' if has_id else 'no_id_in_row')
            out[old] = row
            order.append(('key', old))
            continue
        key_map[old] = target
        counts['rekeyed_by_legacy' if how == 'legacy' else 'rekeyed_by_id'] += 1
        if moved_by_centre:
            counts['rekeyed_canonical_legacy'] += 1
        if target in out:
            if allow_merge:
                out[target] = merge_rows(out[target], row, old)
                counts['merged'] += 1
                if 'scorers_previous' in out[target]:
                    counts['superseded'] += 1
                continue
            # merge refused: the row keeps its own key rather than replacing the one already there
            unkeyed('target_taken')
            out[old] = row
            order.append(('key', old))
            continue
        new = dict(row)
        new['match_key'] = target
        new['legacy_key'] = old
        keys = list(row.get('legacy_keys') or ())
        if old not in keys:
            keys.append(old)
        new['legacy_keys'] = keys
        out[target] = new
        order.append(('key', target))

    counts['rows_out'] = len(order)
    counts['superseded'] = sum(1 for t, v in order if t == 'key' and 'scorers_previous' in out[v])
    return [out[v] if t == 'key' else v for t, v in order], counts, key_map


def apply_to_doc(rows, centre_rows, id_fields=(), extra_id_rows=(), allow_merge=True):
    """The one call a builder makes. Returns (rows_out, counts, key_map) with the counters ready to publish."""
    lmap = legacy_map(centre_rows)
    id_maps = {}
    for f in id_fields:
        m = id_map(extra_id_rows, f)
        m.update(id_map(rows, f))
        id_maps[f] = m
    rows_out, counts, key_map = rekey_rows(rows, lmap, id_maps=id_maps, id_fields=id_fields, allow_merge=allow_merge)
    counts['centre_legacy_keys'] = len(lmap)
    # every input row is in exactly one of these buckets, and every resolved row is in rekeyed_by_* whether it
    # landed on a free key or merged into one already there
    counted = (counts['already_canonical'] + counts['duplicate_canonical'] + counts['rekeyed_by_legacy']
               + counts['rekeyed_by_id'] + counts['unkeyed_name_key'] + counts['rows_without_key'])
    if counted != counts['rows_in']:
        raise AssertionError('rekey accounting is off: %d rows bucketed of %d' % (counted, counts['rows_in']))
    # 2026-12-12 (parent): one fixture, one row. A builder that appends after rekeying can still publish the same
    # key twice - match_live did, on a live match - so the last step of the one call every builder makes is the
    # check itself. It raises rather than publishing: a duplicate row doubles every count under it.
    assert_one_row_per_key(rows_out)
    return rows_out, counts, key_map


def assert_one_row_per_key(rows):
    """Raise on a served file that carries one fixture key more than once."""
    seen = {}
    for r in rows or ():
        k = (r or {}).get('match_key')
        if k in (None, ''):
            continue
        seen[k] = seen.get(k, 0) + 1
    dup = sorted(k for k, n in seen.items() if n > 1)
    if dup:
        raise AssertionError('one fixture, one row: %d key(s) appear more than once, first: %s' % (len(dup), dup[0]))
    return len(seen)


def load_centre_rows(path):
    """Centre rows, or [] when the file is missing - a builder must never crash on a missing input."""
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(doc, list):
        return doc
    return doc.get('matches') or []


def rows_of_doc(doc):
    """The rows of a served document, whichever container it uses: a list under matches/rows/fixtures, or a dict
    keyed by match_key (team_stats.json and match_satellite.json use both shapes at different times)."""
    for k in ('matches', 'rows', 'fixtures'):
        v = doc.get(k)
        if isinstance(v, list):
            return v
        if isinstance(v, dict):
            out = []
            for key, row in v.items():
                if isinstance(row, dict):
                    row = dict(row)
                    row.setdefault('match_key', key)
                    out.append(row)
            return out
    return []


def unkeyed_counts(rows, centre_rows):
    """How much of a file is not joinable on the centre's key, without changing a single key.

    For a file whose rows carry no id of their own this is the whole answer: `centre_records_it` counts rows the
    centre already maps from an old key (so they are joinable today, through that record), `no_record` counts rows
    nothing maps, and `no_key` counts rows that carry no key at all.
    """
    lmap = legacy_map(centre_rows)
    out = {'rows': 0, 'canonical': 0, 'name_keyed': 0, 'centre_records_it': 0, 'no_record': 0, 'no_key': 0,
           'centre_legacy_keys': len(lmap)}
    for row in rows or ():
        out['rows'] += 1
        k = row.get('match_key')
        if not k:
            out['no_key'] += 1
        elif is_canonical(k):
            out['canonical'] += 1
        else:
            out['name_keyed'] += 1
            if k in lmap:
                out['centre_records_it'] += 1
            else:
                out['no_record'] += 1
    return out
