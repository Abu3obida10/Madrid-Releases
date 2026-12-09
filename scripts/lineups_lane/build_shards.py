#!/usr/bin/env python3
"""Refresh the lineup index from the 365scores lane, then run the publisher's builder as the last step.

Order matters: index first, shard last, so a shard can never be older than the index it came from.
The shard itself is written by scripts/build_lineups_day.py (the publisher's), never by this script.

States this lane writes into lineups_index.json (each entry carries source="365scores", which makes it
owned by this lane so a FotMob refresh cannot reset it):
  standard   - an announced XI (a match-lineup/1 file is written under lineups/)
  predicted  - a predicted XI (the XI rides in expected_lineups.json, which the builder carries)
  none       - the source was read and has no XI for this match
  read_error - the fixture could not be tied to a source game, so no XI could be read

usage: build_shards.py [--days 7]
"""
import json, os, re, subprocess, sys, datetime

REPO = os.environ.get('LINEUPS_REPO', '/tmp/repo')
CAIRO = datetime.timezone(datetime.timedelta(hours=2))
OWNED = '365scores'
OWNED_SET = ('365scores', 'sofascore')   # sources this lane owns and may rewrite


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def parse_t(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(datetime.timezone.utc)


def slug(s):
    return re.sub(r'[^a-z0-9]+', '_', (s or '').lower()).strip('_') or 'x'


def lineup_file_name(key):
    p = key.split('|')
    d = p[0]
    hm = p[1].replace(':', '') if len(p) > 1 else '0000'
    return "lineups/%s_%s_%s_%s.json" % (d.replace('-', '_'), hm,
                                         slug(p[2] if len(p) > 2 else ''), slug(p[3] if len(p) > 3 else ''))


def to_match_lineup(row, key):
    def side(s):
        return {
            "team_id": s.get('team_id'),
            "source_team_id": s.get('source_team_id'),
            "team_id_absent_reason": s.get('team_id_absent_reason'),
            "team_name_ar": s.get('team_name_ar'),
            "rows_reordered_at": s.get('rows_reordered_at'),
            "formation": s.get('formation'),
            "lineup_status_ar": s.get('status_source_ar'),
            "starters": [{k: p.get(k) for k in ("player_id", "shirt_number", "name_latin", "name_ar",
                                                "name_ar_full", "name_ar_shortened", "name_ar_source",
                                                "position", "position_ar", "x", "y", "photo", "photo_thumb", "photo_missing", "photo_fallback")}
                         for p in s.get('starters') or []],
            "bench": [{k: p.get(k) for k in ("player_id", "shirt_number", "name_latin", "name_ar",
                                             "name_ar_full", "name_ar_shortened", "name_ar_source",
                                             "position", "position_ar", "photo", "photo_thumb", "photo_missing", "photo_fallback")}
                      for p in s.get('bench') or []],
        }
    return {
        "schema": "match-lineup/1",
        "schema_version": 1,
        "match_key": key,
        "lineup_type": "standard",
        "lineup_source": row.get("source") or (row.get("home") or {}).get("source") or OWNED,
        "source_url": row['home'].get('source_url') or row['away'].get('source_url'),
        "read_at_utc": row.get('checked_at'),
        "read_mode": row.get('read_mode'),
        "read_age_s": row.get('read_age_s'),
        "home": side(row['home']),
        "away": side(row['away']),
    }


def main(days=7):
    ds = json.load(open('/tmp/expected_lineups.json'))
    # the same feed file the publisher's builder serves from, so the index and the shards
    # can never disagree about which fixtures exist in the window
    mc = json.load(open(os.path.join(REPO, 'match_center.json')))
    idx_path = os.path.join(REPO, 'lineups_index.json')
    idx = json.load(open(idx_path))
    by_key = {r['match_key']: r for r in ds['fixtures']}
    # a fixture in neither list was not looked at this cycle: it fell outside the read window, or the feed
    # moved on. Having nothing to say about it is not the same as a read that failed.
    unmapped_keys = {u.get('match_key') for u in (ds.get('unmapped') or [])}
    today = now_utc().astimezone(CAIRO).date()
    dset = {(today + datetime.timedelta(days=i)).isoformat() for i in range(days)}

    touched = {'standard': 0, 'predicted': 0, 'none': 0, 'read_error': 0}
    untouched = 0
    for m in mc['matches']:
        key = m.get('match_key')
        # the builder keys shards off the match_key date prefix, so this lane uses the same rule;
        # a postponed fixture with no kickoff time still gets an entry instead of reading as not_read
        if not key or key[:10] not in dset:
            continue
        row = by_key.get(key)
        if row is None and key not in unmapped_keys:
            # this lane did not read this fixture this cycle, so it has no business writing a state for it.
            # writing read_error here erased confirmed XIs from matches that had finished and left the read
            # window, which is the same "nothing to say" misread as a missing read time.
            untouched += 1
            continue
        e = idx['matches'].get(key) or {}
        # another lane's entry is not ours to replace. Unless this lane actually has a sheet
        # for the fixture, the only correct thing to do is leave the entry alone: overwriting
        # it with our read_error is how merged work gets lost.
        if e.get('source') not in OWNED_SET and not (row and (row['home'].get('starters') or row['away'].get('starters'))):
            untouched += 1
            continue
        has_xi = bool(row and (row['home'].get('starters') or row['away'].get('starters')))
        off = (m.get('status') or '').lower() in ('postponed', 'cancelled', 'canceled') or not m.get('kickoff_utc')
        if off and not has_xi:
            # nothing can be announced for a fixture with no kickoff (postponed/cancelled):
            # recorded as none, not as a read failure
            e['lineup_type'] = 'none'
            e['file'] = None
            e['note'] = 'no_kickoff_%s' % ((m.get('status') or 'unknown').lower())
            e.pop('error', None)
        elif has_xi:
            confirmed = (row['home'].get('status') == 'confirmed' or row['away'].get('status') == 'confirmed')
            st = 'standard' if confirmed else 'predicted'
            e['lineup_type'] = st
            e.pop('error', None)
            e.pop('note', None)          # a stale note from an earlier read must not describe this XI
            if st == 'standard':
                rel = lineup_file_name(key)
                path = os.path.join(REPO, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                json.dump(to_match_lineup(row, key), open(path, 'w'), ensure_ascii=False, indent=1)
                e['file'] = rel
                e['bytes'] = os.path.getsize(path)
            else:
                e['file'] = None
        elif row:
            e['lineup_type'] = 'none'
            e['file'] = None
            e.pop('error', None)
            # "no sheet at kickoff" is not "no sheet today": a confirmed XI has been seen
            # arriving nine and fourteen minutes after the whistle, so the entry says the
            # question is still open rather than reading as a final answer
            ko = m.get('kickoff_utc')
            if ko and parse_t(ko) < now_utc():
                e['note'] = 'awaiting_xi_after_kickoff'
            else:
                e.pop('note', None)
        else:
            e['lineup_type'] = 'read_error'
            e['file'] = None
            e['error'] = 'no_confident_source_match'
        e['source'] = (row.get('source') if row else None) or ((row or {}).get('home') or {}).get('source') or OWNED
        # which source produced each side, and what each source claimed about it: a row that a
        # SofaScore fill touched stays findable by name, so a wrong 'confirmed' can be traced to
        # every match it reached instead of guessed at
        e['source_by_side'] = {s2: ((row or {}).get(s2) or {}).get('source') for s2 in ('home', 'away')} if row else None
        e['status_by_side'] = {s2: ((row or {}).get(s2) or {}).get('status') for s2 in ('home', 'away')} if row else None
        e['name_script'] = {s2: ((row or {}).get(s2) or {}).get('name_script') for s2 in ('home', 'away')} if row else None
        # the bands the card must draw, so the app never has to derive a layout from position codes
        e['rows'] = {s2: [{'position': r.get('position'), 'label_ar': r.get('label_ar'), 'count': r.get('count')}
                          for r in (((row or {}).get(s2) or {}).get('rows') or [])] or None
                     for s2 in ('home', 'away')} if row else None
        if row and row.get('ss_state'):
            e['ss_state'] = row['ss_state']    # none_in_source / not_in_source / unreachable / xi_available
        e['checked_at'] = row.get('checked_at') if row else now_utc().isoformat()
        # how that read was obtained travels with the entry: the client keeps the XI it has rather
        # than swapping it for a "not published yet" that is only an old cached copy talking
        # 'live' or 'cache' for a source read, 'none' when this entry was never fetched from a source
        # (an unmapped fixture): neither fresh nor stale, just not read
        e['read_mode'] = (row or {}).get('read_mode') or 'none'
        e['read_age_s'] = (row or {}).get('read_age_s')
        idx['matches'][key] = e
        touched[e['lineup_type']] += 1

    # a key the feed no longer carries can never reach a shard, and the builder only counts it:
    # prune the orphans inside this window so dropped_index_keys measures the feed, not the index's history
    feed_keys = {m.get('match_key') for m in mc['matches'] if m.get('match_key')}
    pruned = sorted(k for k in idx['matches']
                    if k[:10] in dset and k not in feed_keys
                    and (idx['matches'][k].get('source') in OWNED_SET))
    for k in pruned:
        del idx['matches'][k]

    idx['schema_version'] = 1          # integer; bumped only when the shape of this file changes
    idx['updated_at'] = now_utc().strftime('%Y-%m-%dT%H:%M:%SZ')
    # document-level facts about read times, recomputed over every entry rather than left as
    # whatever the last writer put there. A writer that does not know these values must not
    # blank them, so it computes them instead.
    _stamps = [v.get('checked_at') for v in idx['matches'].values() if v.get('checked_at')]
    idx['oldest_checked_at'] = min(_stamps) if _stamps else None
    idx['newest_checked_at'] = max(_stamps) if _stamps else None
    idx['entries_with_checked_at'] = len(_stamps)
    idx['entries_without_checked_at'] = len(idx['matches']) - len(_stamps)
    json.dump(idx, open(idx_path, 'w'), ensure_ascii=False, indent=1)
    owned = sum(1 for k, v in idx['matches'].items() if k[:10] in dset and v.get('source') in OWNED_SET)

    cmd = [sys.executable, os.path.join(REPO, 'scripts', 'build_lineups_day.py'),
           '--window', str(days), '--today', today.isoformat(),
           '--predicted', '/tmp/expected_lineups.json']
    out = subprocess.run(cmd, capture_output=True, text=True)
    print(out.stdout.strip())
    if out.returncode != 0:
        print("builder failed:", out.stderr[-2000:])
        return 1

    report = {"index_touched": touched, "entries_left_to_other_lanes": untouched, "pruned_orphan_keys": pruned,
              "owned_entries_in_window": owned,
              "index_updated_at": idx['updated_at'], "builder_stdout": out.stdout.strip()}
    for d in sorted(dset):
        p = os.path.join(REPO, 'lineups_%s.json' % d.replace('-', ''))
        if os.path.exists(p):
            doc = json.load(open(p))
            report.setdefault('shards', {})[d] = doc['counts']
    json.dump(report, open('/tmp/shard_report.json', 'w'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != 'builder_stdout'}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    days = 7
    if '--days' in sys.argv:
        days = int(sys.argv[sys.argv.index('--days') + 1])
    sys.exit(main(days))
