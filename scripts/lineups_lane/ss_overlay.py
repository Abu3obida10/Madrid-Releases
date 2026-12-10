#!/usr/bin/env python3
"""Merge SofaScore lineups into expected_lineups.json, only where 365 published no XI.

Input  : /tmp/expected_lineups.json            (the 365 lane's dataset, already built)
         /tmp/ss_lineups.json                  (resolver output: {"read_at": iso, "rows": [...]})
Output : /tmp/expected_lineups.json            rewritten in place, SofaScore sides added
         /tmp/ss_overlay_report.json           what changed

Rules (main's gate, 2026-12-07):
  - 365 first. A side that already has starters is never touched, so an XI is never blended.
  - the source is recorded per side and per fixture; the record says sofascore.
  - an empty or partial payload is not a lineup: a side is added only with a full eleven.
  - SofaScore carries no x/y, so the sides are rows only: has_field_positions false, x/y None.
  - the read time is this run's, never carried forward.
"""
import json, datetime, os, sys
# 2026-12-10 (owner): this inserted '/tmp' into sys.path when imported - a lane's old working directory, chosen for
# the whole process by a library module. `name_script` sits beside this file in the repo, so the repo copy is what
# gets imported and no directory outside the repo enters the path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import name_script

DS = '/tmp/expected_lineups.json'
SEEN = '/tmp/ss_seen.json'          # first sighting per fixture side, never overwritten
RETIRED = '/tmp/ss_retired.json'        # when a sheet was withdrawn, per fixture side: the next sighting is a NEW sheet
SS = '/tmp/ss_lineups.json'
REPORT = '/tmp/ss_overlay_report.json'
# the previous cycle's dataset: the only record of a side an earlier SofaScore pass added
CARRY = os.environ.get('SS_CARRY') or '/downloads/lineups/expected_lineups.prev.json'

POS = {'G': ('GK', 'حارس مرمى'), 'D': ('DF', 'الدفاع'), 'M': ('MF', 'الوسط'), 'F': ('FW', 'الهجوم')}
PHOTO = 'https://img.sofascore.com/api/v1/player/%s/image'
CARRIED_MAX_AGE_S = 3 * 3600   # a carried side older than this is dropped, never re-published as read
SS_RETIRED = 'carried_expired'   # the verdict a dropped carry leaves on the row, so the retirement travels


def side_players(players):
    out = []
    for p in players or []:
        code, ar_label = POS.get((p.get('pos') or '').upper(), ('', ''))
        pid = p.get('id')
        out.append({
            "player_id": ('ss:%s' % pid) if pid else None,   # namespaced: a SofaScore id must never resolve as a 365 id
            "player_id_source": 'sofascore',
            "shirt_number": int(p['num']) if str(p.get('num') or '').isdigit() else p.get('num'),
            "name_ar": p.get('ar'),
            "name_ar_source": 'sofascore' if p.get('ar') else None,
            "name_latin": p.get('name'),
            "position": code,
            "position_ar": ar_label,
            "photo": PHOTO % pid if pid else None,
            "photo_thumb": (PHOTO % pid) if pid else None,   # already 150x150 JPEG (18 KB measured)
            "x": None, "y": None,
        })
    return out


def main():
    ds = json.load(open(DS))
    try:
        ss = json.load(open(SS))
    except Exception:
        print('no SofaScore payload at', SS)
        return 0
    read_at = ss.get('read_at') or datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        retired = json.load(open(RETIRED))
    except Exception:
        retired = {}
    try:
        seen = json.load(open(SEEN))
    except Exception:
        seen = {}
    rows = {r['k']: r for r in (ss.get('rows') or []) if r.get('k')}
    added, skipped = [], []
    states = {}   # match_key -> why it did or did not produce a side: 'we asked and it had nothing' vs 'we could not ask'

    for f in ds.get('fixtures') or []:
        key = f.get('match_key')
        r = rows.get(key)
        if not r:
            continue
        ls = r.get('ls')
        n_players = sum(len((r.get(x) or {}).get('players') or []) for x in ('home', 'away'))
        if not r.get('ev'):
            states[key] = 'not_in_source'          # the fixture itself is not in SofaScore
        elif ls == 404 or (ls == 200 and n_players == 0):
            states[key] = 'none_in_source'         # asked, the source has nothing yet
        elif ls is None or (isinstance(ls, int) and ls >= 400):
            states[key] = 'unreachable'            # we could not ask
        else:
            states[key] = 'xi_available'
        had = {s: bool((f.get(s) or {}).get('starters')) for s in ('home', 'away')}
        if had['home'] and had['away']:
            skipped.append({'k': key, 'why': 'both sides already present, not overwritten'})
            continue
        confirmed = bool(r.get('confirmed'))
        status = 'confirmed' if confirmed else 'predicted'
        label = 'مؤكدة' if confirmed else 'متوقعة'
        new_sides = {}
        for s in ('home', 'away'):
            if had[s]:
                continue
            sd = r.get(s) or {}
            players = sd.get('players') or []
            if len(players) < 11:
                skipped.append({'k': key, 'side': s, 'why': 'players %d' % len(players)})
                continue
            new_sides[s] = {
                "team_name_ar": (f.get(s) or {}).get('team_name_ar') or f.get('%s_name_ar' % s),
                "team_id": (f.get(s) or {}).get('team_id'),
                "status": status,
                "status_label_ar": label,
                "status_source_ar": 'سوفا سكور',
                "formation": sd.get('formation') or sd.get('f'),
                "has_field_positions": False,
                "source": 'sofascore',
                "source_url": 'https://www.sofascore.com/event/%s' % r.get('ev'),
                "source_page_url": 'https://www.sofascore.com/event/%s' % r.get('ev'),
                "event_id": r.get('ev'),
                # Owner 2026-12-09 08:09 (parent): `first_seen_utc` describes the sheet that is on the screen NOW,
                # not the club. A side first seen at 00:07, withdrawn because the source had nothing at 04:59, and
                # published again at 06:08 is a NEW sheet - and the two fixtures that did exactly that would have
                # told the user a two-minute-old XI had been sitting there for six hours. So the sighting resets when
                # a withdrawn sheet comes back, and the oldest sighting ever is kept beside it, never reset.
                "first_seen_utc": (read_at if retired.get('%s|%s' % (key, s))
                                   else ((f.get(s) or {}).get('first_seen_utc')
                                         or seen.get('%s|%s' % (key, s)) or read_at)),
                "first_seen_ever_utc": (seen.get('%s|%s' % (key, s))
                                        or (f.get(s) or {}).get('first_seen_ever_utc')
                                        or (f.get(s) or {}).get('first_seen_utc') or read_at),
                "sources_seen": ['sofascore'],
                "single_source": True,
                "starters": side_players(players),
                "bench": [],
            }
        for s in new_sides:
            retired.pop('%s|%s' % (key, s), None)     # the new sheet is in: the next sighting is not a re-sighting
        if not new_sides:
            f['ss_state'] = states.get(key)
            continue
        for s, block in new_sides.items():
            f[s] = block
        f['state'] = 'both' if (f.get('home') or {}).get('starters') and (f.get('away') or {}).get('starters') else 'one_side'
        f['checked_at'] = read_at
        f['source_has_lineups'] = True
        f['ss_state'] = states.get(key)
        f['source'] = 'sofascore'
        f['source_url'] = 'https://www.sofascore.com/event/%s' % r.get('ev')
        f.pop('reason_ar', None)
        added.append({'k': key, 'sides': sorted(new_sides), 'confirmed': confirmed, 'event': r.get('ev')})

    # A payload only speaks about the fixtures it resolved this pass. The dataset is rebuilt from 365 every
    # cycle, so a side added by an earlier pass and absent from today's payload used to vanish with nothing
    # saying so (2026-12-08 14:06Z: eight SofaScore sides, four fixtures, dropped in one cycle). A writer with
    # nothing to say about a fixture must not erase what another read produced: a side the previous dataset
    # carries from this same source is carried over as it stood, with its own first sighting and its own read
    # time. A fixture the payload did resolve is never touched here, and 365 always wins.
    carried = []
    dropped = []
    try:
        _prev = {r.get('match_key'): r for r in (json.load(open(CARRY)).get('fixtures') or [])}
    except Exception as _e:
        _prev = {}
        print('carry source unreadable (%s): no side carried this pass' % _e)
    for f in ds.get('fixtures') or []:
        key = f.get('match_key')
        if key in rows or key not in _prev:
            continue
        p = _prev[key]
        fresh_365 = any(bool((f.get(s) or {}).get('starters')) for s in ('home', 'away'))
        take = {}
        for s in ('home', 'away'):
            if (f.get(s) or {}).get('starters'):
                continue
            pb = p.get(s) or {}
            if pb.get('source') == 'sofascore' and len(pb.get('starters') or []) >= 11:
                take[s] = pb
        if not take:
            continue
        # Owner 2026-12-09 07:34 Cairo (parent): "a carried sheet must not stay attached as if it were read".
        # This carry had no age bound: once a SofaScore side was in the file it came back on every build, for ever,
        # even when a fresh 365 read of the same game returned nothing. Two Egyptian fixtures were published as
        # `both` off a 00:07 read while the source answered empty at 04:59 and again live at 07:27. A carry now
        # only survives while it is younger than the window in which a sheet can still be current; past that it is
        # dropped and the row says the source carries no sheet, which is what a reader can act on.
        _read = p.get('checked_at')
        try:
            # fromisoformat on 3.10 refuses the trailing Z the rows carry, and a ValueError here would read as
            # "no age" - which is how a carry with no bound got published in the first place.
            _age = (datetime.datetime.now(datetime.timezone.utc)
                    - datetime.datetime.fromisoformat(str(_read).replace('Z', '+00:00'))).total_seconds() \
                if _read else None
        except (TypeError, ValueError):
            _age = None
        if not fresh_365 and _age is not None and _age > CARRIED_MAX_AGE_S:
            dropped.append({'k': key, 'sides': sorted(take), 'read_at': _read, 'age_s': int(_age)})
            # Owner 2026-12-09 (parent): the retirement has to travel, not just disappear. A dropped side that leaves
            # nothing behind is the same absent row as a cycle that never looked, and that is how the served index
            # kept a carried XI after the source had none. ss_state names the verdict; ss_retired names the sheet
            # being withdrawn, with the read time and age that decided it.
            for s in take:
                retired['%s|%s' % (key, s)] = read_at
            f['ss_state'] = SS_RETIRED
            f['ss_retired'] = {'sofascore': {'source': 'sofascore', 'why': 'carried_expired',
                                             'read_at': _read, 'age_s': int(_age)}}
            continue
        for s, block in take.items():
            f[s] = block
        f['state'] = ('both' if (f.get('home') or {}).get('starters') and (f.get('away') or {}).get('starters')
                      else 'one_side')
        if not fresh_365:
            f['checked_at'] = p.get('checked_at') or f.get('checked_at')
        f['source'] = 'sofascore'
        f['source_url'] = p.get('source_url')
        f['source_has_lineups'] = True
        for s in take:
            f[s]['first_seen_ever_utc'] = (p[s].get('first_seen_ever_utc') or p[s].get('first_seen_utc')
                                           or f[s].get('first_seen_utc'))
        f['ss_state'] = 'carried_from_previous_read'
        f.pop('reason_ar', None)
        carried.append({'k': key, 'sides': sorted(take), 'read_at': p.get('checked_at')})

    if added:
        # one line per SofaScore side added, so tonight's lead-time table can include this source
        with open('/tmp/ss_arrivals.jsonl', 'a') as fh:
            for a in added:
                f = next(x for x in ds['fixtures'] if x.get('match_key') == a['k'])
                fh.write(json.dumps({'read_at': read_at, 'match_key': a['k'], 'kickoff_utc': f.get('kickoff_utc'),
                                     'source': 'sofascore', 'confirmed': a['confirmed'], 'event': a['event']},
                                    ensure_ascii=False) + '\n')

    for f in (ds.get('fixtures') or []):
        for s in ('home', 'away'):
            if (f.get(s) or {}).get('starters') and (f.get(s) or {}).get('source') == 'sofascore':
                seen.setdefault('%s|%s' % (f.get('match_key'), s),
                                (f.get(s) or {}).get('first_seen_utc') or read_at)
    json.dump(seen, open(SEEN, 'w'), indent=1, sort_keys=True)
    json.dump(retired, open(RETIRED, 'w'), indent=1, sort_keys=True)

    for _f in (ds.get('fixtures') or []):
        name_script.apply(_f); name_script.apply_rows(_f); name_script.null_empty(_f)

    # build_dataset counted the sides 365 published, before any SofaScore side existed. Adding a
    # side without recounting leaves the dataset's own summary claiming fewer sides than the file
    # carries, and the report is written from those numbers.
    _rows = ds.get('fixtures') or []
    _c = ds.setdefault('counts', {})
    _c['both_sides'] = sum(1 for r in _rows
                           if (r.get('home') or {}).get('starters') and (r.get('away') or {}).get('starters'))
    _c['one_side'] = sum(1 for r in _rows
                         if bool((r.get('home') or {}).get('starters')) != bool((r.get('away') or {}).get('starters')))
    _c['none'] = len(_rows) - _c['both_sides'] - _c['one_side']
    _st = {'predicted': 0, 'confirmed': 0}
    _f = ds.setdefault('fill', {})
    for _k in ('starter_slots', 'photo', 'name_ar', 'position', 'shirt_number'):
        _f[_k] = 0
    _benches = []
    for r in _rows:
        for _s in ('home', 'away'):
            b = r.get(_s) or {}
            ps = b.get('starters') or []
            if not ps:
                continue
            if b.get('status') in _st:
                _st[b['status']] += 1
            if b.get('bench'):
                _benches.append(len(b['bench']))
            for pl in ps:
                _f['starter_slots'] += 1
                _f['photo'] += 1 if pl.get('photo') else 0
                _f['name_ar'] += 1 if pl.get('name_ar') else 0
                _f['position'] += 1 if pl.get('position') else 0
                _f['shirt_number'] += 1 if pl.get('shirt_number') else 0
    _c['sides_predicted'] = _st['predicted']
    _c['sides_confirmed'] = _st['confirmed']
    _f['bench_sides'] = len(_benches)
    _f['bench_min'] = min(_benches) if _benches else 0
    _f['bench_max'] = max(_benches) if _benches else 0
    import lineup_ids
    _mc = json.load(open('/tmp/lineups/match_center.json'))
    _ok, _withheld = lineup_ids.resolve_dataset(ds, lineup_ids.centre_by_key(_mc.get('matches') or []))
    print('team_id after overlay: %d centre ids, %d withheld' % (_ok, _withheld))
    # Owner 2026-12-08 (parent): the same one-name rule the dataset build applies, re-run here because this pass
    # writes sides of its own. A side's team name is the fixture-level name, never a second spelling of its own -
    # and never at the cost of a category the side's own name states (lineup_names refuses that and reports it).
    import lineup_names
    _synced, _refused = lineup_names.sync_rows(ds.get('fixtures') or [])
    print('side team names synced to the fixture name after overlay: %d, refused (a category would be dropped): %d'
          % (_synced, len(_refused)))
    for _r in _refused:
        print('  refused:', _r['match_key'], _r['side'], repr(_r['kept']), '->', repr(_r['offered']))
    ds['name_sync_refused'] = _refused
    json.dump(ds, open(DS, 'w'), ensure_ascii=False, indent=1)
    rep = {'read_at': read_at, 'added': added, 'carried': carried, 'dropped': dropped, 'skipped': skipped, 'states': states}
    json.dump(rep, open(REPORT, 'w'), ensure_ascii=False, indent=1)
    print('added %d fixtures, carried %d fixtures, skipped %d' % (len(added), len(carried), len(skipped)))
    for c in carried:
        print('  ~ carried', c['k'], c['sides'], 'read', c['read_at'])
    for d in dropped:
        print('  x dropped carried', d['k'], d['sides'], 'read', d['read_at'], '(%d min old)' % (d['age_s'] // 60))
    for a in added:
        print('  +', a['k'], a['sides'], 'confirmed' if a['confirmed'] else 'predicted', 'ev', a['event'])
    for s in skipped:
        print('  -', s)
    return 0


if __name__ == '__main__':
    sys.exit(main())
