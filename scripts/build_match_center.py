#!/usr/bin/env python3
"""match_center.json rebuilt from the lanes that already carry the truth.

Why this exists (2026-12-06): the centre used to be written by the publisher's cycle on a machine. When
that cycle stopped at 08:01Z nothing could rebuild the file, because the source reader lived on the
machine and not in this repo. The published file then held 38 fixtures that had kicked off while still
reading not_started, every score snapshot from 2026-12-05T23:06:52Z. A workflow cannot die with a machine.

What it reads, and what each source is allowed to overwrite:
  match_channels.json      fixtures: kickoff (canonical), competition, round, canon, channels, legacy keys
  the worker's live route  status, score, minute, referee, stadium, state, source_url, read_at_utc
  the worker's live ticks  the minute as a number and the goal events behind the scorers
  match_scorers.json       scorer names and minutes when the tick events carry none
  match_center.json        the previous row is the BASE of every row: rec = dict(old), then overwrite only
                           what a source proves. Curation fields (channel_disputed lineage, fix, alias_patch,
                           merged_keys, note, stats) and the proof fields on score (verified_url, verified_at,
                           ticks_agree) survive untouched unless a source replaces them.

Rules it follows (docs/publishing-rules.md):
  * a source that fails does not fail the build: the row keeps its published state and the run names the
    source it could not read;
  * rows are never removed, and the file never publishes fewer rows than the one already published;
  * identity is the centre's own key: a source row is matched by match_key, then by the centre row's
    legacy_keys, then by canon, then by (date, normalised home, normalised away). The centre key wins, and a
    kickoff correction re-keys the row instead of leaving a key that names the old time;
  * a field no source carries keeps the published value, or stays null when it was never known.

Usage: build_match_center.py [--no-network] [--print-summary]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CENTER = os.path.join(ROOT, 'match_center.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')
VENUE_REF = os.path.join(ROOT, 'data', 'match_venue_ref.json')
SCORERS = os.path.join(ROOT, 'match_scorers.json')
YS_LAYER = os.path.join(ROOT, 'channel_ys_layer.json')

UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
LIVE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/match_live.json'
TICKS_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/live_ticks.json'
TIMEOUT = 30

# match_scorers types -> the vocabulary match_center already uses
SCORER_TYPE = {'normal': 'goal', 'penalty': 'penalty_goal', 'own': 'own_goal'}
PROOF_FIELDS = ('source', 'side_basis', 'ticks_agree', 'verified_url', 'verified_at')


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = re.sub('[\u064b-\u0652\u0640]', '', s)
    s = s.translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    return re.sub(r'[^\w]+', '', s)


def ident(date, home, away):
    d = (date or '')[:10]
    return (d, norm(home), norm(away)) if d and home and away else None


class Index:
    """Resolve a source row to the centre row it belongs to, in a fixed order of evidence."""

    def __init__(self, rows):
        self.by_key = {}
        self.by_legacy = {}
        self.by_canon = {}
        self.by_ident = {}
        for r in rows:
            if r.get('match_key'):
                self.by_key.setdefault(r['match_key'], r)
            for a in (r.get('legacy_keys') or []):
                self.by_legacy.setdefault(a, r)
            if r.get('canon'):
                self.by_canon.setdefault(r['canon'], r)
            k = ident(r.get('date') or (r.get('kickoff_utc') or '')[:10], r.get('home_ar'), r.get('away_ar'))
            if k:
                self.by_ident.setdefault(k, r)

    def resolve(self, row):
        mk = row.get('match_key')
        if mk and mk in self.by_key:
            return self.by_key[mk]
        if mk and mk in self.by_legacy:
            return self.by_legacy[mk]
        if row.get('canon') and row['canon'] in self.by_canon:
            return self.by_canon[row['canon']]
        k = ident(row.get('date') or (row.get('kickoff_utc') or '')[:10],
                  row.get('home_ar') or row.get('home_name_ar'),
                  row.get('away_ar') or row.get('away_name_ar'))
        if k and k in self.by_ident:
            return self.by_ident[k]
        return None


def channel_display(ch):
    # 2026-12-07: the card shows the merged result (channel_merge.py), not one source's pair.
    for b in ch.get('broadcasts') or []:
        if b.get('channel'):
            return b['channel']
    if ch.get('channel'):
        return ch['channel']
    for p in ch.get('pairs') or []:
        if p.get('channel'):
            return p['channel']
    return None


def norm_channel(s):
    """One channel written two ways gets one key: the same normalisation the channel lane merges on."""
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = re.sub(r'[\u0640\u064b-\u065f]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'\s+', ' ', s)


def channel_ranks(ch, fallback=None):
    """The first two channels in the source's own order, and the rest kept aside.

    Owner 2026-12-07: the order is the ysscores match page order, which is the order the pairs carry and the
    order the merged broadcasts keep. First channel is channel_primary, second is channel_alt, and anything
    from the third on is stored in channel_others and never printed on the card. A row with one channel gets
    an explicit null alt; a row with no channel at all gets a null primary.
    """
    seq = []
    for b in ch.get('broadcasts') or []:
        if b.get('channel'):
            seq.append(b['channel'])
    if not seq:
        for p in ch.get('pairs') or []:
            if p.get('channel'):
                seq.append(p['channel'])
    if not seq and fallback:
        seq = [fallback]
    seen, ordered = set(), []
    for c in seq:
        k = norm_channel(c)
        if k and k not in seen:
            seen.add(k)
            ordered.append(c)
    return (ordered[0] if ordered else None,
            ordered[1] if len(ordered) > 1 else None,
            ordered[2:])


def channel_is_disputed(ch):
    return any(b.get('state') == 'disputed' for b in ch.get('broadcasts') or [])


def channel_scope(ch):
    if ch.get('broadcast_scope'):
        return ch['broadcast_scope']
    for p in ch.get('pairs') or []:
        if p.get('broadcast_scope'):
            return p['broadcast_scope']
    return None


def team_id_from_canon(canon, side):
    """`2026-12-06T15:15:00Z|ys:8315|ys:8633` -> 8315 for home, 8633 for away."""
    parts = (canon or '').split('|')
    if len(parts) != 3:
        return None
    m = re.match(r'^(?:ys|365):(\d+)$', parts[1 if side == 'home' else 2].strip())
    return int(m.group(1)) if m else None


def canon_for(kickoff, canon):
    """`canon` is `<kickoff>|<side>|<side>`, so its time must be the kickoff this row publishes."""
    parts = (canon or '').split('|')
    if len(parts) != 3 or not kickoff:
        return canon
    return '|'.join([kickoff] + parts[1:])


def rekey(rec, kickoff):
    """A kickoff correction re-keys the row: the key names the time, so leaving it would name the old one."""
    old = rec.get('match_key') or ''
    parts = old.split('|')
    if rec.get('canon'):
        rec['canon'] = canon_for(kickoff, rec['canon'])
    if len(parts) != 4 or not kickoff:
        return
    hhmm = kickoff[11:16]
    if parts[1] == hhmm:
        return
    new = '|'.join([kickoff[:10], hhmm, parts[2], parts[3]])
    if new == old:
        return
    legacy = list(rec.get('legacy_keys') or [])
    if old not in legacy:
        legacy.append(old)
    rec['legacy_keys'] = legacy
    rec['match_key_previous'] = old
    rec['match_key'] = new


def apply_channels(rec, ch):
    """Fixtures, kickoff, canon and channels. Only fills what is empty; a kickoff correction re-keys."""
    k = ch.get('kickoff_utc')
    if k and k != rec.get('kickoff_utc'):
        rec['kickoff_utc'] = k
        rekey(rec, k)
    if not rec.get('competition_ar'):
        rec['competition_ar'] = ch.get('competition')
    if not rec.get('competition_full_ar'):
        rec['competition_full_ar'] = ch.get('competition_full_ar')
    if not rec.get('round_ar'):
        rec['round_ar'] = ch.get('round_ar')
    if not rec.get('canon'):
        rec['canon'] = canon_for(rec.get('kickoff_utc'), ch.get('canon'))
    if not rec.get('channel_ar'):
        rec['channel_ar'] = channel_display(ch)
    if not rec.get('commentator_ar'):
        rec['commentator_ar'] = ch.get('commentator_ar')
    if not rec.get('broadcast_scope'):
        rec['broadcast_scope'] = channel_scope(ch)
    if not rec.get('channel_primary'):
        rec['channel_primary'], rec['channel_alt'], rec['channel_others'] = channel_ranks(ch, rec.get('channel_ar'))
    if not rec.get('channel_disputed'):
        rec['channel_disputed'] = ch.get('channel_disputed') or (True if channel_is_disputed(ch) else None) or (True if channel_is_disputed(ch) else None)
    if not rec.get('stadium_ar'):
        rec['stadium_ar'] = ch.get('venue_ar') or ch.get('stadium')
    if not rec.get('referee_ar'):
        rec['referee_ar'] = ch.get('referee_ar')
    if rec.get('home_team_id') is None:
        rec['home_team_id'] = team_id_from_canon(rec.get('canon') or ch.get('canon'), 'home')
    if rec.get('away_team_id') is None:
        rec['away_team_id'] = team_id_from_canon(rec.get('canon') or ch.get('canon'), 'away')
    if rec.get('home_fotmob_id') is None:
        rec['home_fotmob_id'] = ch.get('fotmob_home_id')
    if rec.get('away_fotmob_id') is None:
        rec['away_fotmob_id'] = ch.get('fotmob_away_id')
    legacy = list(rec.get('legacy_keys') or [])
    for a in ([ch.get('match_key')] + list(ch.get('legacy_keys') or [])):
        if a and a != rec.get('match_key') and a not in legacy:
            legacy.append(a)
    rec['legacy_keys'] = legacy or None


def merge_score(rec, lv):
    """Keep the published snapshot when the live row has no score; keep the proof fields either way."""
    old = rec.get('score') if isinstance(rec.get('score'), dict) else {}
    new = lv.get('score') if isinstance(lv.get('score'), dict) else {}
    home = new.get('home', lv.get('score_home'))
    away = new.get('away', lv.get('score_away'))
    if home is None and away is None:
        return
    s = dict(old)
    s['home'] = home
    s['away'] = away
    s['as_of'] = new.get('as_of') or lv.get('score_as_of_utc') or lv.get('read_at_utc')
    for f in PROOF_FIELDS:
        if s.get(f) is None and new.get(f) is not None:
            s[f] = new[f]
    rec['score'] = s


def apply_live(rec, lv, tick):
    if lv.get('status'):
        rec['status'] = lv['status']
    if lv.get('score_home') is not None:
        rec['score_home'] = lv['score_home']
    if lv.get('score_away') is not None:
        rec['score_away'] = lv['score_away']
    merge_score(rec, lv)
    if lv.get('state'):
        rec['state'] = lv['state']
    if lv.get('referee_ar'):
        rec['referee_ar'] = lv['referee_ar']
    if lv.get('stadium_ar'):
        rec['stadium_ar'] = lv['stadium_ar']
    if lv.get('source_url'):
        rec['source_url'] = lv['source_url']
    if lv.get('read_at_utc'):
        rec['read_at_utc'] = lv['read_at_utc']
    if not rec.get('channel_ar'):
        rec['channel_ar'] = lv.get('channel_ar')
    if not rec.get('commentator_ar'):
        rec['commentator_ar'] = lv.get('commentator_ar')
    # the minute belongs on a match that is being played: a finished row keeps its own display text
    playing = isinstance(tick, dict) and tick.get('status') in ('LIVE', 'HT')
    minute = tick.get('minute') if playing else None
    if isinstance(minute, int):
        rec['minute'] = minute
    text = (tick or {}).get('minute_text') if isinstance(tick, dict) else None
    if not text and isinstance(lv.get('minute'), str) and lv['minute'].strip() and not lv['minute'].strip().isdigit():
        text = lv['minute'].strip()
    if text:
        rec['status_note'] = text


def tick_scorers(tick):
    """Goal events with a name for every goal the tick reports, or nothing."""
    if not isinstance(tick, dict):
        return None
    events = [e for e in (tick.get('events') or []) if e.get('type') == 'goal']
    if not events:
        return None
    named = [e for e in events if e.get('player_name')]
    total = (tick.get('home_goals') or 0) + (tick.get('away_goals') or 0)
    if not total or len(named) != len(events) or len(events) != total:
        return None
    out = {'home': [], 'away': []}
    for e in events:
        side = 'away' if e.get('team') == 'away' else 'home'
        out[side].append({'player': e['player_name'], 'minute': e.get('minute'),
                          'type': 'goal', 'photo': e.get('player_photo')})
    return out


def scorer_file_scorers(sc_row):
    """match_scorers rows: player name, side, minute and type, mapped onto the centre's vocabulary."""
    if not sc_row:
        return None
    out = {'home': [], 'away': []}
    for e in (sc_row.get('scorers') or []):
        t = SCORER_TYPE.get(e.get('type'))
        if e.get('type') is None:
            t = 'goal'
        if t is None:
            continue  # disallowed: not a goal
        side = 'away' if e.get('side') == 'away' else 'home'
        out[side].append({'player': e.get('player_name_ar'), 'minute': e.get('minute'),
                          'type': t, 'photo': e.get('photo')})
    if not out['home'] and not out['away']:
        return None
    return out


def sort_scorers(sc):
    for side in ('home', 'away'):
        sc[side].sort(key=lambda e: (e.get('minute') is None, e.get('minute') or 0))
    return sc


def apply_scorers(rec, sc_row, tick):
    """Prefer the scorer file when it agrees with the tick on the count: it keeps own goals and penalties
    apart, which a tick goal event does not. When the tick has more goals than the file, the tick is the
    fresher truth and wins."""
    from_file = scorer_file_scorers(sc_row)
    from_tick = tick_scorers(tick)
    chosen = None
    if from_file and from_tick:
        n_file = len(from_file['home']) + len(from_file['away'])
        n_tick = len(from_tick['home']) + len(from_tick['away'])
        chosen = from_file if n_file >= n_tick else from_tick
    else:
        chosen = from_tick or from_file
    if chosen:
        rec['scorers'] = sort_scorers(chosen)


def guard_rows(out, prev_rows):
    """The file never publishes fewer rows than the one already published: a shrink is a builder defect."""
    if len(out) < len(prev_rows):
        raise ValueError('refusing to publish %d rows over the published %d' % (len(out), len(prev_rows)))


def guard_fields(out, prev_rows):
    """A field never goes backwards: if the published file carried a stadium on 171 rows, the new one must too."""
    for f in ('stadium_ar', 'referee_ar', 'channel_primary'):
        before = sum(1 for r in prev_rows if r.get(f))
        after = sum(1 for r in out if r.get(f))
        if after < before:
            raise ValueError('refusing to publish %s on %d rows over the published %d' % (f, after, before))


def load_venue_ref():
    """Stadium and referee in Arabic, read off the FotMob match page by the match-details lane."""
    try:
        return load(VENUE_REF).get('matches') or {}
    except Exception:  # noqa: BLE001 - no layer is not an error, it just fills nothing
        return {}


def load_ys_ref():
    """The referee the ysscores match page carries, from the channel lane's own layer.

    Owner 2026-12-07: the referee comes from the page we already read for the channels, and it fills a row only
    where nothing else gave one. Keyed by the current match_key and every older key the layer keeps for it.
    """
    out = {}
    try:
        for m in load(YS_LAYER).get('matches') or []:
            ref = (m.get('referee') or '').strip()
            if not ref:
                continue
            for k in [m.get('match_key')] + list(m.get('key_history') or []):
                if k:
                    out.setdefault(k, ref)
    except Exception:  # noqa: BLE001 - no layer is not an error, it fills nothing
        return {}
    return out


def apply_ys_ref(rec, ys_ref):
    """Fill an empty referee_ar from the page. Never overwrites a referee another source already gave."""
    if ys_ref and not rec.get('referee_ar'):
        rec['referee_ar'] = ys_ref
        return 1
    return 0


def apply_venue_ref(rec, vr):
    """Fill an empty stadium_ar / referee_ar. Never overwrites one the live lane or the channel layer gave."""
    if not vr:
        return 0
    n = 0
    if not rec.get('stadium_ar') and vr.get('stadium_ar'):
        rec['stadium_ar'] = vr['stadium_ar']
        n += 1
    if not rec.get('referee_ar') and vr.get('referee_ar'):
        rec['referee_ar'] = vr['referee_ar']
        n += 1
    return n


def build(prev_doc, channels_rows, live_rows, scorers_rows, ticks, stamp):
    """Pure merge: returns (new document, summary). Raises ValueError if the result would shrink."""
    prev_rows = prev_doc.get('matches') or []
    idx = Index(prev_rows)

    ch_for = {}
    added_from_channels = []
    for ch in channels_rows:
        t = idx.resolve(ch)
        if t is None:
            added_from_channels.append(ch)
        elif id(t) not in ch_for:
            ch_for[id(t)] = ch

    live_for = {}
    for lv in live_rows:
        t = idx.resolve(lv)
        if t is not None and id(t) not in live_for:
            live_for[id(t)] = lv

    sc_for = {}
    for sc in scorers_rows:
        t = idx.resolve(sc)
        if t is not None and id(t) not in sc_for:
            sc_for[id(t)] = sc

    template = sorted({k for r in prev_rows for k in r}
                      | {'channel_primary', 'channel_alt', 'channel_others'})

    vr_rows = load_venue_ref()
    ys_rows = load_ys_ref()
    venue_filled = [0]
    ys_ref_filled = [0]

    def ys_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in ys_rows:
                return ys_rows[k]
        return None

    def vr_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in vr_rows:
                return vr_rows[k]
        return None

    def tick_for(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in ticks:
                return ticks[k]
        return None

    out = []
    for old in prev_rows:
        rec = dict(old)
        ch = ch_for.get(id(old))
        lv = live_for.get(id(old))
        if ch:
            apply_channels(rec, ch)
        if lv:
            apply_live(rec, lv, tick_for(rec))
        elif ch and not rec.get('status') and ch.get('match_state'):
            rec['status'] = ch['match_state']
        apply_scorers(rec, sc_for.get(id(old)), tick_for(rec))
        venue_filled[0] += apply_venue_ref(rec, vr_of(rec))
        ys_ref_filled[0] += apply_ys_ref(rec, ys_of(rec))
        out.append(rec)

    for ch in added_from_channels:
        rec = {k: None for k in template}
        rec['match_key'] = ch.get('match_key')
        rec['date'] = (ch.get('date') or '')[:10]
        rec['kickoff_utc'] = ch.get('kickoff_utc')
        rec['home_ar'] = ch.get('home_name_ar')
        rec['away_ar'] = ch.get('away_name_ar')
        rec['competition_ar'] = ch.get('competition')
        rec['competition_full_ar'] = ch.get('competition_full_ar')
        rec['round_ar'] = ch.get('round_ar')
        rec['canon'] = canon_for(ch.get('kickoff_utc'), ch.get('canon'))
        rec['channel_ar'] = channel_display(ch)
        rec['commentator_ar'] = ch.get('commentator_ar')
        rec['broadcast_scope'] = channel_scope(ch)
        rec['channel_primary'], rec['channel_alt'], rec['channel_others'] = channel_ranks(ch)
        rec['channel_disputed'] = ch.get('channel_disputed') or (True if channel_is_disputed(ch) else None)
        rec['stadium_ar'] = ch.get('venue_ar') or ch.get('stadium')
        rec['referee_ar'] = ch.get('referee_ar')
        rec['home_team_id'] = team_id_from_canon(ch.get('canon'), 'home')
        rec['away_team_id'] = team_id_from_canon(ch.get('canon'), 'away')
        rec['home_fotmob_id'] = ch.get('fotmob_home_id')
        rec['away_fotmob_id'] = ch.get('fotmob_away_id')
        rec['status'] = ch.get('match_state')
        rec['scorers'] = {'home': [], 'away': []}
        rec['legacy_keys'] = [a for a in ([ch.get('match_key')] + list(ch.get('legacy_keys') or [])) if a] or None
        venue_filled[0] += apply_venue_ref(rec, vr_of(rec))
        ys_ref_filled[0] += apply_ys_ref(rec, ys_of(rec))
        out.append(rec)

    # every row carries the three channel fields explicitly, whatever path built it: a row with no channel has
    # a null primary, a row with one channel a null alt, and channel_others is always a list. Owner 2026-12-07.
    for rec in out:
        if 'channel_primary' not in rec:
            rec['channel_primary'] = rec.get('channel_ar')
        if 'channel_alt' not in rec:
            rec['channel_alt'] = None
        if not isinstance(rec.get('channel_others'), list):
            rec['channel_others'] = []

    guard_rows(out, prev_rows)
    guard_fields(out, prev_rows)

    doc = dict(prev_doc)
    doc['matches'] = out
    doc['schema'] = prev_doc.get('schema') or 4
    doc['block'] = prev_doc.get('block') or 'match_center'
    doc['updated_at'] = stamp
    summary = dict(rows=len(out), previous_rows=len(prev_rows), added=len(added_from_channels),
                   live_matched=len(live_for), scorers_matched=len(sc_for),
                   ticks=len(ticks), venue_filled=venue_filled[0], venue_layer=len(vr_rows),
                   referee_from_ys=ys_ref_filled[0], ys_layer=len(ys_rows))
    return doc, summary


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode('utf-8'))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-network', action='store_true', help='use the repo copies only (tests, offline runs)')
    ap.add_argument('--print-summary', action='store_true')
    args = ap.parse_args(argv)

    sources = {}
    prev_doc = load(CENTER)
    channels = load(CHANNELS)
    channels_rows = channels.get('matches') or []

    try:
        scorers_rows = load(SCORERS).get('rows') or []
        sources['match_scorers.json'] = 'ok %d rows' % len(scorers_rows)
    except Exception as e:  # a scorer lane that is behind must not stop the fixture list
        scorers_rows = []
        sources['match_scorers.json'] = 'FAILED %r' % (e,)

    vr_n = len(load_venue_ref())
    sources['data/match_venue_ref.json'] = ('ok %d rows' % vr_n) if vr_n else 'absent (stadium/referee Arabic not filled)'

    live_rows, ticks = [], {}
    if args.no_network:
        sources['live route'] = 'skipped (--no-network)'
        sources['live ticks'] = 'skipped (--no-network)'
    else:
        try:
            live_rows = fetch(LIVE_URL).get('rows') or []
            sources['live route'] = 'ok %d rows' % len(live_rows)
        except Exception as e:
            sources['live route'] = 'FAILED %r' % (e,)
            try:  # the committed mirror is a poorer source, but better than no state at all
                live_rows = load(os.path.join(ROOT, 'match_live.json')).get('rows') or []
                sources['live route'] = 'fell back to the committed mirror, %d rows' % len(live_rows)
            except Exception as e2:
                sources['live route'] = 'FAILED %r / mirror %r' % (e, e2)
        try:
            ticks = fetch(TICKS_URL).get('matches') or {}
            sources['live ticks'] = 'ok %d matches' % len(ticks)
        except Exception as e:
            sources['live ticks'] = 'FAILED %r' % (e,)

    doc, summary = build(prev_doc, channels_rows, live_rows, scorers_rows, ticks, now_utc())

    for k in sorted(sources):
        print('%-20s %s' % (k, sources[k]))
    print('centre rows %(rows)d (was %(previous_rows)d), added %(added)d, live matched %(live_matched)d, '
          'scorers matched %(scorers_matched)d, ticks %(ticks)d' % summary)

    before = json.dumps(prev_doc.get('matches'), ensure_ascii=False, sort_keys=True)
    after = json.dumps(doc.get('matches'), ensure_ascii=False, sort_keys=True)
    if before == after:
        print('no content change: file left alone')
        return 0

    with open(CENTER, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('wrote match_center.json at %s' % doc['updated_at'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
