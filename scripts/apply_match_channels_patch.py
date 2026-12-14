"""Apply a matcher's match_channels patch: a corrected kickoff re-keys its row in place.

Owner 2026-12-07: match_key is `utc date|HH:MM|ys id|ys id`, so correcting a kickoff time mints a new key. The
append path (fixture_layer_merge.py) would then publish the corrected fixture beside the wrong one - two rows for
one match, one of them at a time nobody plays. So a correction never appends: it moves the existing row onto the new
key, keeps the retired key in legacy_keys, and carries the new time's provenance. A retired key can never come back:
both this script and the append path refuse a key that any row lists in legacy_keys or that the patch's key_map names.

Only the time and its provenance move. A correction says nothing about a channel, a crest, a commentator or a match
state, so those fields stay exactly as the row already had them - the patch row's empty pairs/broadcasts are not an
instruction to clear a stated channel.

Refusals are whole-patch: one bad correction lands none of them. Applying the same patch twice is a no-op, not a
second edit.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import match_identity  # noqa: E402

KEY = re.compile(r'^(\d{4}-\d{2}-\d{2})\|(\d{2}:\d{2})\|(ys:\d+)\|(ys:\d+)$')
# Owner 2026-12-08 (parent, 06:05): a fixture whose kickoff the organiser never announced publishes no time, so
# its key carries NA in the time field (docs/key-space.md, the same shape the gate excuses). It moves exactly like
# a correction - the retired key names a time nobody announced - but it is only accepted when the row says so:
# kickoff_time_unknown true, a written reason, and no kickoff_utc at all.
NA_KEY = re.compile(r'^(\d{4}-\d{2}-\d{2})\|NA\|(ys:\d+)\|(ys:\d+)$')
ISO = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')

# what a correction may write: when the fixture is played, and how that time was established
CORRECTED = ('date', 'kickoff_utc', 'kickoff_gmt', 'match_key', 'canon', 'key_basis',
             'kickoff_source', 'kickoff_sources', 'kickoff_source_count', 'kickoff_agreement',
             'kickoff_state', 'kickoff_source_agreement', 'kickoff_conflict', 'kickoff_conflict_source',
             # a not-announced row publishes no time, so the statement of that has to move with the key
             'kickoff_time_unknown', 'kickoff_reason_ar', 'kickoff_evidence', 'kickoff_source_time',
             'kickoff_policy', 'kickoff_slot_unusual',
             # Pipeline parent 2026-12-10 (0224): a corrected time is a change, and the row has to carry the value
             # it left or the reading it refused. The contract lane has written these three since 2026-12-07
             # (scripts/apply_kickoff_contract.py:105-112); a correction that arrives through this applier was
             # dropped here, so the row published the new time and nothing said the old one existed.
             'kickoff_corrected_from', 'kickoff_corrected_source', 'kickoff_corrected_note',
             'kickoff_corrected_gap_minutes',
             # a refused reading travels with the correction that refused it: the row carries the read it did not
             # publish beside the time it did, so the losing read is named instead of dropped
             'kickoff_conflict')


def _pair(key):
    m = KEY.match(str(key or '')) or NA_KEY.match(str(key or ''))
    if not m:
        return (None, None)
    if NA_KEY.match(str(key or '')):
        g = NA_KEY.match(str(key or ''))
        return (g.group(2), g.group(3))
    return (m.group(3), m.group(4))


def _announced_key_ok(new_key, row):
    """The row's time and its key must agree: an NA key publishes no time and says why, a dated key names it."""
    ko = str(row.get('kickoff_utc') or '')
    if NA_KEY.match(str(new_key or '')):
        g = NA_KEY.match(str(new_key or ''))
        return (not ko
                and row.get('kickoff_time_unknown') is True
                and str(row.get('kickoff_reason_ar') or '').strip() != ''
                and str(row.get('date') or '')[:10] == g.group(1))
    m = KEY.match(str(new_key or ''))
    return bool(ISO.match(ko)) and ko[:10] == m.group(1) and ko[11:16] == m.group(2)


def retired_keys(feed):
    """Every key that has been moved away from: a row's legacy_keys, its rekeyed_from, its rejected keys, and
    the patch file's key_map."""
    out = set()
    for m in feed.get('matches') or []:
        for k in m.get('legacy_keys') or []:
            out.add(k)
        if m.get('rekeyed_from'):
            out.add(m['rekeyed_from'])
        for rk in match_identity.rejected_keys(m):
            out.add(rk)
    return out


def _drop_retired_from_legacy(row, retired_key):
    """A retired key names the old time, so it cannot be a legacy alias of the row that carries it.

    legacy_keys promises the same kickoff as its row (tests/test_legacy_key_kickoff.py), and a correction moves the
    row off the time the retired key names. The retired key belongs in rejected_legacy_keys with its reason; leaving
    it in both lists makes the row say the key is an alias and a refusal at once.
    """
    vals = row.get('legacy_keys')
    if not vals:
        return
    kept = [k for k in vals if match_identity.rejected_key(k) != retired_key]
    if kept:
        row['legacy_keys'] = kept
    else:
        row.pop('legacy_keys', None)


def apply_set_fields(feed, patch):
    """`ops` of kind `set_fields`: named fields on a named fixture, applied only when `from` is what the file holds.

    2026-12-14 (parent 14:14 Cairo): the channels lane hands its corrections over as `ops`, and no applier in this repo
    read that shape - 22 operations and 35 field changes with a `from` written beside every `to`. A `from` that does
    not match the file is a refusal, not an overwrite: a patch built against a different read is how a value nobody
    checked replaces one somebody did.
    """
    rows = feed.get('matches') or []
    by_key = {m.get('match_key'): m for m in rows}
    applied = problems = None
    applied = 0
    already = 0
    problems = []
    for op in patch.get('ops') or []:
        kind = str(op.get('kind') or '')
        key = op.get('match_key')
        if kind != 'set_fields':
            problems.append('%s: unknown op kind %r' % (key, kind))
            continue
        row = by_key.get(key)
        if row is None:
            problems.append('%s: no row carries this key' % key)
            continue
        for ch in op.get('changes') or []:
            field = ch.get('field')
            if not field:
                problems.append('%s: a change with no field' % key)
                continue
            now = row.get(field)
            want = ch.get('to')
            # a second run of the same patch is not a refusal: the file already holds what the patch asks for
            if 'to' in ch and now == want:
                already += 1
                continue
            if 'from' in ch and now != ch.get('from'):
                problems.append('%s.%s: the file holds %r, the patch expects %r' % (key, field, now, ch.get('from')))
                continue
            if want is None:
                row.pop(field, None)
            else:
                row[field] = want
            applied += 1
    return {'applied': applied, 'already': already, 'refused': len(problems), 'problems': problems}


def apply_patch(feed, patch):
    """Apply patch to feed in place. Returns the counts and every refusal; a refusal changes nothing."""
    out = {'before': len(feed.get('matches') or []), 'rekeyed': 0, 'appended': 0, 'skipped': 0, 'problems': []}
    rows = feed.setdefault('matches', [])
    by_key = {m.get('match_key'): m for m in rows}
    key_map = dict(patch.get('key_map') or {})
    retired = retired_keys(feed) | set(key_map)
    problems = []

    def bad(msg):
        problems.append(msg)

    _sf = apply_set_fields(feed, patch)
    out['set_fields'] = {'applied': _sf['applied'], 'already': _sf['already'], 'refused': _sf['refused']}
    for _msg in _sf['problems']:
        bad(_msg)
    for c in patch.get('corrections') or []:
        old_key, new_key, row = c.get('retired_key'), c.get('new_key'), c.get('row') or {}
        if not (KEY.match(str(old_key or '')) or NA_KEY.match(str(old_key or ''))) \
                or not (KEY.match(str(new_key or '')) or NA_KEY.match(str(new_key or ''))):
            bad('%s -> %s: a key is not the id-pair shape' % (old_key, new_key)); continue
        if _pair(old_key) != _pair(new_key):
            bad('%s -> %s: the two keys name different clubs' % (old_key, new_key)); continue
        if str(row.get('match_key')) != str(new_key):
            bad('%s: the patch row carries key %r' % (new_key, row.get('match_key'))); continue
        ko = str(row.get('kickoff_utc') or '')
        m = KEY.match(new_key)
        if not _announced_key_ok(new_key, row):
            bad('%s: kickoff_utc %r disagrees with the new key' % (new_key, ko)); continue
        old = by_key.get(old_key)
        if old is None:
            cur = by_key.get(new_key)
            already = cur is not None and (
                old_key in (cur.get('legacy_keys') or [])
                or cur.get('rekeyed_from') == old_key
                or any(match_identity.rejected_key(j) == old_key
                       for j in cur.get('rejected_legacy_keys') or []))
            if already:
                out['skipped'] += 1     # this correction is already in the file
                continue
            bad('%s: no row carries the retired key' % old_key); continue
        if new_key in by_key:
            bad('%s: a row already carries the new key' % new_key); continue
        for side in ('home_slug', 'away_slug'):
            want = row.get(side)
            if want and old.get(side) and want != old.get(side):
                bad('%s: %s is %r on the row and %r in the patch' % (new_key, side, old.get(side), want)); continue
        out['rekeyed'] += 1

    fresh = list(patch.get('new_rows') or [])
    if patch.get('new_row'):
        fresh.insert(0, patch['new_row'])
    # one row per key, first wins: a patch that names the same fixture twice appends it once
    seen_fresh, uniq = set(), []
    for nr in fresh:
        k = str((nr.get('row') or {}).get('match_key') or '')
        if k in seen_fresh:
            continue
        seen_fresh.add(k)
        uniq.append(nr)
    fresh = uniq
    for nr in fresh:
        row = nr.get('row') or {}
        k = str(row.get('match_key') or '')
        if not KEY.match(k):
            bad('new row: key %r is not the id-pair shape' % k); continue
        if k in by_key:
            out['skipped'] += 1
            continue
        if k in retired:
            bad('new row: %s is a retired key' % k); continue
        ko = str(row.get('kickoff_utc') or '')
        m = KEY.match(k)
        if not ISO.match(ko) or ko[:10] != m.group(1) or ko[11:16] != m.group(2):
            bad('new row: kickoff_utc %r disagrees with its key' % ko); continue
        if not str(row.get('home_name_ar') or '').strip() or not str(row.get('away_name_ar') or '').strip():
            bad('new row: a club name is missing'); continue
        out['appended'] += 1

    if problems:
        out['problems'] = problems
        out['rekeyed'] = out['appended'] = out['skipped'] = 0
        return out

    # nothing is refused, so the edits land
    for c in patch.get('corrections') or []:
        old_key, new_key, row = c['retired_key'], c['new_key'], c['row']
        old = by_key.get(old_key)
        if old is None:
            continue                    # already applied, counted as a skip above
        # the retired key names the OLD time, so it cannot be a legacy key: legacy_keys promises the same kickoff
        # as the row that carries it (tests/test_legacy_key_kickoff.py). It is kept where a moved key belongs -
        # rekeyed_from, the patch's key_map, and rejected_legacy_keys with the reason.
        rejected = list(old.get('rejected_legacy_keys') or [])
        if not any(match_identity.rejected_key(j) == old_key for j in rejected):
            rejected.append({'key': old_key,
                             'why': 'retired by a kickoff correction to %s; the old key names the old time'
                                    % str(row.get('kickoff_utc') or new_key)})
        _drop_retired_from_legacy(old, old_key)
        for f in CORRECTED:
            if row.get(f) is not None:
                old[f] = row[f]
        # Owner 2026-12-08: a not-announced correction has to be able to write a null - the whole point is that
        # the row publishes no time. Only a field the op names in `clear` is cleared, so a normal correction still
        # cannot blank a field by leaving it out.
        for f in c.get('clear') or []:
            if f in CORRECTED:
                old[f] = None
        old['match_key'] = new_key
        old['rejected_legacy_keys'] = rejected
        old['rekeyed_from'] = old_key
        # a record naming the key the row now carries is not a record of a key it left
        match_identity.drop_self_keys(old)
        by_key.pop(old_key, None)
        by_key[new_key] = old
        retired.add(old_key)
    for nr in fresh:
        row = nr['row']
        if row['match_key'] in by_key:
            continue
        rows.append(row)
        by_key[row['match_key']] = row
    out['after'] = len(rows)
    return out



def apply_centre(centre, patch):
    """Move the same keys in match_center.json: the app joins the centre to the fixture it clicked."""
    out = {'moved': 0, 'absent': 0}
    rows = centre.get('matches') or []
    by_key = {r.get('match_key'): r for r in rows}
    for c in patch.get('corrections') or []:
        old_key, new_key, row = c.get('retired_key'), c.get('new_key'), c.get('row') or {}
        if old_key not in by_key:
            out['absent'] += 1
            continue
        if new_key in by_key:
            continue
        r = by_key.pop(old_key)
        # Owner 2026-12-09 (parent): the centre copies the time and stopped there, so a correction landed on the
        # row with no `kickoff_policy` and with `kickoff_sources` still stating the old value - the row contradicted
        # itself. The same fields apply_patch copies on the channel row are copied here, so the three files carry one
        # story: the time, the reason it moved, and the reading it came from.
        for f in CORRECTED:
            if row.get(f) is not None:
                r[f] = row[f]
        r['match_key'] = new_key
        r['date'] = row.get('date') or str(row.get('kickoff_utc') or '')[:10]
        r['kickoff_utc'] = row.get('kickoff_utc')
        if 'canon' in r:
            r['canon'] = row.get('canon')
        rejected = list(r.get('rejected_legacy_keys') or [])
        if not any(match_identity.rejected_key(j) == old_key for j in rejected):
            rejected.append({'key': old_key,
                             'why': 'retired by a kickoff correction to %s; the old key names the old time'
                                    % str(row.get('kickoff_utc') or new_key)})
        _drop_retired_from_legacy(r, old_key)
        r['rejected_legacy_keys'] = rejected
        r['rekeyed_from'] = old_key
        # the same rule the channels row follows: a record naming the key the row now carries is not a record of a
        # key it left, and a correction that moves a key back leaves that record behind unless it is dropped here
        match_identity.drop_self_keys(r)
        by_key[new_key] = r
        out['moved'] += 1
    return out


def apply_stats(stats, patch):
    """Move the same keys in match_stats.json and repoint its key_map, so a stats row is not orphaned."""
    out = {'moved': 0, 'absent': 0}
    rows = stats.get('matches') or []
    by_key = {r.get('match_key'): r for r in rows}
    km = stats.setdefault('key_map', {})
    for c in patch.get('corrections') or []:
        old_key, new_key, row = c.get('retired_key'), c.get('new_key'), c.get('row') or {}
        if old_key not in by_key:
            out['absent'] += 1
            km.pop(old_key, None)
            continue
        if new_key in by_key:
            continue
        r = by_key.pop(old_key)
        # Owner 2026-12-09 (parent): the stats row carries the same story as the centre row it is keyed to.
        for f in CORRECTED:
            if row.get(f) is not None:
                r[f] = row[f]
        r['match_key'] = new_key
        if row.get('kickoff_utc'):
            r['kickoff_utc'] = row['kickoff_utc']
        r['rekeyed_from'] = old_key
        # Owner 2026-12-09 (parent 07:44): every mapping that pointed AT the old key follows it. This added
        # km[old]=new and left the entries whose target was old pointing at a key no row carries any more - which is
        # how 18:00|ghazl-el-mahalla|al-ahly-egypt kept pointing at a key the file had stopped carrying.
        for k, v in list(km.items()):
            if v == old_key:
                km[k] = new_key
        km[old_key] = new_key
        by_key[new_key] = r
        out['moved'] += 1
    # Owner 2026-12-09 (parent 07:46): a mapping whose target no row carries is worse than a missing one - a reader
    # counts it as a real row. Nothing that survives this loop points at a key the file does not serve. The old key
    # stays as a SOURCE (km[old] = new) because a client holding it must still resolve; that mapping's value is alive.
    live = set(by_key)
    out['dead_dropped'] = sum(1 for v in km.values() if v not in live)
    for k in [k for k, v in km.items() if v not in live]:
        km.pop(k, None)
    return out


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--patch', required=True)
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    a = ap.parse_args(argv)
    p = os.path.join(a.root, 'match_channels.json')
    feed = json.load(open(p, encoding='utf-8'))
    patch = json.load(open(a.patch, encoding='utf-8'))
    res = apply_patch(feed, patch)
    print(json.dumps({k: res[k] for k in ('before', 'after', 'rekeyed', 'appended', 'skipped', 'set_fields')
                      if k in res}))
    for x in res['problems'][:20]:
        print('  !', x)
    if res['problems']:
        return 1
    import sys
    sys.path.insert(0, os.path.join(a.root, 'scripts'))
    from feed_stamp import save_feed
    # 2026-12-14 (parent 14:14 Cairo): a patch whose only changes are `set_fields` wrote nothing - the save was
    # gated on rekeys and appends, so 35 field changes were applied in memory and dropped. The file is written
    # when any of the three moved.
    if res['rekeyed'] or res['appended'] or (res.get('set_fields') or {}).get('applied'):
        changed, stamp = save_feed(p, feed, scope={'merged': False, 'by': 'apply_match_channels_patch'})
        print('channels changed:', changed, '| marker', stamp)
    else:
        print('channels already carry the patch')
    # the centre and the stats are keyed by the same string: a correction that stops at match_channels leaves the
    # app's detail screen pointing at a key nothing else carries
    for name, fn in (('match_center.json', apply_centre), ('match_stats.json', apply_stats)):
        q = os.path.join(a.root, name)
        if not os.path.exists(q):
            continue
        doc = json.load(open(q, encoding='utf-8'))
        side = fn(doc, patch)
        print(name, side)
        if side['moved']:
            ch, st = save_feed(q, doc)
            print('  changed:', ch, '| marker', st)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(None if len(__import__('sys').argv) < 2 else __import__('sys').argv[1:]))
