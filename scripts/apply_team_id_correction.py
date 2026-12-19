#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Bind a team id a source proved, where the row's key and its canon name different clubs.

Owner 2026-12-07 06:46Z: "Where a specific source resolves the disagreement, bind the id and record the source
on the row... an evidence-backed binding has to move the centre row's id and the stats row's key in the same
change, or it is not a fix... where the existing key names a different club it is a correction rather than a
fill."

build_match_center's refusal path leaves a team id null when the row's key and its canon name different clubs.
That refusal is right and it stays. This script is the exception the owner allowed: for each entry in
data/team_id_corrections.json, which must name the page that shows the club, it

  1. moves the canon on the match_channels row. The canon is copied from match_channels into match_center on
     every build and fill_centre_team_ids reads it back, so patching only match_center would be undone within
     ten minutes.
  2. binds the id on the match_center row, records the source on it, and drops the refusal it replaces.
  3. rekeys the match_stats row to the key the app will compute, and keeps the retired key in rekeyed_from and
     key_map.

Each entry is applied whole or not at all. An entry whose rows are not in the state it says it is correcting is
refused, rolled back, and reported; the entries after it still run, because a drifted row is a finding, not a
reason to stop. A second run changes nothing.

An entry is a correction when it names the canon it replaces (`canon_from`) and a fill when the canon carries no
id for that side; a fill that finds a canon naming a different club is refused like any other disagreement.

usage: apply_team_id_correction.py [--root DIR] [--write] [--proof]
"""
import copy
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CORRECTIONS = os.path.join(os.path.dirname(HERE), 'data', 'team_id_corrections.json')
sys.path.insert(0, HERE)

from match_identity import app_stats_key  # noqa: E402


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def dump(path, doc):
    # the marker must describe the body this applier just changed. publish_stamp.touch() set it to the
    # clock on every write, which moves it when nothing changed and is the same lie in the other direction.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from feed_stamp import save_feed, scope_for
    changed, marker = save_feed(path, doc, scope=scope_for(path, 'apply_team_id_correction'))
    print('marker %s (changed %s)' % (marker, changed))


def sides(canon):
    """The two team ids of a canon, whatever form its kickoff time is written in.

    match_channels writes `2026-11-29T19:00:00|ys:..|ys:..` and match_center writes the same with a trailing Z.
    The correction is about which clubs the ids name, so the ids are what is compared and the row keeps its own
    timestamp form when the canon is rewritten.
    """
    parts = (canon or '').split('|')
    return parts[1:] if len(parts) == 3 else None


def side_id(canon, side):
    """The ys id a canon names on one side, or None when it carries a name or nothing."""
    parts = sides(canon)
    if not parts:
        return None
    m = re.match(r'^(?:ys|365):(\d+)$', parts[0 if side == 'home' else 1].strip())
    return int(m.group(1)) if m else None


def rewrite_canon(canon, want_sides):
    """The row's canon with its own kickoff form and the corrected ids."""
    prefix = (canon or '').split('|')[0]
    return '|'.join([prefix] + list(want_sides))


def entry_sides(c):
    """The sides an entry binds: `sides` for more than one, `side`/`team_id` for the common case."""
    if c.get('sides'):
        return [(s['side'], int(s['team_id'])) for s in c['sides'] if s.get('side') and s.get('team_id')]
    if c.get('side') and c.get('team_id'):
        return [(c['side'], int(c['team_id']))]
    return []


def find_row(rows, keys):
    """The row a correction names, by its own key only.

    It must not resolve a row through legacy_keys or rekeyed_from. Those fields record where a row
    came from; they are not names it answers to now. On 2026-12-07 that fallback landed three entries
    on rows they were not written for, two of them today's cards, and nothing on a card looked wrong.
    A key that is only a retired key is reported by find_row_via_legacy so the caller can refuse with
    a reason instead of silently moving the wrong row.
    """
    keys = [k for k in keys if k]
    for k in keys:
        for r in rows:
            if r.get('match_key') == k:
                return r
    return None


def find_row_via_legacy(rows, keys):
    """Diagnostic only: the row a retired key would have pulled in, so a refusal can name it."""
    keys = [k for k in keys if k]
    for k in keys:
        for r in rows:
            if k in (r.get('legacy_keys') or []) or k in (r.get('rekeyed_from') or []):
                return r, k
    return None, None


def satisfied_through_retired(rows, keys, c):
    """The row a retired key points at, when that row already carries the canon the entry asks for.

    A completed entry must read as done, not as a refusal: the key moved when the entry was applied,
    so the row can no longer be found by the key the entry was written with. This only reports done
    when the row's canon is exactly canon_to; anything else stays a refusal.
    """
    if not c.get('canon_to'):
        return None
    r, _k = find_row_via_legacy(rows, keys)
    if r is not None and sides(r.get('canon')) == sides(c['canon_to']):
        return r
    return None


def absent_reason(rows, keys, label, c):
    """Why a row could not be found, naming the retired key if one would have pulled a row in."""
    r, k = find_row_via_legacy(rows, keys)
    if r is not None:
        return ('no %s row carries %s; retired key %s would have pulled in %s, which this applier refuses'
                % (label, c.get('match_key'), k, r.get('match_key')))
    return 'no %s row for %s' % (label, c.get('match_key'))


def apply_to_channels(doc, c):
    if not c.get('canon_to'):
        return 'skip', 'no canon_to, the canon is left alone'
    keys = [c.get('stats_from'), c.get('match_key'), c.get('key_to')]
    r = find_row(doc.get('matches') or [], keys)
    if r is None:
        done_row = satisfied_through_retired(doc.get('matches') or [], keys, c)
        if done_row is not None:
            return 'already', 'already carries the canon the entry names (its key moved to %s)' % done_row.get('match_key')
        return 'refused', absent_reason(doc.get('matches') or [], keys, 'match_channels', c)
    if sides(r.get('canon')) == sides(c['canon_to']):
        return 'already', 'canon already names %s' % '|'.join(sides(c['canon_to']))
    if c.get('canon_from'):
        if sides(r.get('canon')) != sides(c['canon_from']):
            return 'refused', 'canon is %r, entry expects %r' % (r.get('canon'), c['canon_from'])
    else:
        for side, tid in entry_sides(c):
            named = side_id(r.get('canon'), side)
            if named is not None and named != tid:
                return 'refused', ('canon names ys:%d on the %s side and the entry is a fill, not a correction '
                                   'of it' % (named, side))
    before = r.get('canon')
    r['canon'] = rewrite_canon(r.get('canon'), sides(c['canon_to']))
    r['canon_source'] = c.get('source_url')
    r['canon_note'] = c.get('note')
    return 'ok', 'canon %s -> %s' % (before, r['canon'])


def apply_to_centre(doc, c):
    keys = [c.get('match_key'), c.get('key_to'), c.get('stats_from')]
    r = find_row(doc.get('matches') or [], keys)
    if r is None:
        done_row = satisfied_through_retired(doc.get('matches') or [], keys, c)
        if done_row is not None:
            return 'already', 'already carries the canon the entry names (its key moved to %s)' % done_row.get('match_key')
        return 'refused', absent_reason(doc.get('matches') or [], keys, 'match_center', c)
    wanted = entry_sides(c)
    if not wanted:
        return 'refused', 'entry names no side to bind'
    for side, tid in wanted:
        named_to = side_id(c.get('canon_to'), side) if c.get('canon_to') else None
        if named_to is not None and named_to != tid:
            return 'refused', ('entry binds ys:%d on the %s side but canon_to names ys:%d: the id and the canon it '
                               'writes would disagree' % (tid, side, named_to))
    id_from = c.get('id_from')
    for side, tid in wanted:
        cur = r.get(side + '_team_id')
        if id_from is not None:
            if cur not in (int(id_from), tid):
                return 'refused', ('%s_team_id is %r, entry says it replaces %d'
                                   % (side, cur, int(id_from)))
        elif cur not in (None, tid):
            return 'refused', '%s_team_id is %r, entry expects null or %d' % (side, cur, tid)
        named = side_id(r.get('canon'), side)
        if named is not None and named != tid and not c.get('canon_from'):
            return 'refused', ('canon names ys:%d on the %s side and the entry is a fill, not a correction of it'
                               % (named, side))
    if c.get('canon_to') and sides(r.get('canon')) != sides(c['canon_to']):
        if c.get('canon_from') and sides(r.get('canon')) != sides(c['canon_from']):
            return 'refused', 'canon is %r, entry expects %r' % (r.get('canon'), c['canon_from'])
    key_to = c.get('key_to')
    if key_to:
        if r.get('match_key') == key_to:
            key_to = None
        elif r.get('match_key') != c.get('match_key'):
            return 'refused', 'row key is %r, entry expects %r' % (r.get('match_key'), c.get('match_key'))
    changed = []
    for side, tid in wanted:
        before_id = r.get(side + '_team_id')
        if before_id == tid:
            continue
        r[side + '_team_id'] = tid
        r[side + '_team_id_source'] = 'correction ys:%d %s' % (tid, c.get('source_url') or '')
        r.pop(side + '_team_id_refused', None)
        changed.append('%s_team_id %r -> %d' % (side, before_id, tid))
    if c.get('canon_to') and sides(r.get('canon')) != sides(c['canon_to']):
        before = r.get('canon')
        r['canon'] = rewrite_canon(r.get('canon'), sides(c['canon_to']))
        changed.append('canon %s -> %s' % (before, r['canon']))
    if key_to:
        old = r['match_key']
        r['match_key'] = key_to
        legacy = list(r.get('legacy_keys') or [])
        if old not in legacy:
            legacy.append(old)
        r['legacy_keys'] = legacy
        changed.append('match_key %s -> %s (old key kept in legacy_keys)' % (old, key_to))
    if c.get('note'):
        r['team_id_note'] = c['note']
    if not changed:
        return 'already', '%s already bound with the corrected canon' % ', '.join(s for s, _ in wanted)
    return 'ok', '; '.join(changed)


def apply_to_stats(doc, c):
    old, new = c.get('stats_from'), c.get('stats_to')
    if not old or not new:
        return 'skip', 'no stats_from/stats_to, the stats row is left alone'
    rows = doc.get('matches') or []
    new_row = next((r for r in rows if r.get('match_key') == new), None)
    r = find_row(rows, [old])
    if new_row is not None:
        if r is not None and r is not new_row:
            return 'refused', ('a row already carries %s while %s still exists: two rows on one key'
                               % (new, old))
        return 'already', 'a row already carries %s' % new
    if r is None:
        return 'skip', 'no match_stats row for %s' % old
    if r.get('match_key') != old:
        return 'refused', 'stats row key is %r, entry expects %r' % (r.get('match_key'), old)
    if c.get('kickoff_utc') and (r.get('kickoff_utc') or '') != c['kickoff_utc']:
        return 'refused', 'stats kickoff is %r, entry expects %r' % (r.get('kickoff_utc'), c['kickoff_utc'])
    r['match_key'] = new
    kept = list(r.get('rekeyed_from') or [])
    if old not in kept:
        kept.append(old)
    r['rekeyed_from'] = kept
    km = doc.get('key_map')
    if isinstance(km, dict):
        km[old] = new
    return 'ok', 'key %s -> %s (retired key kept in rekeyed_from and key_map)' % (old, new)


# 15Z: per-entry refusal is right for a large file, but on its own it makes a broken batch look
# like a run of unrelated drifts. Three refusals in 36 is drift; thirty-six is a bad file or a changed schema, and
# the second must not be reported as the first. So a run that refuses more than this many entries stops and writes
# nothing.
MAX_REFUSALS = 3

FILES = (('channels', 'match_channels.json', apply_to_channels),
         ('centre', 'match_center.json', apply_to_centre),
         ('stats', 'match_stats.json', apply_to_stats))


def apply_entry(docs, c):
    """One entry, whole or not at all. Returns (status, [(file, status, message)])."""
    snapshot = {k: copy.deepcopy(v) for k, v in docs.items()}
    out = []
    for name, _, fn in FILES:
        status, msg = fn(docs[name], c)
        out.append((name, status, msg))
    statuses = {s for _, s, _ in out}
    if 'refused' in statuses:
        for k in list(docs):
            docs[k] = snapshot[k]
        return 'refused', out
    if 'ok' in statuses:
        return 'ok', out
    return 'already', out


def proof(docs, c):
    """The app's key for the centre row against the key the stats row carries."""
    centre = find_row(docs['centre'].get('matches') or [],
                      [c.get('match_key'), c.get('key_to'), c.get('stats_from')])
    if centre is None:
        return '%s | no centre row' % c.get('patch')
    app = app_stats_key(centre)
    carried = None
    for r in docs['stats'].get('matches') or []:
        if r.get('match_key') == app:
            carried = r.get('match_key')
            break
    old = c.get('stats_from')
    if carried is None and old:
        for r in docs['stats'].get('matches') or []:
            kept = r.get('rekeyed_from') or []
            if not isinstance(kept, list):
                kept = [kept]
            if old in kept or r.get('match_key') == old:
                carried = r.get('match_key')
                break
    return '%s | %s | app computes %s | stats carries %s | %s' % (
        c.get('patch'), centre.get('match_key'), app, carried,
        'EQUAL' if app and app == carried else 'NOT EQUAL')


def main(argv):
    root = os.environ.get('REPO_ROOT') or os.path.dirname(HERE)
    if '--root' in argv:
        root = argv[argv.index('--root') + 1]
    write = '--write' in argv
    want_proof = '--proof' in argv
    corrections = load(CORRECTIONS).get('corrections') or []
    docs = {name: load(os.path.join(root, fname)) for name, fname, _ in FILES}
    counts = {'ok': 0, 'already': 0, 'refused': 0, 'skip': 0}
    changed = set()
    refused, skipped = [], []
    for c in corrections:
        status, lines = apply_entry(docs, c)
        counts[status] = counts.get(status, 0) + 1
        print('%-9s %s' % (status, c.get('patch') or c.get('match_key')))
        for name, s, msg in lines:
            print('  %-8s %-7s %s' % (name, s, msg))
        if status == 'ok':
            changed.update(name for name, s, _ in lines if s == 'ok')
        elif status == 'refused':
            refused.append(c.get('patch') or c.get('match_key'))
        elif status == 'skip' or any(s == 'skip' for _, s, _ in lines):
            skipped.append(c.get('patch') or c.get('match_key'))
        if counts['refused'] > MAX_REFUSALS:
            print('ABORT: %d entries refused, more than %d: this is a bad file or a changed schema, not drift. '
                  'Nothing written.' % (counts['refused'], MAX_REFUSALS))
            for name in refused:
                print('  refused %s' % name)
            return 2
    print('entries %d | applied %d | already %d | refused %d | skipped %d'
          % (len(corrections), counts['ok'], counts['already'], counts['refused'], counts['skip']))
    if changed and write:
        for name, fname, _ in FILES:
            if name in changed:
                dump(os.path.join(root, fname), docs[name])
        print('written: %s' % ', '.join(sorted(changed)))
    elif changed:
        print('dry run: %d file(s) would change (%s). Re-run with --write.'
              % (len(changed), ', '.join(sorted(changed))))
    if skipped:
        print('skipped (no stats row to rekey): %s' % ', '.join(skipped))
    if want_proof:
        for c in corrections:
            print(proof(docs, c))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
