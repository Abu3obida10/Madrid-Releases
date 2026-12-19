#!/usr/bin/env python3
"""One merge layer over every channel and commentator source.

Owner 2026-12-06: no source is preferred. A value one site carries and another does not is a confirmed
value, not a conflict; two sites that really disagree are both kept. Every run records what each source
said, so a later change is visible instead of silent.

The key is (platform, channel_id): one platform has one commentator. The served file carries no source
name at all - attribution lives in channel_merge_log.json, which the worker does not serve, because the
card is not the only reader of a file the worker hands out.

Writes:
  match_channels.json   broadcasts[] = the merged result (platform, channel, channel_id, commentator_ar,
                        state, and variant VALUES without their source)
  channel_merge_log.json per-run source health and the change list, with attribution

Usage: channel_merge.py [--write] [--match KEY] [--disputed]
"""
import datetime as dt
import hashlib
import json
import feed_stamp
import kickoff_policy  # the zone-kind vocabulary, one owner
import latin_digits  # every number this file publishes is Latin
import match_identity
import merge_log_identity
import placeholder_values
import os
import re
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from placeholder_values import not_a_placeholder  # a word for having nothing is not a name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The review's spelling corrections, read from the file both builders read. Owner 2026-12-13 (parent): one source of
# truth - `pipeline/commentator_review.json` - and no copy of the table in this file's code.
COMMENTATOR_REVIEW = os.path.join(ROOT, 'pipeline', 'commentator_review.json')


def load_commentator_spellings():
    """{from: (to, evidence)} from the review file, or {} when it is absent."""
    try:
        with open(COMMENTATOR_REVIEW, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for s in doc.get('spellings') or []:
        if not isinstance(s, dict):
            continue
        a = str(s.get('from') or '').strip()
        b = str(s.get('to') or '').strip()
        if a and b and a != b:
            out[a] = (b, str(s.get('evidence') or ''))
    return out


def normalise_commentator_spellings(rows, spellings=None):
    """A name is written the way the page that prints it writes it, on every pair and every broadcast.

    Measured on the served channels file: six rows carried a spelling the pages do not print (سعيد الكعبي,
    أحمد خير, عيسى الحربين). The correction is the same man, so nothing is removed: the value is rewritten and the
    pair keeps the row it belongs to. A name that is not in the review's table is never touched.
    """
    spellings = load_commentator_spellings() if spellings is None else spellings
    changed = walked = 0
    for r in rows or ():
        if not isinstance(r, dict):
            continue
        for field in ('pairs', 'broadcasts'):
            for e in r.get(field) or []:
                if not isinstance(e, dict):
                    continue
                cur = str(e.get('commentator') or '').strip()
                if not cur:
                    continue
                walked += 1
                to = spellings.get(cur, (cur,))[0]
                if to != cur:
                    e['commentator'] = to
                    changed += 1
    print('commentator spelling in the channels file: %d name(s) walked, %d rewritten' % (walked, changed))
    return changed

MC = os.path.join(ROOT, 'match_channels.json')
LOG = os.path.join(ROOT, 'channel_merge_log.json')
ALIAS = os.path.join(ROOT, 'channel_alias_ar.json')
LIVE_CENTER = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_center.json'
# Higher wins. ysscores is the owner's primary source; telegram and its OCR lane cover the long tables
# ysscores does not. app_feed has no priority at all: owner 2026-12-07 put it on hold - it is read for the
# health line only until it is proven that the feed is ours, so it never decides a row.
PRIORITY = {'ysscores': 2, 'telegram': 1, 'telegram-ocr': 1, 'early_page_read': 1}
# `centre_carried` has no priority on purpose: it is the centre's own previous value coming back, so it must never
# outrank a lane that read the fixture in this run. Left out of PRIORITY, which reads a missing source as 0.
# 2026-12-10: `filgoal` was a name on this list with no reader, so the lane printed `not_built` on every run
# while the page store already carried a channel for 163 fixtures. The name says which part of the source the
# row came from, because filgoal's own match page and its weekly table are two different reads with two
# different reach - the same naming the platform aliases use.
SOURCES = ['ysscores', 'early_page_read', 'centre_carried', 'elgoal:weekly', 'filgoal:aux.channel', 'live-feed',
           'goal.com', 'telegram', 'telegram-ocr', 'app_feed']


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def norm(s):
    return ar.fold(s, form=None, keep=r'[^0-9a-z\u0600-\u06ff]+')


def channel_ids():
    out = {}
    try:
        for a in json.load(open(ALIAS, encoding='utf-8'))['aliases']:
            lab = a.get('app_name')
            cid = a.get('channel_id') or a.get('platform_id')
            if lab and cid:
                out.setdefault(norm(lab), cid)
    except Exception:  # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------ sources
REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')


def registry_channels():
    try:
        return json.load(open(REGISTRY, encoding='utf-8')).get('channels') or []
    except Exception:  # noqa: BLE001 - no registry, no collapse: the rows are left as they are
        return []


def attach_satellites(rows, channels=None):
    """Every row carries the satellites of the channel it was broadcast on, or null when no transponder is recorded.

    Owner 2026-12-14 (parent): "match_channels.json مالهاش خانة تردد أصلًا ... مصدرها channels_frequencies.json بالاسم،
    واللي مش موجود يبقى null مش سطر مخترع." The frequencies were published all along in the file the app reads, and the
    row that names the fixture carried no way to reach them, so a channel with a recorded transponder reached the screen
    with nothing under it.

    The candidates are tried in the order the row itself states them: the row's own `channel` (the primary it draws),
    then each broadcast's `channel_id` (the registry's own id, exact), then each broadcast's channel name. The first
    candidate whose registry entry carries a transponder wins, and `satellites_from` says which one it was. When no
    candidate has a transponder the value is null, and `satellites_from` still names the channel that was found, so a
    null reads as "this channel has none recorded" and not as "nobody looked". Nothing is ever synthesised: the list is
    the registry's own, copied. Returns the counts the run prints.
    """
    chans = channels if channels is not None else registry_channels()
    by_id, by_name = {}, {}
    for c in chans or []:
        if str(c.get('merged_into') or '').strip():
            continue  # a tombstone answers for no channel: the row it names is the one with the transponder
        cid = str(c.get('channel_id') or '').strip()
        if cid:
            by_id.setdefault(cid, c)
        for nm in [c.get('channel_ar'), c.get('name_key')] + list(c.get('aliases_ar') or []):
            nm = str(nm or '').strip()
            if nm:
                by_name.setdefault(nm, c)
                by_name.setdefault(norm(nm), c)
    out = {'by_id': 0, 'by_name': 0, 'absent': 0, 'empty': 0}
    for row in rows or []:
        cands = []
        if str(row.get('channel') or '').strip():
            cands.append(('name', str(row.get('channel')).strip()))
        for b in (row.get('broadcasts') or []):
            if not isinstance(b, dict):
                continue
            if str(b.get('channel_id') or '').strip():
                cands.append(('channel_id', str(b.get('channel_id')).strip()))
            if str(b.get('channel') or '').strip():
                cands.append(('name', str(b.get('channel')).strip()))
        found, how, sats = None, None, []
        for kind, key in cands:
            c = by_id.get(key) if kind == 'channel_id' else (by_name.get(key) or by_name.get(norm(key)))
            if not c:
                continue
            if found is None:
                found, how = c, kind + ':' + key
            got = [s for s in (c.get('satellites') or []) if isinstance(s, dict)]
            if got:
                found, how, sats = c, kind + ':' + key, got
                break
        row['satellites'] = sats or None
        row['satellites_from'] = how
        if not found:
            out['absent'] += 1
        elif not sats:
            out['empty'] += 1
        elif how.startswith('channel_id'):
            out['by_id'] += 1
        else:
            out['by_name'] += 1
    return out


def _rid(nm):
    return ar .fold (nm ,form =None ,keep =r'[^0-9a-z\u0600-\u06ff]+')


# A label that names a broadcaster's platform, not one channel: {folded label: id prefix}, plus the state to
# serve when the label carries one of its channels' ids by mistake.
PLATFORM_ONLY = {
    _rid('ثمانية'): 'thmanyah',
    _rid('ثمانية') + '!': '«ثمانية» alone names more than one channel (the app and the numbered channels), so no single id is claimed',
    # Pipeline parent 2026-12-11: «الوان» is a platform label, and the source writes its channels with a number
    # («الوان 3»). The bare word is not a channel, so it claims no id, and beside a numbered sibling it is the
    # same broadcaster written twice.
    _rid('الوان'): 'alwan',
    _rid('الوان') + '!': '«الوان» alone names the platform and not one of its numbered channels, so no single id is claimed',
}


def label_candidates(nm):
    """The normalised label, plus the part before a trailing platform phrase ("shashaمنصهشاشا" -> "shasha").

    Owner 2026-12-07: a source wrote "Shasha منصة شاشا", which is one channel named twice, and the row stayed
    unresolved with no id because the whole string matched nothing. Splitting on the platform word finds the
    channel the label already names; nothing is guessed beyond that.
    """
    out = [nm]
    for sep in ('منصه', 'منصة'):
        if sep in nm:
            head = nm.split(sep)[0]
            if head and head not in out:
                out.append(head)
    return out


def _absorb(best, other):
    """Keep one row and carry everything the other one knew into it. Nothing is dropped silently."""
    for k in ('sources', 'origin_set'):
        if other.get(k):
            cur = best.setdefault(k, [])
            for v in other[k]:
                if v not in cur:
                    cur.append(v)
    if other.get('tags'):
        cur = best.setdefault('tags', [])
        for v in other['tags']:
            if v not in cur:
                cur.append(v)
    for k, v in other.items():
        if k in ('sources', 'origin_set', 'tags') or k == 'channel':
            continue
        if best.get(k) in (None, '', [], {}) and v not in (None, '', [], {}):
            best[k] = v
    seen = best.setdefault('channel_rows_collapsed', [])
    for nm in [other.get('channel')] + list(other.get('channel_rows_collapsed') or []):
        if nm and nm != best.get('channel') and nm not in seen:
            seen.append(nm)


def _score(r, meta):
    """Higher wins: a row that names a commentator, then a channel with a transponder, then the fuller name."""
    mt = meta.get(r.get('channel_id')) or {}
    return (1 if (r.get('commentator_ar') or r.get('commentator')) else 0,
            1 if (mt.get('satellites') or []) else 0,
            len(r.get('channel') or ''))


def _names_arabic(row, meta):
    """1 when the row's channel name is Arabic (and the registry knows it), 0 when it is not."""
    name = row.get('channel') or ''
    arabic = any('\u0600' <= c <= '\u06ff' for c in name)
    known = (meta.get(row.get('channel_id')) or {}).get('channel_ar') or ''
    return 1 if (arabic and norm(name) == norm(known)) else (1 if arabic else 0)


def collapse_one_row_per_channel(doc, registry=None):
    """One row per (match, channel_id), in pairs[] and in broadcasts[].

    Owner 2026-12-07, three defects he catches by eye:
      * the same channel twice in one match (the أبها row carried three rows that are all thmanyah1);
      * a generic parent next to its own specific channel (bare «بي إن سبورت» beside «بي إن سبورت 5»);
      * a channel with a satellite frequency rendered as an app, or a display name sitting in the id field
        (the الزلفي row carried thmanyah2 against «ثمانية 3», whose registry key is thmanyah3).
    The rule lives here and not in a lane's file: match_channels.json has one writer, and a collapse applied
    anywhere else is overwritten by the next build.

    The registry decides identity and kind. A name that is not an exact registry name or alias after folding
    case, punctuation and the Arabic letter variants stays as it is: no fuzzy matching.
    """
    chans = registry if registry is not None else registry_channels()
    ids = {c['channel_id'] for c in chans if c.get('channel_id')}
    meta = {c['channel_id']: c for c in chans if c.get('channel_id')}
    by_name, by_name_by_key = {}, {}
    for c in chans:
        for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if s:
                by_name.setdefault(_rid(s), c['channel_id'])
        if c.get('channel_id'):
            by_name_by_key.setdefault(_rid(c['channel_id']), c['channel_id'])
    st = {'rows_before': 0, 'rows_after': 0, 'collapsed': 0, 'parent_dropped': 0,
          'ids_repaired': 0, 'kind_fixed': 0, 'matches': 0}
    if not ids:
        return st
    for m in doc.get('matches') or []:
        touched = False
        for key in ('broadcasts', 'pairs'):
            rows = m.get(key) or []
            if not rows:
                continue
            st['rows_before'] += len(rows)
            for r in rows:
                nm = _rid(r.get('channel'))
                cur = r.get('channel_id')
                # the name wins when it is an exact registry name, alias, or the key itself written with a
                # different case ("Thmanyah 1" is the key thmanyah1). A valid id that names a different
                # channel than the row's own name is the wrong sibling, not a match.
                want = None
                for cand in label_candidates(nm):
                    want = by_name.get(cand) or by_name_by_key.get(cand)
                    if want:
                        break
                # 2026-12-15 (parent): a tombstone answers for no channel. `Al Kass One` is `alkassone2`'s own
                # name and `alkassone2` merges into `alkassone`, so the fill wrote the dead id on three rows while
                # the live one stood on the same row - and the name check below could not see it, because the dead
                # row's own `channel_ar` is the very name on the row. Both the wanted id and the id already there
                # are walked to the row they merged into before either is compared.
                def _live(cid, seen=None):
                    seen = seen or set()
                    while cid and cid not in seen:
                        seen.add(cid)
                        nxt = str((meta.get(cid) or {}).get('merged_into') or '').strip()
                        if not nxt or nxt == cid:
                            break
                        cid = nxt
                    return cid
                want = _live(want)
                if cur and _live(cur) != cur:
                    r['channel_id_previous'] = cur
                    r['channel_id'] = _live(cur)
                    r['channel_id_source'] = ('channel_merge.py: the id named a merged row; the row it merged into '
                                              'is the channel')
                    st['ids_repaired'] += 1
                    touched = True
                    continue
                if want and cur != want and _rid((meta.get(cur) or {}).get('channel_ar')) != nm:
                    if cur:
                        r['channel_id_previous'] = cur
                    r['channel_id'] = want
                    r['channel_id_source'] = 'channel_merge.py: exact registry name'
                    st['ids_repaired'] += 1
                    touched = True
                elif not want and cur and nm in PLATFORM_ONLY and PLATFORM_ONLY[nm].startswith(str(cur)[:7]):
                    # a bare platform label wearing one of its channels' ids: the label names the platform,
                    # not that channel (owner 2026-12-07: bare «ثمانية» is null with a state)
                    r['channel_id_previous'] = cur
                    r['channel_id'] = None
                    r['channel_id_state'] = PLATFORM_ONLY[nm + '!']
                    st['ids_repaired'] += 1
                    touched = True
            groups, order = {}, []
            for r in rows:
                k = r.get('channel_id') or ('name:' + _rid(r.get('channel')))
                if k not in groups:
                    groups[k] = []
                    order.append(k)
                groups[k].append(r)
            for k in list(order):
                if k.startswith('name:') or k not in groups:
                    continue
                pk, pc = meta.get(k) or {}, _rid((meta.get(k) or {}).get('channel_ar'))
                if not pk or pk.get('satellites'):
                    continue          # a specific channel is never folded into anything
                for other in list(order):
                    if other == k or other.startswith('name:') or other not in groups:
                        continue
                    oc = meta.get(other) or {}
                    if other.startswith(k) and pc and _rid(oc.get('channel_ar')).startswith(pc) and (oc.get('satellites') or []):
                        groups[other].extend(groups.pop(k))
                        order.remove(k)
                        st['parent_dropped'] += 1
                        touched = True
                        break
            # a bare platform row next to one of its own channels is the same broadcaster twice
            for k in list(order):
                if not k.startswith('name:'):
                    continue
                lab = k[5:]
                if lab not in PLATFORM_ONLY:
                    continue
                pref = PLATFORM_ONLY[lab]
                sibs = [o for o in order if not o.startswith('name:') and str(o).startswith(pref)]
                if not sibs:
                    continue
                keep = groups[sibs[0]]
                for r in groups.pop(k):
                    if keep:
                        _absorb(keep[0], r)
                order.remove(k)
                st['parent_dropped'] += 1
                touched = True
            out = []
            for k in order:
                g = groups.get(k) or []
                if len(g) > 1:
                    # Pipeline parent 2026-12-11: the Arabic name is what the card renders. When two rows for the
                    # same channel are folded into one, an Arabic name the registry knows wins the tie over the
                    # Latin spelling of the same channel, so the collapse cannot hand the slot back to Latin.
                    best = max(g, key=lambda r: (_score(r, meta), _names_arabic(r, meta)))
                    for r in g:
                        if r is not best:
                            _absorb(best, r)
                    st['collapsed'] += len(g) - 1
                    touched = True
                    g = [best]
                out.extend(g)
            for r in out:
                mt = meta.get(r.get('channel_id')) or {}
                want = mt.get('kind')
                # Owner 2026-12-12 (parent): the registry decides the kind, and a satellite line is not a kind.
                # The old condition was `want in ('tv', 'app') and (want == 'app' or mt.get('satellites'))`, which
                # let a satellite line decide the kind in two ways: a `tv` channel only got corrected once it had
                # a line, and a `terrestrial` channel lost its kind the moment it gained one, because the override
                # then rewrote it to `tv` and moved `terrestrial` into `channel_kind_previous`. A row's kind and a
                # row's lines are two independent facts. The registry carries the kind for every row it holds, so
                # the merge copies it and asks the lines nothing.
                if want and r.get('channel_kind') != want:
                    if r.get('channel_kind'):
                        r['channel_kind_previous'] = r.get('channel_kind')
                    r['channel_kind'] = want
                    st['kind_fixed'] += 1
                    touched = True
                # Owner 2026-12-07: the gate counts a platform-kind entry with no platform as an error, because it
                # cannot be told apart from the same channel on another platform. The registry knows the platform,
                # so the merge fills it rather than leaving the card with a row nobody can place.
                if (r.get('channel_kind') in ('app', 'platform') and not (r.get('platform') or '').strip()
                        and (mt.get('platform') or '').strip()):
                    r['platform'] = canon_platform(mt['platform'])
                    r['platform_source'] = 'channel_merge.py: registry platform for the channel id'
                    st['platform_filled'] = st.get('platform_filled', 0) + 1
                    touched = True
            st['rows_after'] += len(out)
            m[key] = out
        if touched:
            st['matches'] += 1
    return st


def drop_duplicate_channel_rows(file_rows):
    """One row per (match, channel_id), as the LAST step before the file is written.

    Owner 2026-12-14, from the screen: the same channel printed twice in one match, once in Arabic and once in
    Latin («أون سبورت» beside «ON Sport», «ستارزبلاي» beside «StarzPlay»). The collapse above already carries the
    rule, but it runs before the passes that ADD rows - `channel_two_values` publishes both values when two
    sources name two channels, and a lane can append a row of its own - so a twin created after the collapse
    reached the file. A rule that must hold in the served file has to run against the rows the file is written
    from, in the same step.

    This pass only removes an exact repeat of a `channel_id` that is already in the same match. It does not
    repair ids, does not touch a row without a channel_id, and does not drop a generic parent beside its own
    specific channel - those belong to `collapse_one_row_per_channel`, which stays where it is. The Arabic name
    wins, then the row carrying more sources, then more tags; every dropped row is returned so the log can name
    it.
    """
    def is_arabic(name):
        return any('\u0600' <= ch <= '\u06ff' for ch in (name or ''))

    def score(row):
        return (1 if is_arabic(row.get('channel')) else 0,
                len(row.get('sources') or []), len(row.get('tags') or []))

    dropped = []
    for m in file_rows:
        for key in ('broadcasts', 'pairs'):
            rows_ = m.get(key) or []
            if len(rows_) < 2:
                continue
            keep, by_id = [], {}
            for r in rows_:
                cid = (r.get('channel_id') or '').strip()
                if not cid:
                    keep.append(r)
                    continue
                if cid not in by_id:
                    by_id[cid] = r
                    keep.append(r)
                else:
                    have = by_id[cid]
                    if score(r) > score(have):
                        keep[keep.index(have)] = r
                        by_id[cid] = r
                        gone = have
                    else:
                        gone = r
                    dropped.append({'match_key': m.get('match_key'), 'list': key, 'channel_id': cid,
                                    'dropped_channel': gone.get('channel'), 'kept_channel': by_id[cid].get('channel')})
            if len(keep) != len(rows_):
                m[key] = keep
    return dropped


def fill_channel_ids_on_every_row(rows, chans=None):
    """Give a row its channel id from the registry name, on every row in the published file.

    Pipeline parent 2026-12-11: `main()` splits the file into `rows` and `hidden_rows`, runs every pass on `rows`,
    and then publishes `file_rows = rows + hidden_rows`. So 245 of 1051 published rows carried fields no pass ever
    touched, and a reader could not tell that from a field that is genuinely empty. Measured on the served file:
    three rows named «المغربية الرياضية» carried no channel id while the registry has it under the same folded name,
    and the `pairs[]` row on the same match carried it already - the name resolved, the pass never saw the row.

    The rule this pass is allowed to exist under, and the reason `collapse_one_row_per_channel` may NOT be moved onto
    `file_rows`: **a pass that only fills may run on every row in the published file; a pass that can merge, delete or
    rewrite may run only on the visible rows.** This one sets `channel_id` where it is empty and does nothing else -
    it never merges two rows, never drops a parent, never rewrites a value that is there.

    An entry whose `channel_id_state` says why its id is null (a bare platform label wearing one of its channels'
    ids) is left exactly as it is: that null is a decision, not a gap.
    """
    chans = chans if chans is not None else registry_channels()
    by_name = {}
    for c in chans:
        if not c.get('channel_id'):
            continue
        if str(c.get('merged_into') or '').strip():
            continue  # a tombstone answers for no channel: the row it names is the one that carries the id
        for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if s:
                by_name.setdefault(_rid(s), c['channel_id'])
        by_name.setdefault(_rid(c['channel_id']), c['channel_id'])
    filled = 0
    for r in rows:
        if not isinstance(r, dict):
            continue
        for key in ('broadcasts', 'pairs'):
            for e in r.get(key) or []:
                if not isinstance(e, dict) or e.get('channel_id'):
                    continue
                # 2026-12-15 (parent): `unresolved_name` is a decision made when the name matched nothing. It is not
                # a decision that survives the registry gaining the name: `Thmanyah منصة ثمانية` was marked on two
                # rows and the registry carries it as an alias, so the mark was holding a resolvable name unresolved.
                # Every other state is a decision about what the name IS, and stays.
                if e.get('channel_id_state') and e.get('channel_id_state') != 'unresolved_name':
                    continue
                nm = _rid(e.get('channel'))
                want = None
                for cand in label_candidates(nm):
                    want = by_name.get(cand)
                    if want:
                        break
                if want:
                    if e.get('channel_id_state') == 'unresolved_name':
                        e['channel_id_state_cleared'] = 'unresolved_name'
                        e.pop('channel_id_state', None)
                        e['channel_id_source'] = ('channel_merge.py: the name is a registry alias, so the '
                                                  'unresolved_name mark it carried no longer holds')
                    else:
                        e['channel_id_source'] = ('channel_merge.py: exact registry name (fill on a row no merge '
                                                  'reaches)')
                    e['channel_id'] = want
                    filled += 1
    return filled


def point_every_id_at_the_channel_it_names(rows, chans=None):
    """An id that names another channel is corrected to the channel the entry names.

    Owner 2026-12-15 11:27 Cairo (parent): two ids in the published file named the wrong channel, measured by
    `tests/test_channel_id_registry.py::test_no_channel_name_carries_ids_that_disagree`:

      - `alkassone2` is a tombstone (`merged_into: alkassone`) and still stood on six rows. The fill skips a
        tombstone when it looks a name up, so an id already on the row was never rewritten.
      - `sporttv1tv1` («Sport TV 1 (Å TV 1)») stood on the row printed `Sport TV 1`, whose registry channel is
        `sporttv1`. The two are NOT merged - there is no evidence they are one channel - so the row is corrected
        and the registry is left alone.

    One rule covers both: the published id must be the id of the channel the entry names. A tombstone's target is
    followed (and a chain to its end), and an id whose registry display name is not the name the entry prints gives
    way to the live channel whose display name is. Nothing is merged, nothing is deleted, and an entry whose name
    matches no registry channel is left exactly as it is.
    """
    chans = chans if chans is not None else registry_channels()
    by_id, by_display = {}, {}
    for c in chans or []:
        cid = str(c.get('channel_id') or '').strip()
        if not cid:
            continue
        by_id.setdefault(cid, c)
        if not str(c.get('merged_into') or '').strip():
            disp = _rid(c.get('channel_ar'))
            if disp:
                by_display.setdefault(disp, cid)
    out = {'tombstone': 0, 'name': 0}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        for key in ('broadcasts', 'pairs'):
            for e in r.get(key) or []:
                if not isinstance(e, dict):
                    continue
                cid = str(e.get('channel_id') or '').strip()
                if not cid:
                    continue
                target, seen = cid, set()
                while target in by_id and str(by_id[target].get('merged_into') or '').strip() \
                        and target not in seen:
                    seen.add(target)
                    target = str(by_id[target].get('merged_into') or '').strip()
                if target and target != cid and target in by_id:
                    e['channel_id'] = target
                    e['channel_id_source'] = ('channel_merge.py: the id named a merged row; the row it merged into '
                                              'is the channel')
                    cid = target
                    out['tombstone'] += 1
                nm = _rid(e.get('channel'))
                if not nm:
                    continue
                want = by_display.get(nm)
                if not want or want == cid:
                    continue
                own = by_id.get(cid) or {}
                own_names = {_rid(own.get('channel_ar'))} | {_rid(a) for a in (own.get('aliases_ar') or [])}
                own_names.discard('')
                if nm in own_names:
                    continue
                e['channel_id'] = want
                e['channel_id_source'] = ('channel_merge.py: the id named another channel than the one printed on '
                                          'the row; the registry channel with this name is this id')
                out['name'] += 1
    return out


def read_ysscores(rows, ids):
    """ysscores is the layer already applied to pairs[]: it is the only source that carries both fields."""
    out, n = {}, 0
    for r in rows:
        recs = []
        for p in r.get('pairs') or []:
            ch, com = p.get('channel'), p.get('commentator')
            if not ch and not com:
                continue
            recs.append({'platform': canon_platform(p.get('platform')), 'channel': ch, 'commentator': com,
                         'channel_kind': p.get('channel_kind'),
                         'broadcast_scope': p.get('broadcast_scope'),
                         'region': p.get('region')})
            n += 1
        if recs:
            out[r['match_key']] = recs
    return out, {'ok': True, 'matches': len(out), 'records': n}


def read_goal_com(rows):
    """goal.com carries channels only, and it is the tie-breaker for a channel disagreement."""
    try:
        import refresh_channels as rc  # noqa: PLC0415  (same directory, keeps this file readable)
        home = rc.get(rc.HOME)
        arts = rc.find_articles(home)
        if not arts:
            return {}, {'ok': False, 'error': 'no daily-table article on the home page'}
        art = arts[0]
        day, url = (art[0], art[1]) if isinstance(art, (tuple, list)) else (None, art)
        page = rc.get(url)
        table = rc.parse_table(page)
        out = {}
        for tr in table:
            best, _sc = rc.match_row(tr, day, rows, min_sim=0.7)
            if best and tr.get('channel'):
                out.setdefault(best['match_key'], []).append(
                    {'platform': None, 'channel': tr.get('channel'), 'commentator': None})
        return out, {'ok': True, 'matches': len(out), 'records': sum(len(v) for v in out.values())}
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:120])}


# Every channel the owner named. A name leaves the fetch list only with the measurement that took it out, kept
# here rather than deleted, so a source that stopped answering is a recorded fact and not a name that vanished.
# Owner 2026-12-10 (parent): ten of the sixteen channels he listed returned nothing, and a dead channel was
# still being fetched every cycle. A channel is paused, never silently dropped: TG_PAUSED carries the date, the
# measurement and who took it, and `skipped` in the log below prints it on every run.
TG_ALL = ['OWSR_3', 'magicoo3', 'matches_today2', 'matches_today2317260', 'infosat44',
          'AlwanSports', 'sport_news_6', 'Offsideahdaff']

TG_PAUSED = {
    'matches_today2317260': {
        'state': 'gone',
        'why': 'the account does not exist: t.me/s/<name> answers 302 with no subscriber count and no post, so '
               'every cycle read nothing',
        'last_post_at': None,
        'measured_at': '2026-12-10',
        'measured_by': 'channel lane, one GET on t.me/s/matches_today2317260',
    },
    'infosat44': {
        'state': 'quiet',
        'why': 'readable and not posting: the preview carried 3 posts and none inside 24 hours',
        'last_post_at': '2026-12-08T20:07:40Z',
        'measured_at': '2026-12-10T11:35:23Z',
        'measured_by': 'news lane, pipeline/news_ticker_log.json',
    },
    'AlwanSports': {
        'state': 'quiet',
        'why': 'readable and not posting for 12 days: the preview carried 4 posts, none inside 24 hours',
        'last_post_at': '2026-11-28T20:42:39Z',
        'measured_at': '2026-12-10T11:35:23Z',
        'measured_by': 'news lane, pipeline/news_ticker_log.json',
    },
}

# Putting a name back in the fetch list is the whole of bringing it back: delete its TG_PAUSED entry.
# Owner 2026-12-10 (parent): a channel that is read every cycle and produces nothing is paused the same way, and the
# record lives in one place (telegram_channels_status.NOT_FETCHED) so this lane and the news lane cannot disagree
# about which channels are being fetched.
try:  # noqa: SIM105 - the import is optional: a tree without the status module still fetches its channels
    import telegram_channels_status as _tcs
    _NOT_FETCHED = _tcs.NOT_FETCHED
except Exception:  # noqa: BLE001
    _NOT_FETCHED = {}
for _name, _rec in _NOT_FETCHED.items():
    TG_PAUSED.setdefault(_name, dict(_rec, measured_by='channel lane, t.me/s preview at 2026-12-10T13:58Z'))
TG = [c for c in TG_ALL if c not in TG_PAUSED]
TG_UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'


def _get(url):
    import urllib.request
    r = urllib.request.Request(quote_url(url), headers={'User-Agent': TG_UA})
    return urllib.request.urlopen(r, timeout=25).read().decode('utf-8', 'replace')


def _text(html):
    import re
    t = re.sub(r'<br\s*/?>', ' ', html or '')
    t = re.sub(r'<[^>]+>', ' ', t)
    return ' '.join(t.replace('&amp;', '&').replace('&quot;', '"').split())


def telegram_records(posts_by_channel, rows, labels):
    """Pure: (match_key -> records), rows contributed, posts used.

    A channel counts only when it is a label already in the alias table, and the post must name the fixture.
    Zero or several candidate fixtures means the post is not usable, so nothing is claimed.
    """
    out, contributed, used_posts = {}, 0, 0
    out, contributed, used_posts = {}, 0, 0
    # Pipeline parent 2026-12-11: this lane carried the same defect as the OCR job - it matched a bare platform
    # label and answered «الوان» for a line that wrote «الوان 3». One rule for both lanes: a platform label is
    # read with its number, and the platform travels beside the name instead of taking the channel's place.
    import telegram_ocr as _to  # noqa: PLC0415  (same directory; the label rule lives with the labels)
    labels = [l for l in labels if norm(l) not in _to.PLATFORM_NUMBERED]
    for name, html_posts in posts_by_channel.items():
        for t in html_posts:
            for line in [t] + [l for l in t.split('\n') if l.strip() and l != t]:
                tn = norm(line)
                if not tn:
                    continue
                numbered = _to.numbered_platform_hits(line)
                hit = None
                if not numbered:
                    hit = next((l for l in labels if norm(l) in tn), None)
                    if not hit:
                        continue
                cand = []
                for r in rows:
                    h, a = norm(r.get('home_name_ar')), norm(r.get('away_name_ar'))
                    if h and a and h in tn and a in tn:
                        cand.append(r)
                if len(cand) != 1:
                    continue  # names the fixture zero times or several times: not usable
                for ch, plat, num in (numbered or [(hit, None, None)]):
                    out.setdefault(cand[0]['match_key'], []).append(
                        {'platform': plat, 'channel': ch, 'channel_number': num, 'commentator': None})
                    contributed += 1
                    used_posts += 1
            continue
    return out, contributed, used_posts


def paused_health():
    """The paused channels as the merge log prints them. A fetch that stops has to say so, on every run."""
    return {n: {'state': v.get('state'), 'last_post_at': v.get('last_post_at'), 'why': v.get('why'),
                'measured_at': v.get('measured_at')} for n, v in TG_PAUSED.items()}


def read_telegram(rows):
    """t.me/s/<channel> is the public web preview: newest posts first, no account needed.

    Owner 2026-12-06: the schedule channels post pictures, not text. A channel that does not resolve is a
    FAILED source, never an empty one, and a picture post is reported as a picture post so it can never be
    read as an empty schedule.
    """
    import re
    per, got_text, posts_by_channel = {}, 0, {}
    for name in TG:
        try:
            # 2026-12-07 (owner): a plain fetch returns a cached, stale copy; a changing query string
            # returns today's posts. Without this the 30-minute cadence reads November.
            html = _get('https://t.me/s/%s?_=%d' % (name, int(time.time())))
        except Exception as e:  # noqa: BLE001
            per[name] = {'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:80])}
            continue
        blocks = re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', html, re.S)
        posts = [_text(b) for b in blocks]
        # a long post comes back as its first line only. Mark it and keep it out of the merge: unknown,
        # never empty.
        cut = [t for t in posts if t.endswith('\u2026') or t.endswith('...')]
        posts = [t for t in posts if not (t.endswith('\u2026') or t.endswith('...'))]
        photos = len(re.findall(r'tgme_widget_message_photo_wrap', html))
        channel_words = [t for t in posts if ('قناة' in t or 'معلق' in t or 'beIN' in t or 'بين سبورت' in t)]
        posts_by_channel[name] = posts
        per[name] = {'ok': True, 'text_posts': len(posts), 'truncated_posts': len(cut),
                     'photo_posts': photos,
                     'posts_mentioning_channel': len(channel_words),
                     'schedule_is_a_picture': bool(photos and not channel_words)}
        got_text += len(channel_words)
    # 2026-12-07 (owner): a channel only counts when it resolves to a label already in the alias table, and
    # the post has to name the fixture it belongs to. No fuzzy channel name, and no guessing which match a
    # post means: an ambiguous post contributes nothing and the field stays null.
    labels = []
    try:
        for a in json.load(open(ALIAS, encoding='utf-8'))['aliases']:
            if a.get('app_name'):
                labels.append(a['app_name'])
    except Exception:  # noqa: BLE001
        pass
    labels = sorted({l for l in labels if norm(l)}, key=len, reverse=True)
    out, contributed, used_posts = telegram_records(posts_by_channel, rows, labels)
    ok = any(v.get('ok') for v in per.values())
    failed = sorted(n for n, v in per.items() if not v.get('ok'))
    picture = sorted(n for n, v in per.items() if v.get('schedule_is_a_picture'))
    truncated = sorted(n for n, v in per.items() if v.get('truncated_posts'))
    # A paused channel is printed on every run: a fetch that stops has to say so, or the next reader believes
    # the list was always this short.
    skipped = paused_health()
    health = {'ok': ok, 'channels_read': sum(1 for v in per.values() if v.get('ok')),
              'channels_failed': failed, 'picture_only': picture,
              'skipped': skipped, 'channels_skipped': sorted(skipped),
              'truncated_channels': truncated,
              'truncated_posts': sum(v.get('truncated_posts') or 0 for v in per.values()),
              'posts_mentioning_channel': got_text, 'rows_contributed': contributed,
              'matches_contributed': len(out), 'per_channel': per}
    return out, health


def read_app_feed(rows):
    """The app's own published layer (match_center) is a source in its own right.

    Owner 2026-12-07: this layer is authoritative. Its value is the one served; a source that disagrees is
    recorded disputed and does not remove the app's value. It never counts as a second source agreeing
    (it is built from this file, so counting it would let the merge confirm its own output).
    """
    out, n = {}, 0
    # 2026-12-07 (owner): the app does not read a file in this repo, it reads the worker directly:
    # GET /v1/file/match_center.json. That is the layer the card shows, so it is the one read here; the
    # repo copy is only a fallback and the health line says which one was used.
    center, origin = None, None
    try:
        import urllib.request
        req = urllib.request.Request(quote_url(LIVE_CENTER), headers={'User-Agent': 'madrid-live-bot'})
        center = json.loads(urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace'))['matches']
        origin = 'live worker'
    except Exception:  # noqa: BLE001
        try:
            center = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']
            origin = 'repo copy'
        except Exception as e:  # noqa: BLE001
            return {}, {'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:80])}
    by_key = {m['match_key']: m for m in rows}
    for c in center:
        k = c.get('match_key')
        if not k or not c.get('channel_ar'):
            continue
        m = by_key.get(k)
        if not m:
            continue
        out.setdefault(k, []).append({'platform': None, 'channel': c['channel_ar'],
                                      'commentator': c.get('commentator_ar'),
                                      'authoritative': True})
        n += 1
    return out, {'ok': True, 'origin': origin, 'matches': len(out), 'records': n}


def read_telegram_ocr(rows):
    """Whatever the OCR job last produced. Its own cadence; this only reads the file.

    Pipeline parent 2026-12-11: the record's own platform and channel number travel with it. This function used to
    write `platform: None` on every record it read, so a lane that knew the platform («الوان» for «الوان 3») had
    it thrown away here and the card showed a channel nobody could place.
    """
    path = os.path.join(ROOT, 'pipeline', 'telegram_ocr.json')
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no ocr output yet (%s)' % type(e).__name__}
    out = {}
    for k, recs in (doc.get('matches') or {}).items():
        out[k] = [{'platform': r.get('platform'), 'channel': r.get('channel'),
                   'channel_number': r.get('channel_number'), 'commentator': None} for r in recs]
    return out, {'ok': True, 'run_at': doc.get('run_at'),
                 'matches': len(out), 'records': sum(len(v) for v in out.values()),
                 'readable': (doc.get('counts') or {}).get('readable'),
                 'unreadable': (doc.get('counts') or {}).get('unreadable')}


FILGOAL_PAGES = os.path.join(ROOT, 'data', 'filgoal_match_pages.json')


EARLY_READS = os.path.join(ROOT, 'pipeline', 'channel_early_reads.json')


# A fixture whose page was read and whose channel box named nothing. The read is a fact about the fixture, so the
# row keeps it; `not_yet` is then left meaning exactly one thing - nobody has read this fixture yet.
NOT_LISTED = 'not_listed'
READ_NO_CHANNEL_BOX = 'read_no_channel_box'
NOT_LISTED_NOTE = ('قُرئت صفحة المباراة في %s ولم تُسمِّ قناة؛ هذه قراءة تمت، وليست خانة لم يقرأها أحد')


def read_early_page_verdicts():
    """match_key -> the early read that named no channel, with the time it was read.

    Pipeline parent 2026-12-11: 33 followed fixtures were read on 2026-12-09 and their pages named no channel. The
    reads sat in pipeline/channel_early_reads.json with their times, the centre carried the verdict and the read
    time, and match_channels published all 33 as `not_yet` - the state that says nobody looked. `not_yet` is the
    one state a reader takes as "no read behind this", so a read that named nothing has to leave its own mark.
    """
    try:
        doc = json.load(open(EARLY_READS, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no early reads yet (%s)' % type(e).__name__}
    out, no_time = {}, 0
    for rec in doc.get('rows') or []:
        # Pipeline parent 2026-12-11: `read_no_channel_box` is an attempt the page-reader recorded: the fixture's
        # own page was opened and named no channel this lane could parse. It is not `not_listed` (that says the
        # page printed «غير مدرج») and it is not silence - the row has to say somebody looked.
        if str(rec.get('channel_state') or '').strip() not in (NOT_LISTED, READ_NO_CHANNEL_BOX):
            continue
        read_at = str(rec.get('read_at_utc') or '').strip()
        if not read_at:
            # a verdict with no read time is not a read this row can prove: counted, never written as one
            no_time += 1
            continue
        out[rec.get('match_key')] = {'read_at_utc': read_at, 'source_url': rec.get('source_url') or ''}
    return out, {'ok': True, 'generated_utc': doc.get('generated_utc'), 'rows': len(doc.get('rows') or []),
                 'named_no_channel': len(out), 'verdict_with_no_time': no_time}


def read_early_page_commentator_verdicts():
    """match_key -> the commentator box that was read: its state and the time of that read.

    Pipeline parent 2026-12-11: `not_listed` says "looked and found none", and the file was saying it about a box
    nobody had read - only the channel box was ever read. The page-reader records the commentator box beside it
    (`named`, `not_announced_yet`, `read_no_commentator_box`), so the difference between "the page has not been
    told yet" and "nobody looked" is a read with a time on it instead of an inference from a missing pair.
    """
    try:
        doc = json.load(open(EARLY_READS, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no early reads yet (%s)' % type(e).__name__}
    out, no_time = {}, 0
    for rec in doc.get('rows') or []:
        state = str(rec.get('commentator_state') or '').strip()
        if state not in ('named', COMMENTATOR_READ_NO_NAME, 'read_no_commentator_box'):
            continue
        read_at = str(rec.get('commentator_read_at_utc') or rec.get('read_at_utc') or '').strip()
        if not read_at:
            # a verdict with no read time is not a read this row can prove: counted, never written as one
            no_time += 1
            continue
        out[rec.get('match_key')] = {'state': state, 'read_at_utc': read_at,
                                     'commentator_ar': rec.get('commentator_ar')}
    return out, {'ok': True, 'generated_utc': doc.get('generated_utc'), 'rows': len(doc.get('rows') or []),
                 'commentator_reads': len(out), 'verdict_with_no_time': no_time}


SOON_HOURS = 48


def soon_without_a_channel(rows, now=None):
    """Rows whose kickoff is inside the next SOON_HOURS and still say `not_yet`.

    Pipeline parent 2026-12-11: `not_yet` is not a defect by itself - a match a month away has no announced
    channel and that is normal. What is a defect is a match inside the window the viewer is about to watch, with
    no channel behind it: he opens the card and finds nothing. The count is measured from each row's own
    kickoff, never typed, and it splits the rows nobody ever tried to read from the rows that were read and named
    nothing - "nobody looked" is not the same fact as "we looked and found none".
    """
    now = now or dt.datetime.utcnow()
    edge = now + dt.timedelta(hours=SOON_HOURS)
    out = {'window_hours': SOON_HOURS, 'soon': 0, 'soon_not_yet': 0, 'soon_not_yet_no_attempt': 0,
           'soon_not_yet_keys': [], 'soon_not_yet_no_attempt_keys': []}
    for r in rows:
        k = str(r.get('kickoff_utc') or '')
        try:
            kick = dt.datetime.strptime(k, '%Y-%m-%dT%H:%M:%SZ')
        except Exception:  # noqa: BLE001
            continue
        if not (now <= kick <= edge):
            continue
        out['soon'] += 1
        if str(r.get('channel_state') or '') != 'not_yet':
            continue
        out['soon_not_yet'] += 1
        out['soon_not_yet_keys'].append(r.get('match_key'))
        if not r.get('read_attempted_at'):
            out['soon_not_yet_no_attempt'] += 1
            out['soon_not_yet_no_attempt_keys'].append(r.get('match_key'))
    out['soon_not_yet_keys'] = [k for k in out['soon_not_yet_keys'] if k]
    out['soon_not_yet_no_attempt_keys'] = [k for k in out['soon_not_yet_no_attempt_keys'] if k]
    return out


def apply_read_state(row, verdict):
    """The row's channel state, decided at the row rather than inherited from the file it was seeded with.

    A row that carries a channel is `announced`; a row whose page was read and named nothing is `not_listed` with
    the read time; a row with neither stays `not_yet`, which now means only that nobody has read it. A state that
    says something else (`carried_forward`, `family_only`, `named_not_in_registry`, `not_checked`) is somebody
    else's verdict and is never overwritten here.

    Returns the state this call wrote, or '' when it wrote none.
    """
    state = str(row.get('channel_state') or '').strip()
    # Pipeline parent 2026-12-11: a row a lane read says so, whether or not the read named a channel. "Nobody
    # looked" and "we looked and found none" are two different facts and the file has to tell them apart.
    if verdict and verdict.get('read_at_utc') and not row.get('read_attempted_at'):
        row['read_attempted_at'] = verdict['read_at_utc']
    # 2026-12-14 (parent 14:15 Cairo): a row that carries a channel cannot also say nobody named one. Measured on
    # match_channels.json: six rows carried `channel: تطبيق ثمانية` beside `channel_state: not_yet` with a note saying
    # the page named no channel - two facts contradicting each other on one row, and the screen reads the channel.
    # The value is real and its source is not always recorded, so the channel stays, the state says it was announced,
    # and an unrecorded source is written as `unknown` with the gap stated - never guessed, never a silent claim.
    if str(row.get('channel') or '').strip() and state in ('', 'not_yet'):
        row['channel_state'] = 'announced'
        if not row.get('channel_provenance'):
            # 2026-12-14 (parent 14:16 Cairo): `unknown` understates it. The channel on these rows comes from the
            # channel registry, not from a page read - what was never recorded is WHICH registry entry. The source is
            # named, the missing part is named, and the row stops saying nobody knows where the value came from.
            row['channel_provenance'] = {
                'source': 'channel_registry',
                'note': ('filled by channel_merge.apply_read_state; the specific registry entry was not recorded '
                         'before this fix')}
        return 'announced'
    if row.get('broadcasts'):
        if state in ('', 'not_yet', NOT_LISTED):
            row['channel_state'] = 'announced'
            return 'announced'
        return ''
    if verdict and state in ('', 'not_yet'):
        row['channel_state'] = NOT_LISTED
        row['read_at_utc'] = row.get('read_at_utc') or verdict['read_at_utc']
        row['channel_state_note_ar'] = NOT_LISTED_NOTE % verdict['read_at_utc']
        return NOT_LISTED
    return ''


def fill_singles_from_broadcasts(rows):
    """A channel the row carries in broadcasts is the row's primary value too, when that field is empty.

    Pipeline parent 2026-12-11: `build_broadcasts.py` fills `channel` and `commentator_ar` from the broadcasts
    it found, and it runs *before* this lane. A channel this merge adds from the centre, the early page read or
    telegram landed in `broadcasts[]` and never in the two fields the card reads: 61 rows in his list carried a
    channel inside `broadcasts` with `channel` null and `channel_state` `not_yet` - Crystal Palace-Manchester
    United and Real Madrid-Osasuna on 2026-12-13 among them, with beIN Sports 1 and 2 sitting in the row.

    A field that already holds a value is never touched: this fills what is empty, it does not choose between
    two values. `channel_kind` is filled the same way, from the same broadcast: `none` is the row saying it carries
    no channel, and a row that now carries one cannot keep saying that. The old value is kept in
    `channel_kind_previous`, the field this lane already uses for a kind it corrected.

    Returns the number of rows it filled.
    """
    filled = 0
    for r in rows:
        if not isinstance(r, dict):
            continue
        first = next((b for b in (r.get('broadcasts') or [])
                      if isinstance(b, dict) and str(b.get('channel') or '').strip()), None)
        if first is None:
            continue
        wrote = False
        if not str(r.get('channel') or '').strip():
            r['channel'] = first['channel']
            wrote = True
        if not str(r.get('commentator_ar') or '').strip() and str(first.get('commentator_ar') or '').strip():
            r['commentator_ar'] = first['commentator_ar']
            wrote = True
        kind = str(r.get('channel_kind') or '').strip()
        want = str(first.get('channel_kind') or '').strip()
        if want and kind in ('', 'none') and want != kind:
            r['channel_kind_previous'] = kind or None
            r['channel_kind'] = want
            wrote = True
        if wrote:
            filled += 1
    return filled


# 2026-12-17 (parent 17:03 EET): two facts the file was publishing wrong, measured on the served
# match_channels.json at 04:48:39Z and on a real build of this lane at 15:05:11Z:
#   * 339 rows carried a television channel in `channel` and nothing in `channel_ar`, the field the centre reads,
#     so the screen showed a fixture with no channel while the file named one.
#   * the live match ys:582739 (الرياض × الاتحاد) had `channel` = «تطبيق ثمانية» (kind app) while the same row's
#     broadcasts carried «Thmanyah 1» (kind tv, scope arabic): the primary picked the app, so the television
#     channel the row already knew never reached the card.
# The registry carries no sport field, so "a sports channel" is decided by name - parent 2026-12-17: «لو السجل مالوش
# تصنيف رياضي، استثنيهم بالاسم وقولّي». Only the general-entertainment channels seen on these rows are named here.
NOT_A_SPORTS_CHANNEL = {norm('MBC Action'), norm('إم بي سي أكشن')}

# A name that says it is an application is not a channel name, whatever the registry's `kind` says about it:
# «Thmanyah App منصة ثمانية» reaches the file as `discovered` and would have been written into `channel_ar` as if it
# were a television channel. Parent 2026-12-17: «(ج) نسخ `channel` في `channel_ar` ممنوع» - an app copied there is the
# same mistake, so the word itself is the test.
PLATFORM_WORDS = ('app', 'تطبيق', 'منصة')

# The kinds that mean "a television channel": the registry's and the row's own vocabulary, the same words the file
# publishes in `channel_kind`.
TELEVISION_KINDS = ('tv', 'both', 'terrestrial', 'discovered')

# The two names the file spells with the English and the Arabic glued together and the number on the wrong side.
# Parent 2026-12-17: «الرقم مكتوب صريح في الاسم، فمش تخمين» - so the mapping is written out, not inferred.
NAME_ALIAS = {
    norm('Dubai Sports 2 دبي الرياضية'): 'دبي الرياضية 2',
    norm('Dubai Sports دبي الرياضية 1'): 'دبي الرياضية 1',
}


def registry_kinds():
    """The registry's kind for every name it knows, folded the way the file folds a name."""
    out = {}
    for c in registry_channels():
        k = str(c.get('kind') or '').strip()
        if not k:
            continue
        for n in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if n:
                out.setdefault(norm(n), k)
    return out


def _name_candidates(name):
    """The spellings tried for one name, and never by substring.

    The file writes some names with a `|` separator, some with the number written as a word, some with a quality
    suffix, and one with «Sport» where the registry writes «SPORTS». Each is an exact spelling of the same name,
    so each is tried as itself: the name, the plural of «sport», and the name without a trailing HD/UHD/FHD/SD.
    """
    raw = str(name or '').strip()
    if not raw:
        return []
    first = NAME_ALIAS.get(norm(raw), raw)
    out = [first,
           re.sub(r'\bsport\b', 'sports', first, flags=re.I),
           re.sub(r'\s*\b(?:UHD|FHD|HD|SD)\b\s*$', '', first, flags=re.I)]
    return [x for x in out if x]


def looks_like_a_platform(name):
    """The name says it is an application rather than a channel."""
    folded = norm(name)
    return any(w in folded for w in PLATFORM_WORDS)


def registry_kind(name, kinds):
    """The registry's kind for a name as the file spells it, or '' when the registry does not resolve it."""
    for cand in _name_candidates(name):
        k = kinds.get(norm(cand))
        if k:
            return k
    return ''


def prefer_an_arabic_television_channel_over_an_app(rows, kinds):
    """A row whose primary is an app while it carries an Arabic television channel: the channel takes the field.

    Parent 2026-12-17: «قاعدة التطبيق + tv عربي → الأساسي التلفزيون، موافق، بشرط: تطبّق بس لما القناة التلفزيون تكون
    قناة رياضية حسب السجل». The registry has no sport field, so a channel that is not a sports channel is excluded
    by name (NOT_A_SPORTS_CHANNEL) and named in the print. The app is not lost: it stays in `broadcasts`, which is
    what the card reads for the platform line, and the value it held is kept in `channel_previous`.

    Returns the rows it moved.
    """
    moved = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        cur = str(r.get('channel') or '').strip()
        if not cur or registry_kind(cur, kinds) != 'app':
            continue
        pick = None
        for b in (r.get('broadcasts') or []):
            if not isinstance(b, dict):
                continue
            nm = str(b.get('channel') or '').strip()
            if not nm or str(b.get('channel_kind') or '').strip() != 'tv':
                continue
            if str(b.get('broadcast_scope') or '').strip() != 'arabic':
                continue
            if norm(nm) in NOT_A_SPORTS_CHANNEL:
                continue
            pick = b
            break
        if pick is None:
            continue
        r['channel_previous'] = cur
        r['channel'] = pick['channel']
        r['channel_kind_previous'] = r.get('channel_kind')
        r['channel_kind'] = 'tv'
        if str(pick.get('channel_id') or '').strip():
            r['channel_id'] = pick['channel_id']
        if not str(r.get('channel_ar') or '').strip():
            r['channel_ar'] = pick['channel']
        moved.append({'match_key': r.get('match_key'), 'was': cur, 'now': pick['channel']})
    return moved


def fill_channel_ar_from_a_television_channel(rows, kinds):
    """`channel_ar` is the field the centre reads; a television channel in `channel` belongs there too.

    Parent 2026-12-17: the 339 rows the registry calls `tv` take `channel_ar` from `channel`, and the apps do not -
    «الـ74 اللي kind: app ميتنسخش، الحالة channel_is_platform والشاشة تقول لسه معلنتش». So this fills a television
    channel and leaves an app alone: an empty `channel_ar` on an app row is the file saying the carrier is a
    platform, which is a state, not a gap.

    Returns the rows it filled.
    """
    filled = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        if str(r.get('channel_ar') or '').strip():
            continue
        cur = str(r.get('channel') or '').strip()
        if not cur:
            continue
        rk = registry_kind(cur, kinds)
        row_kind = str(r.get('channel_kind') or '').strip()
        if rk == 'app' or row_kind == 'app' or looks_like_a_platform(cur):
            continue
        if rk not in TELEVISION_KINDS and row_kind not in TELEVISION_KINDS:
            continue
        r['channel_ar'] = cur
        filled.append({'match_key': r.get('match_key'), 'channel': cur})
    return filled


def read_early_page_read(rows):
    """The channel the fixture's own page printed, read early - written into the file that carries channels.

    Pipeline parent 2026-12-11: the early page lane wrote its channel onto the centre and never into
    match_channels, so 60 rows carried a channel on the card while the file that carries channels said the
    fixture had none. One writer published half the fact. The read is a page read of the fixture itself, so it
    belongs in broadcasts[] like every other read - and it is skipped when the row already carries that exact
    channel, because one channel named twice is one channel, not two.
    """
    try:
        doc = json.load(open(EARLY_READS, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no early reads yet (%s)' % type(e).__name__}
    by_key = {r.get('match_key'): r for r in rows or []}
    # the card prints the registry's Arabic name for a channel it knows, so the row this writes carries that name
    # rather than the label the page happened to print: otherwise the same channel arrives twice, once as
    # «ستارزبلاي» from the centre and once as «StarzPlay» from here, and the primary line changes language.
    known = {}
    for c in registry_channels():
        for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if s:
                known.setdefault(_rid(s), c.get('channel_ar') or s)
    out, n, already, outside = {}, 0, 0, 0
    # The rows this lane looked at and found the channel already on. A skip because the value is there is a
    # confirmation, not silence: the rebuild below reads "no record from any lane" as "no channel", and a row
    # whose only source is this read lost its channel on the next build. Pipeline parent 2026-12-11: 59 rows.
    seen = set()
    for rec in doc.get('rows') or []:
        k = rec.get('match_key')
        ch = (rec.get('channel_ar') or '').strip()
        if not k or not ch or str(rec.get('channel_state') or '') != 'named':
            continue
        ch = known.get(_rid(ch), ch)
        row = by_key.get(k)
        if row is None:
            outside += 1          # a fixture this run does not carry: counted, never invented into a row
            continue
        if any(norm(b.get('channel')) == norm(ch) for b in row.get('broadcasts') or []):
            already += 1
            # A skip because the value is already on the row is a confirmation, and it leaves a record saying so:
            # the value it saw and the time it was read. Silence here published the row with no writer, and the
            # rebuild read the silence as "no channel" and emptied it (59 rows on 2026-12-11).
            out.setdefault(k, []).append({'platform': None, 'channel': ch, 'commentator': None,
                                          'already_carried': True,
                                          'read_at': str(rec.get('read_at_utc') or '').strip() or None})
            seen.add(k)
            continue
        out.setdefault(k, []).append({'platform': None, 'channel': ch, 'commentator': None})
        seen.add(k)
        n += 1
    return out, {'ok': True, 'generated_utc': doc.get('generated_utc'), 'rows': len(doc.get('rows') or []),
                 'records': n, 'already_carried': already, 'not_in_this_run': outside,
                 'seen_keys': sorted(seen)}


CENTRE = os.path.join(ROOT, 'match_center.json')
CARRIED = 'carried_forward'
CARRIED_SRC = 'centre_carried'      # the source name that writes a carried value back into the file
NO_READ_REASON = ('المركز يحمل هذه القناة من بناء أقدم ولا يحفظ وقت القراءة التي أنتجتها، '
                  'فلا يُدّعى لها وقت قراءة')


def read_centre_carried(rows):
    """A channel the centre carries from an earlier build, written into the file that carries channels.

    Pipeline parent 2026-12-11 02:05: two fixtures published a channel the centre had carried forward from a build
    whose source no longer names it, and match_channels carried no entry for either, so the two files disagreed
    about the same card. Deleting the channel would drop a fact the owner can see; leaving it centre-only keeps the
    disagreement. So the value is written here as what it is - `source: carried_forward` - with the read time of
    the read that produced it when the centre still holds one, and `read_at: null` beside the reason when it does
    not. It is never presented as a fresh read: a lane that states the same channel in this run wins the slot and
    the entry stops being carried.

    Every channel the centre publishes for such a row is written, not only the first: a row that prints two
    channels and backs one of them has moved the disagreement, not closed it.
    """
    try:
        doc = json.load(open(CENTRE, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no centre to read (%s)' % type(e).__name__}
    by_key = {}
    for r in rows or []:
        if r.get('match_key'):
            by_key.setdefault(('mk', r['match_key']), r)
        ident = match_identity.identity_of(r)
        if ident:
            # the identity both files compute, so a row whose match_key is spelled differently on the two sides
            # still takes the entry instead of being counted as a fixture this run does not carry
            by_key.setdefault(('id', ident), r)
    known = {}
    for c in registry_channels():
        for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if s:
                known.setdefault(_rid(s), c.get('channel_ar') or s)
    out, n, already, outside, no_read = {}, 0, 0, 0, 0
    seen = set()   # rows this lane looked at and found the value already carried: a confirmation, not silence
    for rec in doc.get('matches') or []:
        if str((rec.get('channel_provenance') or {}).get('source') or '') != CARRIED:
            continue
        names = []
        for name in [rec.get('channel_ar'), rec.get('channel_primary'), rec.get('channel_alt')] + \
                list(rec.get('channel_others') or []):
            name = (name or '').strip() if isinstance(name, str) else ''
            if name and norm(name) not in [norm(x) for x in names]:
                names.append(name)
        if not names:
            continue
        row = by_key.get(('mk', rec.get('match_key'))) or by_key.get(('id', match_identity.identity_of(rec)))
        if row is None:
            outside += len(names)   # a fixture this run does not carry: counted, never invented into a row
            continue
        # the read that produced the value, when the centre still holds one. The row's own read_at_utc is the
        # fixture page read, a different fact, so it is never used as the channel's read time.
        read_at = rec.get('channel_read_at_utc') or None
        reason = None
        if not read_at:
            no_read += 1
            reason = NO_READ_REASON
        for name in names:
            name = known.get(_rid(name), name)
            if any(norm(b.get('channel')) == norm(name) for b in row.get('broadcasts') or []):
                already += 1
                seen.add(row.get('match_key') or rec.get('match_key'))
                out.setdefault(row.get('match_key') or rec.get('match_key'), []).append(
                    {'platform': None, 'channel': name, 'commentator': None, 'source': CARRIED,
                     'already_carried': True, 'read_at': read_at})
                continue
            entry = {'platform': None, 'channel': name, 'commentator': None, 'source': CARRIED,
                     'read_at': read_at}
            if reason:
                entry['read_at_reason'] = reason
            out.setdefault(row.get('match_key') or rec.get('match_key'), []).append(entry)
            n += 1
    return out, {'ok': True, 'centre_updated_at': doc.get('updated_at'), 'records': n,
                 'already_carried': already, 'not_in_this_run': outside, 'no_read_time': no_read,
                 'seen_keys': sorted(x for x in seen if x)}


def read_filgoal(rows):
    """The channel the fixture's own match page printed, attributed to the lane that read it.

    Owner 2026-12-10 (parent 14:03): the filgoal lane sat on the `not_built` path, so the 163 fixtures whose
    page printed a channel contributed nothing while the health line said `reader not built yet`. The pages
    are read every half hour by fetch_filgoal_pages.py; this reads what that stored and fetches nothing.

    The window is the centre's, not a date computed here: a page for a fixture the centre carries is a row,
    and a page for a fixture it does not carry is counted `out_of_scope` with its own kickoff instead of being
    dropped - the same inversion channel_listing_layer.py makes, so the number shows zero rather than
    disappearing. On the store as published at 2026-12-10T11:40Z: 476 pages read, 163 with a channel, and 10
    of those inside the window (the rest are fixtures the centre has already dropped or has not reached).
    """
    try:
        with open(FILGOAL_PAGES, encoding='utf-8') as f:
            doc = json.load(f)
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no page store (%s)' % type(e).__name__}
    pages = doc.get('matches') or {}
    in_window = {r.get('match_key') for r in rows}
    out, outside = {}, []
    pages_read = with_channel = 0
    for mk, e in pages.items():
        if not isinstance(e, dict) or e.get('error'):
            continue
        pages_read += 1
        aux = e.get('aux') or {}
        ch = (aux.get('channel') or '').strip()
        if not ch:
            continue
        with_channel += 1
        if mk not in in_window:
            outside.append({'match_key': mk, 'channel': ch,
                            'kickoff_cairo': (e.get('matched_on') or {}).get('kickoff_cairo') or '',
                            'read_at_utc': e.get('read_at_utc') or ''})
            continue
        out.setdefault(mk, []).append({'platform': None, 'channel': ch,
                                       'commentator': (aux.get('commentator') or '').strip() or None,
                                       'lane': 'filgoal:aux.channel'})
    outside.sort(key=lambda x: x.get('kickoff_cairo') or '')
    health = {'ok': True, 'lane': 'filgoal:aux.channel', 'store_read_at': doc.get('generated_at'),
              'pages_read': pages_read, 'pages_with_channel': with_channel,
              'rows_contributed': sum(len(v) for v in out.values()), 'matches_contributed': len(out),
              'out_of_scope': len(outside),
              'out_of_scope_newest': (outside[-1]['kickoff_cairo'] if outside else None),
              'out_of_scope_sample': outside[-5:]}
    return out, health


ELGOAL = os.path.join(ROOT, 'pipeline', 'elgoal_weekly.json')
# Egypt is UTC+2 in December (DST ended at the end of October). The weekly table prints Cairo time and the
# centre carries UTC, so the two are compared on the same clock rather than on a date alone: two meetings of
# the same clubs on different days must not swap rows.
CAIRO_OFFSET_HOURS = 2


def row_side(row, side):
    """A fixture's team name as this lane's rows carry it: match_channels holds `home`/`away`, the centre
    holds `home_ar`/`away_ar`, and a reader that reads only one shape matches nothing."""
    return (row.get('%s_ar' % side) or row.get(side) or '')


def cairo_stamp(kickoff_utc):
    """`YYYY-MM-DD HH:MM` in Cairo for a UTC kickoff, the shape the weekly table prints."""
    try:
        d = dt.datetime.strptime(str(kickoff_utc)[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return ''
    return (d + dt.timedelta(hours=CAIRO_OFFSET_HOURS)).strftime('%Y-%m-%d %H:%M')


def read_elgoal(rows):
    """The weekly table elgoal publishes, matched on the fixture and the kickoff, not on a date alone.

    Owner 2026-12-10 (parent 15:00): the reader existed and wrote 112 rows, and no workflow called it, so the
    lane printed `not_built` while the table sat there. 0013's fetcher (0006) brings the table in; this reads
    it. Measured on the table published 2026-12-09T22:16Z against the 797 rows the centre carries: 112 rows,
    17 with a channel, and 5 of those land on a fixture the centre has - the other 12 are fixtures it does not
    carry, counted `out_of_scope` with their date rather than dropped.
    """
    try:
        with open(ELGOAL, encoding='utf-8') as f:
            doc = json.load(f)
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no weekly table (%s)' % type(e).__name__}
    table = doc.get('rows') or []
    by_pairs, numbered = {}, []
    for i, r in enumerate(table):
        ch = (r.get('channel_ar') or '').strip()
        if not ch:
            continue
        by_pairs.setdefault((norm(r.get('home_ar')), norm(r.get('away_ar'))), []).append(i)
        numbered.append(i)
    out, outside, used = {}, [], set()
    for row in rows:
        cands = by_pairs.get((norm(row_side(row, 'home')), norm(row_side(row, 'away'))))
        if not cands:
            continue
        stamp = cairo_stamp(row.get('kickoff_utc'))
        pick = next((i for i in cands
                     if '%s %s' % (table[i].get('date'), (table[i].get('cairo_time') or '')[:5]) == stamp), None)
        if pick is None:
            # the same two clubs are in the table on another day or at another time: that is not this fixture
            continue
        used.add(pick)
        out.setdefault(row['match_key'], []).append({
            'platform': None, 'channel': (table[pick].get('channel_ar') or '').strip(),
            'commentator': (table[pick].get('commentator_ar') or '').strip() or None,
            'lane': 'elgoal:weekly'})
    # every channel row in the table that did not land, with its own date: a row the centre does not carry is
    # counted, not dropped, so the number reads zero instead of disappearing.
    for i in numbered:
        if i in used:
            continue
        r = table[i]
        outside.append({'table_row': {'date': r.get('date'), 'time': r.get('cairo_time'),
                                      'home_ar': r.get('home_ar'), 'away_ar': r.get('away_ar')},
                        'channel': (r.get('channel_ar') or '').strip(),
                        'kickoff_cairo': '%s %s' % (r.get('date'), (r.get('cairo_time') or '')[:5])})
    outside.sort(key=lambda x: x.get('kickoff_cairo') or '')
    health = {'ok': True, 'lane': 'elgoal:weekly', 'table_read_at': doc.get('read_at_utc'),
              'rows_in_table': len(table), 'rows_with_channel': sum(len(v) for v in by_pairs.values()),
              'rows_contributed': sum(len(v) for v in out.values()), 'matches_contributed': len(out),
              'out_of_scope': len(outside),
              'out_of_scope_newest': (outside[-1]['kickoff_cairo'] if outside else None),
              'out_of_scope_sample': outside[-5:]}
    return out, health


def read_not_implemented(name):
    # `ok: False` is the answer to "we tried and it failed". A source with no reader has not failed - nothing was
    # tried. 2026-12-10: elgoal, filgoal and live-feed sit on this path and printed `fail` on every run since the
    # line was written, so the health line was red for a reason no run could clear and nobody could act on. The
    # state is `not_built`, printed as its own word, and `ok` stays False so a reader that asks "did this source
    # work" still gets the honest no - only the reason changed.
    return {}, {'ok': False, 'not_built': True, 'error': 'reader not built yet (needs its page shape)'}


# ------------------------------------------------------------------ merge
def platform_names():
    """channel_id -> the alias table's platform labels for it (a channel can sit on several platforms).

    Keyed by the id exactly as written. Ids are compared as strings, never through norm(): norm() folds
    punctuation away, so norm('thmanyah-app') and norm('thmanyahapp') are one key - the tv channel and the app
    channel of the same network - and one channel's platform labels would answer for the other (owner 2026-12-09).
    Names are the only thing normalised here.
    """
    out = {}
    try:
        for a in json.load(open(ALIAS, encoding='utf-8'))['aliases']:
            if a.get('status') not in ('platform', None) and a.get('channel_kind') != 'app':
                continue
            cid = a.get('platform_id') or a.get('channel_id')
            if cid and a.get('app_name'):
                out.setdefault(cid, []).append(a['app_name'])
    except Exception:  # noqa: BLE001
        pass
    return out


# Pipeline parent 2026-12-10 (0234): names the file's own table cannot spell, added here rather than in the data
# file so the table has one author (this lane) and a published file is never hand-edited. Measured on the live file
# at 11:41:55Z: 66 of 310 broadcast records carry no platform, on 17 channel names. «الكأس 1..9» (30 records) and
# «On Sport Max / Plus / ON Sport / أون سبورت» (18) are one platform each with numbered or suffixed channels, and
# the token below is what names them.
PLATFORM_ALIASES_ADDED = {
    'On Sport': ['on sport', 'أون سبورت', 'on sport max', 'on sport plus'],
    'الكأس': ['الكأس', 'alkass', 'al kass'],
    # Owner 2026-12-10 (parent): the spellings he uses himself. «star player» and «stars player hd» are Starz Play,
    # «stc tv» is STC, «شاشا» is Shasha - one platform written two ways, so one label on the card.
    'Starz Play': ['star player', 'stars player hd', 'starzplay', 'ستارز بلاي'],
    'STC': ['stc', 'stc tv', 'اس تي سي', 'إس تي سي'],
    'Shasha': ['shasha', 'شاشا'],
    # And «شاهد» is a platform of its own, never MBC's. Owner 2026-12-10: شاهد is the online route and MBC is the
    # satellite route, so a row that says شاهد is telling him where to watch, and folding it into MBC would send him
    # to a satellite he does not have. Listed here so the table can name it: a table that cannot spell a platform
    # leaves the next person to fold it into its network by hand.
    'شاهد': ['شاهد', 'shahid'],
}


# One platform, one label. «stc tv» and «STC» are the same platform spelled twice, and so are «شاشا» and «Shasha»
# (owner 2026-12-10), so a label a source wrote its own way is printed as the platform's own name. «شاهد» is
# deliberately absent: it is a different platform, not another spelling of MBC.
PLATFORM_LABEL_CANON = {'stc tv': 'STC', 'شاشا': 'Shasha'}
_LABEL_UNIFIED = {'count': 0}


def canon_platform(label):
    """The label the card prints, when the sources write one platform more than one way."""
    if not label:
        return label
    key = str(label).strip()
    canon = PLATFORM_LABEL_CANON.get(key) or PLATFORM_LABEL_CANON.get(key.lower())
    if canon and canon != key:
        _LABEL_UNIFIED['count'] += 1
        return canon
    return label


def platform_label_unified():
    """How many labels this run rewrote, so the unification is a number and not a claim."""
    return _LABEL_UNIFIED['count']


def platform_table(doc):
    """(index, exact) for the file's own table with this lane's additions merged in. One table, two readers."""
    import build_broadcasts as bb  # noqa: PLC0415  (same directory, one copy of the matcher)
    aliases = dict((doc or {}).get('platform_aliases') or {})
    for platform, names in PLATFORM_ALIASES_ADDED.items():
        have = [str(n) for n in (aliases.get(platform) or [])]
        aliases[platform] = have + [n for n in names if n not in have]
    exact = (doc or {}).get('platform_aliases_exact') or {}
    return bb.build_platform_index(aliases, exact), exact


def platform_from_table(channel, idx, exact):
    """(platform, how) from the file's own table: the name as written, then without a trailing number.

    Pipeline parent 2026-12-10 (0234): «ثمانية 1» and «ثمانية 2» (13 records) are the Thmanyah network's own
    channels. «ثمانية» sits in platform_aliases_exact precisely so the bare token cannot claim a sibling, which is
    why the name as written matches nothing - so the trailing number is dropped and what remains is compared as a
    whole name through the same table. The number is only ever dropped to reach a platform the remaining name
    matches on its own; it never widens a token match, so no sibling can be claimed by another.
    """
    import build_broadcasts as bb  # noqa: PLC0415  (same directory, one copy of the matcher)
    got = bb.platform_of(channel, idx, exact)
    if got:
        return got, 'exact'
    name = str(channel or '').strip()
    stripped = re.sub(r'\s+\d{1,2}$', '', name)
    if stripped and stripped != name:
        got = bb.platform_of(stripped, idx, exact)
        if got:
            return got, 'suffix'
    return None, None


def platform_alias_fill(doc, rows):
    """Fill a broadcast's platform from the file's own platform_aliases, with build_broadcasts' matcher.

    build_broadcasts.py names a platform from platform_aliases (a name-token index) and writes
    it on the broadcast. channel_merge.py then rebuilds broadcasts[] from pairs[], which carry no platform, and
    its own fill read channel_alias_ar.json by channel_id instead - a different table, keyed by an id a merged row
    need not be listed under. So the rebuild dropped 28 platforms the build had already named. One table, one
    matcher: both steps now read the same index through the same function.

    Every value written here is marked (`platform_from_alias`), because the channel-name rejection below cannot
    tell a table answer from a source repeating the channel's own name - and MBC and TIME Sport are both, so the
    rejection was emptying a value this function had just filled.
    """
    try:
        import build_broadcasts as bb  # noqa: PLC0415  (same directory, one copy of the matcher)
    except Exception:  # noqa: BLE001
        return 0
    idx, exact = platform_table(doc)
    filled = 0
    for r in rows:
        for b in r.get('broadcasts') or []:
            if b.get('platform') or not b.get('channel'):
                continue
            got, how = platform_from_table(b['channel'], idx, exact)
            if got:
                b['platform'] = got
                b['platform_from_alias'] = how
                filled += 1
    return filled


def fill_platforms(rows, doc, plats, prev_by_name):
    """The three platform fill rules, in order, on whatever rows it is given. Returns (filled, alias_filled).

    2026-12-11 (parent): these rules ran on `rows` - the visible rows - while the file publishes
    `file_rows = rows + hidden_rows`. Measured on the served file: five hidden rows carried no platform
    («المغربية الرياضية» twice, «Thmanyah منصة ثمانية» twice, «Thmanyah 2») while visible rows naming the same
    channel carried one, and 245 of the 1051 published rows were visited by no pass at all. A pass that only
    fills may run on every row in the published file - it writes a value where none exists and merges, deletes
    and rewrites nothing - so main() hands it every row.

    The order is the one that was in main(): the published row for the same channel name, then platform_names()
    by id and by name, then the file's own platform_aliases table through build_broadcasts' matcher. `filled`
    counts the last two, as the line it prints always has; a carry from the same channel name is not counted.
    """
    filled = 0
    for r in rows:
        for b in r.get('broadcasts') or []:
            if not b.get('platform'):
                got = (prev_by_name.get((r['match_key'], norm(b.get('channel'))))
                       or prev_by_name.get((None, norm(b.get('channel')))))
                if got:
                    b['platform'] = got
    for r in rows:
        for b in r.get('broadcasts') or []:
            if not b.get('platform'):
                got = pick_platform(b.get('channel_id'), b.get('channel'), plats)
                if got:
                    b['platform'] = got
                    filled += 1
    alias_filled = platform_alias_fill(doc, rows)
    return filled, alias_filled


def mark_reads_with_no_zone(rows):
    """Say on a read that names no zone why it names none. Returns how many reads took a reason.

    Pipeline parent 2026-12-11: the centre could admit "the listing names no zone" and this file could not, so the
    same fixture passed in one file and failed the provenance guard in the other - `check_row_provenance.py` reads
    both. A file that cannot express an admission will always fail a guard that accepts one. The reason comes from
    kickoff_policy, the one place that writes it, and an existing reason is never overwritten.
    """
    taken = 0
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        srcs = row.get('kickoff_sources')
        if not isinstance(srcs, list):
            continue
        for src in srcs:
            if not isinstance(src, dict) or str(src.get('zone_absent_reason') or '').strip():
                continue
            before = src.get('zone_absent_reason')
            kickoff_policy.mark_zone_absent(src)
            if src.get('zone_absent_reason') != before:
                taken += 1
    return taken


def platform_unmapped(rows):
    """The channel names nothing in the table can name, with how many records each carries.

    Pipeline parent 2026-12-10 (0234): three names are on the live file and no alias or table entry covers them -
    «الوطنية (بث أرضي)», «القناة الأرضية الجزائرية», «الجزائرية السادسة». They are recorded and counted, never
    guessed: a platform invented for them would be a value on the card with nothing behind it.
    """
    out = {}
    for r in rows:
        for b in r.get('broadcasts') or []:
            if b.get('platform') or not b.get('channel'):
                continue
            name = str(b['channel']).strip()
            out[name] = out.get(name, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def pick_platform(cid, channel, plats):
    """The label the alias table gives this channel: its own name when it has one, else the shortest."""
    names = plats.get(cid or '', [])
    if not names:
        return None
    same = [n for n in names if norm(n) == norm(channel)]
    return (same or sorted(names, key=lambda n: (len(n), n)))[0]



# The fields a rewrite carries forward from the previous published row when this build has none of its own. The
# id's provenance belongs here with the id: the key is the row's channel_id, so a row whose id did not change
# finds its own previous values and keeps them, and a row whose id did change finds nothing under the new key -
# the merge's own fresh source wins. Without these two, five «تطبيق ثمانية» rows lost the record of how their id
# was decided while the id itself stayed thmanyahapp (owner 2026-12-09).
def is_arabic(v):
    """True when the name is written in Arabic letters: the card renders Arabic, so this is what it can draw."""
    return any('\u0600' <= c <= '\u06ff' for c in (v or ''))


CARRY_FIELDS = ('platform', 'channel_kind', 'broadcast_scope', 'region',
                'channel_id_source', 'channel_id_previous', 'channel_kind_previous', 'channel_number',
                'channel_en')


def row_key(match_key, row):
    """The identity a carried field is filed under: the match and the row's channel id, never its display name.

    The id is compared as the string it is. norm() folds punctuation away, so norm('thmanyah-app') and
    norm('thmanyahapp') are one key - the tv channel and the app channel of one network - and one row's carried
    fields would be filed under the other's key. Only the name fallback is normalised, because two spellings of
    one channel must still be one row (owner 2026-12-09).
    """
    cid = (row.get('channel_id') or '').strip()
    return (match_key, ('id', cid)) if cid else (match_key, ('name', norm(row.get('channel'))))


def carried_fields(row):
    """The previous row's fields worth carrying forward, and nothing empty."""
    return {k: row.get(k) for k in CARRY_FIELDS if row.get(k) not in (None, '')}


# ------------------------------------------------------------------ commentator state
# Pipeline parent 2026-12-11: `2026-12-11|19:45|ys:8577|ys:2530` carried a commentator from the tvguide pair and no
# `commentator_state` at all - the file published a name and hid whether anyone had confirmed it. The field is
# row-level, and this file derives no row-level state: a row inherits whatever the seed row carried and nothing
# computes it here. CARRY_FIELDS is not where this belongs (every key in it is a field of one broadcast, and
# carried_fields() is only ever called on a broadcast), so the state gets its own writer instead of a carry.
COMMENTATOR_STATES = ('announced', 'not_listed', 'not_announced_yet', 'unknown')
COMMENTATOR_READ_NO_NAME = 'not_announced_yet'


def commentator_witness(row):
    """The source that named this row's commentator, or '' when nothing on the row says where the name came from.

    The name travels on the row, on the broadcast and on the pair, and only the pair records where it was read
    (`source_label`, and `sources` with their read times). A name with no witness is one nobody can re-check, so
    it is not a confirmation: the row says `unknown` rather than `announced`.
    """
    top = str(row.get('commentator_ar_source') or '').strip()
    if top:
        return top
    for b in row.get('broadcasts') or []:
        if not_a_placeholder(b.get('commentator_ar')):
            w = str(b.get('commentator_ar_source') or b.get('source_label') or '').strip()
            if w:
                return w
    for p in row.get('pairs') or []:
        if not_a_placeholder(p.get('commentator')):
            w = str(p.get('source_label') or '').strip()
            if not w:
                w = ' '.join(str(x) for x in (p.get('sources') or []) if str(x).strip()).strip()
            if w:
                return w
    return ''


def commentator_state_of(row, read_at=None, read=None):
    """The state this row's own evidence supports.

    A name with a recorded source is `announced`. A page whose commentator box was read and named nobody is
    `not_announced_yet` - the page has not been told yet, which is not the same as "we asked and there is none".
    A list that was read and printed nobody is `not_listed`. A page whose box this lane could not read, and a
    fixture nobody recorded a read for, are `unknown`: the honest word for "nobody looked".
    """
    if not_a_placeholder(row.get('commentator_ar')):
        return 'announced' if commentator_witness(row) else 'unknown'
    if read:
        # the fixture's own page was read, so the box has an answer this row can point at
        if read.get('state') == COMMENTATOR_READ_NO_NAME:
            return COMMENTATOR_READ_NO_NAME
        if read.get('state') == 'read_no_commentator_box':
            return 'unknown'
        # `named` with no name on the row: the page named someone this row does not carry. That is a defect in the
        # name, not in the state, and it is counted rather than turned into a state that hides it.
    if row.get('commentators') or row.get('pairs'):
        return 'not_listed'
    if read_at:
        return COMMENTATOR_READ_NO_NAME
    return 'unknown'


def write_commentator_from_the_page(rows, commentator_reads=None):
    """A name the fixture's own page printed, with the read that printed it, becomes the row's commentator.

    Pipeline parent 2026-12-11: `2026-12-11|19:30|ys:9790|ys:10189` had its page read, the page named
    نور الدين آيت علي, and the row published no commentator - the read was recorded and the name stayed in the
    store. A name with a page, a time and a source behind it is a read, not an invention: the row takes the name
    and the witness together, so a later build can re-check it. A name with no witness is still refused.
    """
    commentator_reads = commentator_reads or {}
    took = []
    for r in rows:
        if not isinstance(r, dict) or not_a_placeholder(r.get('commentator_ar')):
            continue
        box = commentator_reads.get(r.get('match_key')) or {}
        name = not_a_placeholder(box.get('commentator_ar'))
        if box.get('state') != 'named' or not name:
            continue
        r['commentator_ar'] = name
        r['commentator_ar_source'] = 'ysscores.com — صفحة المباراة (قراية %s)' % box.get('read_at_utc')
        r['commentator_read_at_utc'] = box.get('read_at_utc')
        took.append({'match_key': r.get('match_key'), 'commentator_ar': name,
                     'read_at_utc': box.get('read_at_utc')})
    return took


def fmt_states(counts):
    """`absent=735 announced=248 ...` - one line a reader can diff between two builds."""
    return ' '.join('%s=%d' % (k, counts[k]) for k in sorted(counts))


def write_commentator_state(rows, reads=None, commentator_reads=None):
    """Give every row a state, and never one its own evidence contradicts.

    `announced` is not inheritable (the centre's 2026-12-10 rule): a row with no name never keeps the word, however
    many earlier builds wrote it. The other states are: a build that says nothing about a fixture does not undo a
    read an earlier build recorded, so a carried `not_listed` / `not_announced_yet` / `unknown` survives this run's
    silence while a carried `announced` does not.
    """
    reads = reads or {}
    commentator_reads = commentator_reads or {}
    before, after, changed, refused, named_not_carried, took_the_box = {}, {}, [], 0, 0, 0
    for r in rows:
        if not isinstance(r, dict):
            continue
        carried = str(r.get('commentator_state') or '').strip()
        read = reads.get(r.get('match_key')) or {}
        box = commentator_reads.get(r.get('match_key')) or {}
        if box.get('state') == 'named' and not not_a_placeholder(r.get('commentator_ar')):
            named_not_carried += 1
        read_at = str(r.get('read_attempted_at') or read.get('read_at_utc')
                      or box.get('read_at_utc') or '').strip()
        state = commentator_state_of(r, read_at, box)
        if (box.get('state') == COMMENTATOR_READ_NO_NAME and state == COMMENTATOR_READ_NO_NAME) or \
                (box.get('state') == 'read_no_commentator_box' and state == 'unknown'):
            took_the_box += 1
        # 2026-12-19 (parent 06:23): `source_page_has_no_field` was not in this list, so the lane derived `unknown`
        # over a precise carried word and the row's state changed back to the vague one on every rebuild. Measured on
        # run 608's own log at 04:16:39Z: "before absent=38 announced=455 ... source_page_has_no_field=9 ...
        # after announced=451 ... unknown=688" - nine rows carried the word and none came out with it, which is why
        # the run then found nothing to publish. A precise word is not traded for a vague one.
        if state == 'unknown' and carried in ('not_listed', COMMENTATOR_READ_NO_NAME, 'unknown',
                                              'not_published_yet', 'source_page_has_no_field'):
            state = carried
        # Owner 2026-12-17 (parent 06:47 EET): a name on the row is the witness, and a precise state is not traded
        # for a vague one. Measured on the 04:42Z build of match_channels.json: 6 rows went `announced` -> `unknown`
        # with `commentator_ar` present and unchanged, and 13 went `not_published_yet` -> `unknown` - a claim of
        # ignorance where the file already said "we have not published it yet". A name that disappears or changes
        # still takes its state with it, and `announced` is still not inherited by a row with no name.
        if state == 'unknown' and carried == 'announced' and not_a_placeholder(r.get('commentator_ar')):
            state = 'announced'
        # a name on the row is the witness (the centre's 2026-12-10 rule), so no word that says nobody may sit beside
        # one. Added 2026-12-19 with the carry above: the carry keeps `source_page_has_no_field`, and a row that also
        # carries a name would otherwise come out saying the page has no field while printing a commentator.
        if not_a_placeholder(r.get('commentator_ar')) and state in ('source_page_has_no_field',
                                                                    'not_published_yet',
                                                                    'not_announced_yet'):
            state = 'announced'
        if carried == 'announced' and not not_a_placeholder(r.get('commentator_ar')):
            refused += 1
        before[carried or 'absent'] = before.get(carried or 'absent', 0) + 1
        after[state] = after.get(state, 0) + 1
        if carried != state:
            changed.append({'match_key': r.get('match_key'), 'from': carried or None, 'to': state})
        r['commentator_state'] = state
    return {'before': before, 'after': after, 'changed': changed, 'refused_announced': refused,
            'named_not_carried': named_not_carried, 'took_the_box': took_the_box}


def merge_match(recs_by_source, ids):
    """(platform, channel_id) -> one row. Presence beats absence; two real values are both kept."""
    keyed = {}
    by_cid = {}
    # A carried value is this file's own earlier value coming back, so a lane that states the same channel in this
    # run owns the slot: the carried copy is dropped rather than published beside it as a second broadcaster.
    stated = {norm(rec.get('channel')) for src, recs in recs_by_source.items() if src != CARRIED_SRC
              for rec in recs if rec.get('channel')}
    for src, recs in recs_by_source.items():
        for rec in recs:
            ch, com = rec.get('channel'), rec.get('commentator')
            if rec.get('source') == CARRIED and norm(ch) in stated:
                continue
            cid = ids.get(norm(ch)) if ch else None
            plat = rec.get('platform')
            k = (norm(plat) or None, cid or norm(ch) or '')
            if not k[1]:
                continue
            if plat is None and cid in by_cid:
                # the app's layer carries no platform: it belongs to the slot that channel already has,
                # otherwise the same channel lands on the card twice.
                k = by_cid[cid]
            elif plat is not None and cid:
                by_cid.setdefault(cid, k)
            slot = keyed.setdefault(k, {'platform': plat, 'channel': None, 'channel_id': cid,
                                        'com': [], 'ch': [], 'auth': [],
                                        'channel_kind': None, 'broadcast_scope': None, 'region': None,
                                        'channel_number': None, 'carried': {}})
            for _k3 in ('channel_kind', 'broadcast_scope', 'region'):
                if not slot[_k3] and rec.get(_k3):
                    slot[_k3] = rec.get(_k3)
            if slot['channel_number'] is None and rec.get('channel_number') is not None:
                slot['channel_number'] = rec.get('channel_number')
            if rec.get('authoritative'):
                slot['auth'].append(src)
            if ch:
                slot['ch'].append((src, ch))
                if rec.get('source') == CARRIED:
                    # the entry says which read produced it, and says nothing when the read time was never kept
                    slot['carried'].setdefault(norm(ch), {'read_at': rec.get('read_at'),
                                                          'reason': rec.get('read_at_reason')})
            if com:
                slot['com'].append((src, com))
    out = []
    for (_plat, _cid), slot in keyed.items():
        ch_vals = {}
        for src, ch in slot['ch']:
            ch_vals.setdefault(norm(ch), []).append((src, ch))
        com_vals = {}
        for src, com in slot['com']:
            com_vals.setdefault(norm(com), []).append((src, com))
        def arabic(v):
            return any('\u0600' <= c <= '\u06ff' for c in v)
        auth = set(slot['auth'])
        def pick(vals, shortest=False):
            # owner 2026-12-07, in his words: yalla shoot (ysscores) is the primary source, telegram
            # covers the long tables it does not cover, and the app's own feed decides a disputed row.
            # The highest-priority source that carries a value gives the served one; the rest are kept
            # as variants, so a source that disagrees never strips the winner's value.
            flat = sum(vals.values(), [])
            if not flat:
                return None
            best = max(PRIORITY.get(src, 0) for src, _ in flat)
            top = [v for src, v in flat if PRIORITY.get(src, 0) == best]
            cnt = {}
            for v in top:
                cnt[v] = cnt.get(v, 0) + 1
            # deterministic: most sources, then longest, then lexicographic. A set() here made two runs
            # of the same inputs write different channel names.
            if shortest:
                # a channel: the plain label beats a combined one ("StarzPlay" over "stc tv / StarzPlay"),
                # which would repeat a platform that already has its own row on the card.
                return sorted(cnt, key=lambda v: (-cnt[v], len(v), v))[0]
            return sorted(cnt, key=lambda v: (-cnt[v], -len(v), v))[0]
        # a channel name reaches the card, so a value the alias table cannot resolve as an Arabic channel
        # name never wins it - the app layer carries some Latin labels ("beIN SPORTS 1", "stc tv / StarzPlay")
        # and those must not replace the Arabic name the card renders.
        def tier(pred):
            return {k2: v2 for k2, v2 in ch_vals.items() if all(pred(v3) for _, v3 in v2)}
        # A name the alias table knows in Arabic wins; then any Arabic name; then a Latin label the alias
        # table knows; a combined label like "stc tv / StarzPlay" is none of those and never wins a slot
        # that has a better one.
        known_ch = (tier(lambda v3: arabic(v3) and norm(v3) in ids) or tier(arabic)
                    or tier(lambda v3: norm(v3) in ids))
        cand = [v for _, v in sum(ch_vals.values(), [])]
        channel = pick(known_ch, True) or pick(ch_vals, True) or (
            next((v for v in cand if arabic(v)), max(ch_vals.values(), key=len)[0][1]) if cand else None)
        # Pipeline parent 2026-12-11: the Arabic name is what the card renders, so it holds the slot and the Latin
        # spelling is stored beside it in `channel_en` rather than replacing it on the next build. The card falls
        # back to `channel_en` only when the row has no Arabic name at all.
        latin = tier(lambda v3: not arabic(v3) and norm(v3) in ids) or tier(lambda v3: not arabic(v3))
        channel_en = (pick(latin, True) if (channel and arabic(channel) and latin) else None)
        com = pick(com_vals) or (max(com_vals.values(), key=len)[0][1] if com_vals else None)
        # an echo of our own published value is not a second source agreeing, so it never confirms - and a carried
        # value is this file's own earlier value coming back, so it cannot confirm anything either.
        agreeing = [x for x in slot['ch'] + slot['com'] if x[0] not in auth and x[0] != CARRIED_SRC]
        other_com = {v for src, v in sum(com_vals.values(), []) if v != com}
        row = {
            'platform': canon_platform(slot['platform']),
            'channel': channel,
            'channel_en': channel_en,
            'channel_id': slot['channel_id'],
            'commentator_ar': com,
            'channel_kind': slot.get('channel_kind'),
            'broadcast_scope': slot.get('broadcast_scope'),
            'region': slot.get('region'),
            'state': 'disputed' if other_com else (
                'confirmed' if len(agreeing) > 1 else 'single'),
        }
        if other_com:
            row['commentator_variants'] = sorted({com} | other_com)
        held = slot['carried'].get(norm(channel)) if channel else None
        if held is not None:
            # the channel is published because the centre carried it, not because anything read it this run
            row['source'] = CARRIED
            row['read_at'] = held.get('read_at')
            if not held.get('read_at'):
                row['read_at_reason'] = held.get('reason') or NO_READ_REASON
        if slot.get('channel_number') is not None:
            # Pipeline parent 2026-12-11: the number is the source's and the id is the registry's. When the
            # registry carries no such numbered channel the row keeps the name and the platform it was given,
            # keeps the number that was written, and says why it claims no id - it never drops back to a row
            # with no channel, and it never borrows a sibling's id to look complete.
            row['channel_number'] = slot['channel_number']
            if not row['channel_id']:
                row['channel_id_state'] = ('الرقم مذكور في المصدر ولا تقابله قناة في دفتر القنوات، '
                                           'فالاسم والمنصة يبقيان ولا يُدّعى رقم محلول')
        row['_attr'] = {'channel': slot['ch'], 'commentator': slot['com'],
                        'sources': sorted({s for s, _ in slot['ch'] + slot['com']})}
        out.append(row)
    return out


# Owner 2026-12-07: the previous invariant counted platform nulls and refused any growth over a baseline
# recorded by an earlier run. That punished the lane for adding a channel it could not place yet, and because
# the baseline was a number stored in an older commit it went stale: six rows were added without a platform,
# and from then on every run was refused while the served file stopped updating. The property that matters is
# not how many rows are incomplete, it is that no platform value the file already carries is lost. So the check
# is on the value count, with the arithmetic asserted rather than compared against history.
# 2026-12-10: it was still compared against history. PLATFORM_VALUE_FLOOR = 216 was a number frozen in code while
# the published file carried 201 under platform_counts(), so no run could satisfy it: channel_merge refused every
# cycle, the step failed before its commit, and the served file kept moving only because two other readers rewrite
# it. The floor is now measured on the file this run replaces, the way build_match_table compares non-null values
# before and after. platform_losses() stays the check that decides; the count only catches a drop the per-row view
# cannot name.
# 2026-12-11 (parent): a terrestrial channel sits on no platform by definition, so it can never contribute a
# value to a floor and it must not be able to hold one above what the file can carry. The floor counts the rows
# that should carry a platform; the count it is compared against is made the same way, so the two numbers mean
# one thing. platform_counts() is untouched: the numbers the log publishes are the whole file's.
# Owner 2026-12-16 20:09 (parent): the floor must exclude exactly the kinds the writer treats as carrying no
# platform. It excluded `terrestrial` only, while PLATFORM_KINDS_WITHOUT_ONE (below) clears `platform` on `tv` rows
# too, so 13 tv values were counted on the previous file and gone from the output by rule: floor 76 against 63,
# refused every cycle since 09:39Z. The two lists are one list now; a value that really disappears on a row that
# may carry one still reaches `blocking` and still refuses.
FLOOR_KINDS_WITHOUT_ONE = ('tv', 'terrestrial')


def kickoff_date(match_key):
    """The date a match_key starts with, or None when it does not carry one."""
    try:
        return dt.date.fromisoformat(str(match_key)[:10])
    except (TypeError, ValueError):
        return None


_IDENTITY_BY_NAME = {}


# The four platforms the owner named, with the identity he gave them. Anything else is slugged from its own
# `platform=` string: stable, but a new platform reads as `platform:<slug>` until someone adds it here.
PLATFORM_IDENTITY_SLUGS = {
    'starz play': 'starzplay', 'starzplay': 'starzplay', 'ستارزبلاي': 'starzplay',
    'stc tv': 'stc-tv', 'stc': 'stc-tv', 'إس تي سي تي في': 'stc-tv',
    'shasha': 'shasha', 'شاشا': 'shasha', 'تطبيق شاشا': 'shasha',
    'shahid': 'shahid', 'شاهد': 'shahid', 'mbc شاهد': 'shahid',
}


# A row whose own name says it is a platform must carry the platform string that gives it an identity. Without one
# there is nothing stable to count it by, so it is refused rather than silently dropped (owner 2026-12-19 10:45).
PLATFORM_NAME_MARKERS = ('تطبيق', 'منصة')
# `unknown` is a placeholder the sources write when they do not know the platform. It is not a platform, so it mints
# no identity: `platform:unknown` reached `channel_id` on four rows and turned two registry tests red (2026-12-19).
PLATFORM_PLACEHOLDERS = {'unknown', 'none', 'null', 'n/a', '-', '?'}


def looks_like_a_platform_name(name):
    """True when the channel's own name says it is a platform, so a missing `platform=` is a missing identity."""
    s = str(name or '').strip().lower()
    return bool(s) and any(m in s for m in PLATFORM_NAME_MARKERS)


def platform_identity(platform):
    """The stable identity of a platform row: `platform:<slug>`, from the row's own `platform=`, never from its name.

    2026-12-19 (parent 10:45 EET): three rows carrying «تطبيق ستارزبلاي» with `platform=Starz Play` were refused by
    the identity guard - correctly, because a value is counted by the identity it belongs to and they had none. The
    answer is not to exempt a platform row from the guard (the guard's worth is that every row can be compared with
    the file this run replaces); it is to give the row an identity. The slug comes from `platform=`, which is the
    registry's own string and does not move when a source changes how it spells the Arabic name.
    """
    s = str(platform or '').strip().lower()
    if not s or s in PLATFORM_PLACEHOLDERS:
        return ''
    if s in PLATFORM_IDENTITY_SLUGS:
        return 'platform:%s' % PLATFORM_IDENTITY_SLUGS[s]
    s = re.sub(r'[^0-9a-z\u0621-\u064a]+', '-', s).strip('-')
    return ('platform:%s' % s) if s else ''


def channel_identity(name, channel_id=None, platform=None):
    """The registry's own id for a broadcast, or '' when nothing names one.

    2026-12-16 (parent 22:53 EET): the guard compared spellings, and it measured the file's own normalisation instead
    of the source. Eleven rows lost a counted entry when two spellings of one channel collapsed into one line, with
    the row audit on the same run printing `0 lost | 0 absent | 7 respelled`. Identity is the registry id: the
    broadcast's own when it carries one, otherwise the folded name's. A name the registry does not carry returns ''
    and the caller refuses on it - an entry nobody can name is not a value that was kept.
    """
    if channel_id:
        return str(channel_id).strip()
    key = _rid(name or '')
    if not key:
        return platform_identity(platform) if platform else ''
    if not _IDENTITY_BY_NAME:
        for c in registry_channels():
            cid = c.get('channel_id')
            if not cid:
                continue
            for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
                if s:
                    _IDENTITY_BY_NAME.setdefault(_rid(s), cid)
    ident = _IDENTITY_BY_NAME.get(key, '')
    if not ident and platform:
        # a platform row's identity is its platform, not its name: no registry row will ever carry «تطبيق ستارزبلاي»
        return platform_identity(platform)
    return ident


def platform_entries(rows, kinds_without_one=FLOOR_KINDS_WITHOUT_ONE, since=None):
    """(kept, unidentified): the (match_key, identity, platform) entries this run counts, and the ones it cannot name.

    One entry per (match, identity): a row that names one channel twice has one value, not two. The platform string
    travels with it only so the log can print what the row said.
    """
    kept, unidentified = {}, []
    for r in (rows or []):
        if since is not None:
            _d = kickoff_date(r.get('match_key'))
            if _d is None or _d < since:
                continue
        mk = r.get('match_key')
        for b in (r.get('broadcasts') or []):
            plat = b.get('platform')
            if not plat:
                # 2026-12-19 (parent 10:45 EET): a platform row with no `platform=` has no identity and is refused,
                # not skipped. Skipping it is silence about a row the file is about to carry.
                if looks_like_a_platform_name(b.get('channel')):
                    unidentified.append((mk, b.get('channel') or '', ''))
                continue
            if (b.get('channel_kind') or '') in kinds_without_one:
                continue
            if placeholder_values.not_a_placeholder(plat) is None:
                continue
            ident = channel_identity(b.get('channel'), b.get('channel_id'), b.get('platform'))
            if not ident:
                unidentified.append((mk, b.get('channel') or b.get('channel_id') or '', plat))
                continue
            kept.setdefault((mk, ident), plat)
    return kept, unidentified


def platform_entry_list(rows, kinds_without_one=FLOOR_KINDS_WITHOUT_ONE, since=None):
    """The same entries `platform_value` counts, named: (match_key, channel, platform).

    Owner 2026-12-16 19:20 (parent): the guard refused on `comparable 63` against `floor 75` while its own row audit
    printed `0 lost`, and neither number could be turned into a name - a refusal nobody can act on. `platform_value`
    counts broadcast entries; `platforms_not_carried` compares value sets per match. Two units, one word. This is the
    count with its entries, so the refusal can print what it counted on each side.
    """
    kept, _unidentified = platform_entries(rows, kinds_without_one, since)
    return [(mk, ident, plat) for (mk, ident), plat in sorted(kept.items())]


def platform_value(rows, kinds_without_one=FLOOR_KINDS_WITHOUT_ONE, since=None):
    """Broadcasts that carry a platform, over the rows that can carry one.

    2026-12-15 (parent): `since` restricts both sides of the guard to the rows this cycle is about. The file keeps
    its history, and a fixture sixteen days old whose source has gone is not a value this run dropped - but a floor
    measured on the whole file and a count measured on the whole file are still the right pair, so the window is
    applied to both or to neither.
    """
    kept, _unidentified = platform_entries(rows, kinds_without_one, since)
    return len(kept)


def platform_floor(prev_rows):
    """The floor is the file this run replaces, measured - never a number in code.

    Measured over the rows that should carry a platform: a terrestrial row is null because the channel has no
    platform, not because a value was lost, so it cannot raise the floor a run has to reach.
    """
    return platform_value(prev_rows)


def platform_losses(prev_platform, rows):
    """(recorded, blocking): a platform that disappeared, split by whether the row may carry one at all.

    Owner 2026-12-09 (parent 00:34 EET): `channel_merge.py --write` refused the whole file because three rows named
    «ثمانية 3» and «قنوات ثمانية» lost a platform, and 32 repaired ids were never published. The refusal was right
    about the fact and wrong about what to do with it: it held the whole file for a change it could record.

    Owner 2026-12-10 (parent): an empty platform means no source named one for this row. It does not mean the
    channel needs none - reading a TV row's empty field as the rule working is how 66 empty platforms were filed as
    correct. The kind of the row is a place to look, never a reason a value is allowed to be missing: the guard
    below still records every disappearance, and only the blocking decision uses the kind.

    A disappearance on a TV row is written on the row and kept in the log, and the file publishes. A disappearance
    on a row that is not a TV channel - an app, a platform, or a row that does not say which it is - is still a loss
    and still stops the run, because nothing in the rules says that value should be gone.
    """
    recorded, blocking = [], []
    for r in rows:
        for b in r.get('broadcasts') or []:
            k = row_key(r.get('match_key'), b)
            was = prev_platform.get(k)
            if not was and b.get('channel'):
                # 2026-12-10: the id first, the exact normalised name as the fallback - the previous row and this
                # one need not both carry an id, and a row whose only change is that it now has one was reading
                # as a lost platform and stopping the file.
                was = prev_platform.get((r.get('match_key'), ('name', norm(b['channel']))))
            if not was or b.get('platform'):
                continue
            # 2026-12-15 (parent): `unknown` is a word for an absent value, and it was never counted in the floor.
            # Listing it as a loss made seven rows read as seven lost values. It is counted under its own name by
            # platform_placeholders() and is not a loss here.
            if placeholder_values.not_a_placeholder(was) is None:
                continue
            item = {'match_key': r.get('match_key'), 'channel': b.get('channel'),
                    'channel_id': b.get('channel_id'), 'platform': was,
                    'channel_kind': b.get('channel_kind')}
            if b.get('channel_kind') in PLATFORM_KINDS_WITHOUT_ONE:
                b['platform_dropped_from'] = was
                b['platform_dropped_reason'] = (
                    'a channel that sits on no platform carries none (2026-12-07 rule; terrestrial added '
                    '2026-12-09), and no source in this build names a platform for this channel')
                recorded.append(item)
            else:
                blocking.append(item)
    return recorded, blocking


PLATFORM_KINDS_WITHOUT_ONE = ('tv', 'terrestrial')


def reject_channel_name_platforms(rows, doc=None):
    """A platform that repeats the row's own channel name is not a platform.

    Owner 2026-12-09: five «ثمانية 2» broadcasts, a TIME Sport row and an MBC row showed a channel name in the
    platform field. The first five came from the published row through the carry, and a source can send the same
    value, so the check sits where every write path converges instead of inside one of them: a channel that sits
    on no platform (tv, terrestrial) has no platform named for it by any source, and the row records which value
    was refused rather than keeping it in the hope that it is right. An app or a stream channel is named after its own platform
    (StarzPlay, Apple TV, stc tv), so there the same name IS the platform and is kept.
    """
    idx, exact = (platform_table(doc) if doc is not None else (None, None))
    rejected = []
    for r in rows:
        for b in r.get('broadcasts') or []:
            p = b.get('platform')
            if not p or not b.get('channel') or norm(p) != norm(b.get('channel')):
                continue
            if (b.get('channel_kind') or '') not in PLATFORM_KINDS_WITHOUT_ONE:
                continue
            # Pipeline parent 2026-12-10 (0234b): the carry from the published row fills a platform this fill then
            # skips, so the marker alone missed the two values it was written for - MBC and TIME Sport went out of
            # this function empty and landed in platform_unmapped instead. The question the rejection has to ask is
            # not who wrote the value but whether the table names it: a channel whose own name the table lists as a
            # platform is that platform, whichever path carried it in.
            if idx is not None:
                named, _how = platform_from_table(b['channel'], idx, exact)
                if named and norm(named) == norm(p):
                    b['platform_kept_because'] = 'the alias table names this platform for this channel'
                    continue
            if b.get('platform_from_alias'):
                # Pipeline parent 2026-12-10 (0234): this value is the file's own table answering, not a source
                # repeating the channel's name. MBC and TIME Sport are both - the channel is named after the
                # platform - and rejecting them here emptied a value the run had filled four lines earlier. That is
                # how a file goes out with 66 records and no platform while its own table can name two of them.
                b['platform_kept_because'] = 'the alias table names this platform for this channel'
                continue
            b['platform_rejected'] = p
            b['platform'] = None
            rejected.append({'match_key': r.get('match_key'), 'channel': b.get('channel'),
                             'channel_id': b.get('channel_id'), 'platform_rejected': p})
    return rejected


# Pipeline parent 2026-12-11: the log's platform counts are counted from the file it names, so the rule lives where
# every writer of that file can reach it. This was a second copy here, and a later writer that moved the file could
# not update the numbers it left behind: the served file carried 330/315/15 while the log said 329/314/15.
platform_counts = merge_log_identity.platform_counts


STALE_RECORD = os.path.join(ROOT, 'data', 'channel_input_stale.json')

# Every file a row is built from, with the clock that file is allowed to run on and the rows it can reach. The list
# is the guard's own manifest minus the file this run writes: `match_channels.json` is the output, and asking it for
# its age while writing it is the closed loop that stopped this lane for a day.
ROW_INPUTS = [
    ('match_center.json', ('last_read_at', 'updated_at'), 6, 'every row comes from a fixture in the centre'),
    ('pipeline/channels_freq_feed.json', ('last_read_at', 'generated_at_utc'), 6,
     'the card joins a frequency by channel name from this feed'),
    ('channels_frequencies.json', ('last_read_at', 'generated_at'), 3,
     'the line under a channel is read from the registry'),
    ('match_satellite_verified.json', ('last_read_at', 'generated_at'), 6,
     'a satellite row is read from the verified layer'),
    ('channel_ys_layer.json', ('matches[].fetched_at',), 6,
     'a channel or commentator read from the ysscores layer is read from here'),
]


def _stamp_of(doc, keys):
    """(age_hours, raw, measured_on) for the newest of the stamps this document carries, or (None, None, None)."""
    for key in keys:
        if key.endswith('[].fetched_at'):
            head = key.split('[].')[0]
            rows = doc.get(head) if isinstance(doc, dict) else None
            stamps = []
            for r in rows or []:
                raw = (r or {}).get('fetched_at')
                if isinstance(raw, str):
                    try:
                        st = dt.datetime.fromisoformat(raw.strip().replace('Z', '+00:00'))
                    except ValueError:
                        continue
                    stamps.append((st if st.tzinfo else st.replace(tzinfo=dt.timezone.utc), raw))
            if stamps:
                best = max(stamps, key=lambda x: x[0])
                return best[0], best[1], key
            continue
        raw = (doc or {}).get(key) if isinstance(doc, dict) else None
        if isinstance(raw, str):
            try:
                st = dt.datetime.fromisoformat(raw.strip().replace('Z', '+00:00'))
            except ValueError:
                continue
            return (st if st.tzinfo else st.replace(tzinfo=dt.timezone.utc)), raw, key
    return None, None, None


def mark_input_stale(rows, specs=None, now=None, record=None):
    """Write the age of every stale input a row was built from onto that row, in the file the app reads.

    2026-12-15 (parent): `pipeline/channels_freq_feed.json` is produced by this lane's own pipeline every cycle and
    was 34 h old in the repo, and the freshness guard refused every build on it - so the lane was locked out by an
    input it could not repair from inside the run. The decision was to publish and say so on the row: a stale input
    is visible in the JSON the app reads, not only in a log nobody opens. This marks the row with every input it
    actually reached and that was older than its limit; a fresh build writes nothing at all.
    """
    specs = specs or ROW_INPUTS
    now = now or dt.datetime.now(dt.timezone.utc)
    stale, ages = [], []
    for path, keys, limit_h, why in specs:
        full = path if os.path.isabs(path) else os.path.join(ROOT, path)
        try:
            doc = json.load(open(full, encoding='utf-8'))
        except (OSError, ValueError):
            ages.append({'input': path, 'state': 'unreadable', 'limit_hours': limit_h})
            continue
        stamp, raw, measured = _stamp_of(doc, keys)
        if stamp is None:
            ages.append({'input': path, 'state': 'no_stamp', 'limit_hours': limit_h})
            continue
        age_h = (now - stamp).total_seconds() / 3600.0
        ages.append({'input': path, 'state': 'stale' if age_h > limit_h else 'fresh',
                     'age_hours': round(age_h, 1), 'limit_hours': limit_h, 'read_at': raw, 'measured_on': measured})
        if age_h > limit_h:
            stale.append((path, round(age_h, 1), limit_h, raw, why))

    marked = 0
    if stale:
        for r in rows or []:
            here = []
            for path, age_h, limit_h, raw, why in stale:
                if path.endswith('channels_frequencies.json') and not (r.get('broadcasts') or r.get('pairs')):
                    continue
                if path.endswith('match_satellite_verified.json') and not any(
                        b.get('satellites') for b in (r.get('broadcasts') or [])):
                    continue
                here.append({'input': path, 'age_hours': age_h, 'limit_hours': limit_h, 'read_at': raw, 'why': why})
            if here:
                r['input_stale'] = here
                marked += 1
    out = {'checked_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'rows': len(rows or []), 'rows_marked': marked,
           'inputs': ages, 'stale_inputs': [s[0] for s in stale],
           'decision': ('published with the stale inputs named on the rows' if stale else 'every input was inside '
                        'its limit')}
    if record is not None:
        try:
            os.makedirs(os.path.dirname(record), exist_ok=True)
            with open(record, 'w', encoding='utf-8') as fh:
                json.dump(out, fh, ensure_ascii=False, indent=1)
        except OSError:
            pass
    return out


def platform_placeholders(prev_platform, rows):
    """Rows whose previous platform was a word for an absent value.

    2026-12-15 (parent): seven of the thirty rows in the loss list carried `platform=unknown`, a placeholder that was
    never in the floor. They read as seven lost values, and that is how a counter lies: it showed an absent value as a
    value that disappeared. They are counted here, under this name, and the loss list carries real values only.
    """
    out = []
    for r in rows:
        for b in r.get('broadcasts') or []:
            k = row_key(r.get('match_key'), b)
            was = prev_platform.get(k)
            if not was and b.get('channel'):
                was = prev_platform.get((r.get('match_key'), ('name', norm(b['channel']))))
            if was and not b.get('platform') and placeholder_values.not_a_placeholder(was) is None:
                out.append({'match_key': r.get('match_key'), 'channel': b.get('channel'),
                            'channel_id': b.get('channel_id'), 'platform': was})
    return out


def platform_values_fold(value):
    """A platform value compared as a value: case, spacing and punctuation folded, so a respelling is not a loss."""
    return re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', str(value or '').casefold())


_QUALITY_SUFFIX = re.compile(r'\b(full\s*hd|fhd|uhd|4k|8k|hd|sd)\b', re.I)


def channel_name_fold(name):
    """The form two spellings of one channel share.

    Parent 2026-12-15 23:20 Cairo: `mbcشاهد` and `MBC شاهد` are one channel. `norm` already strips the space and
    lowercases, so the fold those two need exists; what it does not strip is a quality tag, and `MBC شاهد HD` is the
    same channel as `MBC شاهد`. The tag comes off first, then `norm` folds the rest.

    Measured: the row that held the whole channels lane for 8.6 hours was
    2026-12-15|18:00|ys:189639|ys:9864 name:mbcشاهد platform=MBC, reported LOST while the file carried the same
    channel as `MBC شاهد`.
    """
    if not isinstance(name, str):
        return ''
    return norm(_QUALITY_SUFFIX.sub(' ', name))


def platforms_not_carried(rows, prev_platform):
    """The previous file's platformed broadcasts this run does not carry, named.

    Owner 2026-12-14 (parent 01:31Z): the count guard refuses with two numbers and no names, so nobody can say which
    nine values went. This walks the previous file's keys and asks, for each one that carried a platform, whether
    this run carries it under any of the keys identity is trusted by. What is left is the answer, and it is printed
    when the guard refuses.

    Each entry says whether the match itself is gone from this run (`match_left`): a fixture that left the centre
    cannot keep its value, and the floor must not count a row the run was never given. A row that survives is a
    real loss and still blocks.
    """
    present = set()
    for r in rows:
        mk = r.get('match_key')
        for b in r.get('broadcasts') or []:
            if not b.get('platform'):
                continue
            present.add(row_key(mk, b))
            if b.get('channel'):
                present.add((mk, ('name', norm(b['channel']))))
                present.add((None, ('name', norm(b['channel']))))
            if b.get('channel_ledger_name'):
                present.add((mk, ('name', norm(b['channel_ledger_name']))))
                present.add((None, ('name', norm(b['channel_ledger_name']))))
    # 2026-12-15 (parent): one word for three different things stopped a lane for 12.7 hours on five rows with
    # nothing wrong with them. A value that was never on THIS row, a value whose channel is still on the row under
    # another spelling, and a value that really went are three verdicts, and only the third is a loss:
    #   absent    the value came from the match-independent key - this row never carried it, so this run cannot lose
    #             it. Measured: three 2026-12-13 rows carried no platform at all before the build and were reported
    #             as losing `StarZ Play`.
    #   respelled the row still carries the same platform value, folded - the channel's name changed spelling, the
    #             value did not go anywhere. Measured: `Starzplay Sport 1` -> `StarZPlay` on two rows.
    #   lost      the row carries the value nowhere, and it did before. Only this one blocks.
    # A guard that says LOST without telling those apart stops a lane on nothing, and teaches people to skip red.
    matches_now = {r.get('match_key') for r in rows}
    values_now = {}
    for r in rows:
        mk = r.get('match_key')
        for b in r.get('broadcasts') or []:
            if b.get('platform'):
                values_now.setdefault(mk, set()).add(platform_values_fold(b['platform']))
        for b in r.get('pairs') or []:
            if b.get('platform'):
                values_now.setdefault(mk, set()).add(platform_values_fold(b['platform']))
    # Parent 2026-12-15 23:20 Cairo: a channel that is still on the row under another spelling is not a lost
    # platform - it is the same channel. This map is built from EVERY broadcast on the row, with or without a
    # platform, because the row that blocked the lane for 8.6 hours was skipped for exactly that reason: `present`
    # and `values_now` below both ignore a broadcast with no platform, so `mbcشاهد` -> `MBC شاهد` fell through to
    # LOST while the channel sat on the row the whole time.
    names_now = {}
    for r in rows:
        for b in r.get('broadcasts') or []:
            for n in (b.get('channel'), b.get('channel_ledger_name')):
                f = channel_name_fold(n)
                if f:
                    names_now.setdefault(r.get('match_key'), set()).add(f)
    missing, absent, respelled, merged = [], [], [], []
    for k, was in prev_platform.items():
        if not was:
            continue
        if placeholder_values.not_a_placeholder(was) is None:
            continue  # a placeholder is not a value this list is about; platform_placeholders() counts it
        mk, ident = k
        if mk is None:
            absent.append({'identity': '%s:%s' % (ident[0], ident[1]), 'platform': was})
            continue
        if k in present or (None, ident) in present:
            continue
        if platform_values_fold(was) in values_now.get(mk, set()):
            respelled.append({'match_key': mk, 'identity': '%s:%s' % (ident[0], ident[1]), 'platform': was})
            continue
        if ident[0] == 'name' and channel_name_fold(ident[1]) in names_now.get(mk, set()):
            merged.append({'match_key': mk, 'identity': '%s:%s' % (ident[0], ident[1]), 'platform': was})
            continue
        missing.append({'match_key': mk, 'identity': '%s:%s' % (ident[0], ident[1]),
                        'platform': was, 'match_left': mk not in matches_now,
                        'verdict': 'lost'})
    missing_absent = {'absent': absent, 'respelled': respelled, 'merged': merged}
    platforms_not_carried.last_verdicts = missing_absent
    return missing


def carry_platform_before_the_guard(rows, prev_platform, stamp=''):
    """A platform the file already carried is put back on the row before the guard is asked.

    Owner 2026-12-14 (parent 01:31Z): `channel_merge.py --write` refused every run with
    «platform value would fall to 1300 from the 1309 this file already carries». The values were not gone from the
    world - they were gone from this run's rows, because a rebuilt row can come back under the other spelling of
    its name (the file carries the Arabic display name and the ledger name beside it), or with no name the map
    knows at all. `platform_losses` could not name them either, so nothing was subtracted from the floor and the
    count guard stopped the file.

    This pass puts the value back where the file already had one, so the guard is asked about a file that carries
    what it carried. It is a carry, not an excuse: a row that is not in the file any more, or a row whose platform
    was refused as a channel name (`platform_rejected`), is left alone and still blocks.

    Keys are tried in the order identity is trusted: the row's id, then its exact folded name, then the ledger name
    the file keeps beside it, then the same three with the match dropped (one channel, one platform).
    """
    put_back = []
    for r in rows:
        mk = r.get('match_key')
        for b in r.get('broadcasts') or []:
            # 2026-12-15: a placeholder is a word for not having a platform, and this skip read it as a value -
            # so a row rebuilt with `platform: 'unknown'` never got the value the file already carried, and the
            # guard then counted that value as lost (measured: 30 rows, «الوان» on 11 and «Abu Dhabi Sports» on 2,
            # every one of them carrying `unknown` in this run). The carry moves a value only, so the skip has to
            # be the same test the carry itself uses on the previous value.
            _cur = b.get('platform')
            if (placeholder_values.not_a_placeholder(_cur) is not None and _cur) or b.get('platform_rejected'):
                continue
            name = b.get('channel')
            if not name:
                continue
            cands = [row_key(mk, b), (mk, ('name', norm(name)))]
            if b.get('channel_ledger_name'):
                cands.append((mk, ('name', norm(b['channel_ledger_name']))))
            cands += [(None, ('name', norm(name)))]
            if b.get('channel_ledger_name'):
                cands.append((None, ('name', norm(b['channel_ledger_name']))))
            was = None
            for k in cands:
                if prev_platform.get(k):
                    was = prev_platform[k]
                    break
            # 2026-12-14 (parent 02:36Z): «unknown» is not a platform, it is a word for not having one. Carrying it
            # back would have counted twelve rows as carried and put the word on the card - the carry has to move a
            # VALUE, so a placeholder is treated exactly like an empty field.
            if not was or placeholder_values.not_a_placeholder(was) is None:
                continue
            b['platform'] = was
            b['platform_carried_from_previous_file'] = stamp or True
            put_back.append({'match_key': mk, 'channel': name, 'channel_id': b.get('channel_id'), 'platform': was})
    return put_back


NOT_CARRIED_REASON = ('the previous file carried this platform on a match this run still carries, and this run did '
                      'not carry it. The row publishes without it and the name stays on the file every cycle until '
                      'the line that drops it is found')


def not_carried_marks(missing, blocking):
    """The platforms this run does not carry, named and deduped, for the file itself.

    Owner 2026-12-15 (parent 15:35 Cairo): `missing` is what `platforms_not_carried` says went on a match this run
    still carries; `blocking` is what `platform_losses` says a fill would leave empty. Two lists about one fact, and
    both were a refusal before this. They are one record now, and `count` is derived from `rows` rather than carried
    beside them: a count that disagrees with its own list is the counter that lies.
    """
    rows, seen = [], set()

    def add(match_key, identity, platform, how):
        key = (match_key, platform_values_fold(platform))
        if key in seen:
            return
        seen.add(key)
        rows.append({'match_key': match_key, 'identity': identity, 'platform': platform, 'how': how,
                     'reason': NOT_CARRIED_REASON})

    for x in missing or []:
        add(x.get('match_key'), x.get('identity'), x.get('platform'), 'lost')
    for b in blocking or []:
        add(b.get('match_key'), '%s/%s' % (b.get('channel_id') or 'name', b.get('channel') or ''),
            b.get('platform'), 'filled_would_empty')
    return {'at': now(), 'count': len(rows), 'rows': rows,
            'rule': ('a platform the previous file carried and this run does not, on a match this run still carries: '
                     'named here, not hidden, and not a refusal while the source still names the value')}


# 2026-12-15 (parent 19:48 Cairo): a lane that legitimately drops a platform value must not be stopped by the
# guard, and a run that drops a block of them still must be. Measured on run n461 (49591297375, 17:10:57Z):
# `REFUSED: platform value would fall to 63 from the 67 this file already carries` - four values - so the lane
# published nothing and match_channels.json stood at 12:39:33Z for five hours while the card showed the old names.
# The ceiling is 8: twice the largest shortfall ever measured on this lane (4, that run), so an ordinary run passes
# and a run that loses a block still stops. A run that passes on a shortfall writes every value it lost to
# health/channels_platform_lost.json with the row it was on and the verdict that says why, so the number is read
# from a file instead of a log that scrolls away.
PLATFORM_LOST_CEILING = 8
PLATFORM_LOST_HEALTH = os.path.join(ROOT, 'health', 'channels_platform_lost.json')


def record_platform_loss(shortfall, floor, comparable, lost, respelled, path=None):
    """Write the values this run did not carry, with the row each was on, so a permitted loss is a record."""
    doc = {
        'schema': 'channels-platform-lost/1',
        'run_at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
        'floor': floor, 'value': comparable, 'shortfall': shortfall, 'ceiling': PLATFORM_LOST_CEILING,
        'rule': ('a value that left the file is written here with the row it was on; respelled means the value is '
                 'still on the row under another spelling and is not a loss'),
        'lost': [{'match_key': x.get('match_key'), 'identity': x.get('identity'), 'platform': x.get('platform')}
                 for x in (lost or [])],
        'respelled': [{'match_key': x.get('match_key'), 'identity': x.get('identity'), 'platform': x.get('platform')}
                      for x in (respelled or [])],
    }
    out = path or PLATFORM_LOST_HEALTH
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write('\n')
    return doc


def platform_refusal(entries, value, null, floor=None, comparable=None, ceiling=None, unidentified=None):
    """Return the refusal line, or None when the file may be published.

    A row may be added without a platform. A value the file already carried may not disappear. `floor` is the
    value count of the file this run replaces (platform_floor); with no floor the count alone never refuses.

    `comparable` is this run's own count on the same basis as the floor - the valued broadcasts over the rows
    that can carry a platform (platform_value). It defaults to `value`, the whole file's count. The two sides of
    the comparison are always made the same way: comparing a count that includes terrestrial rows against a floor
    that does not would let one kind of row decide a number about another.
    """
    # 2026-12-16 (parent 22:53 EET): an entry that carries a platform and that nothing can name is refused, whatever
    # the arithmetic says. The count is by identity now, so an unnamed entry is not counted at all - silence there
    # would publish a row whose channel nobody can point at.
    if unidentified:
        return ('REFUSED: %d entr(y/ies) carry a platform and no identity: %s. A value is counted by the registry id '
                'it belongs to, so an entry without one cannot be compared with the file this run replaces.'
                % (len(unidentified), '; '.join('%s %s platform=%s' % x for x in unidentified[:8])))
    if entries != null + value:
        return ('REFUSED: the platform arithmetic does not close: %d entries, %d value, %d null. Every entry '
                'is either valued or null, so these counts disagree with the file.' % (entries, value, null))
    if comparable is None:
        comparable = value
    if floor is not None and comparable < floor:
        short = floor - comparable
        if ceiling is not None and short <= ceiling:
            # a small drop is a lane doing its job; the caller writes the rows to health/ so the number is visible
            return None
        return ('REFUSED: platform value would fall to %d from the %d this file already carries: %d entries, '
                '%d null, %d below the ceiling of %s. A row may be added without a platform; a value may not be '
                'lost.' % (comparable, floor, entries, null, short, ceiling))
    return None


CENTRE = os.path.join(ROOT, 'match_center.json')
SCOPE_TABLE = os.path.join(ROOT, 'data', 'competition_alias_table.json')
FAVORITES = os.path.join(ROOT, 'favorites_fixtures.json')
SCOPE_DROPPED = os.path.join(ROOT, 'data', 'scope_dropped_channels.json')


def scope_filter(rows, centre_keys=None, shown=None, fav_ids=(), path=None, hidden=None):
    """Mark the channel rows for fixtures outside the 34 followed competitions, with the centre's own exception and no
    second rule.

    2026-12-10: the rows are no longer deleted. Hiding a row and deleting it are two different acts, and this lane was
    paying for the hiding with the data: 365 rows left the file every cycle, and every one of them had to be read from
    a source again if that competition were followed later. The screen does not walk these rows anyway -
    combined_table_build joins them to the centre on match_key - so a row the centre does not carry cannot reach the
    screen whether it is in the file or not. What the deletion did do was silence centre_guard, which counts the
    fixtures on both sides. So an out-of-scope row stays, byte for byte, and carries `scope: hidden` and
    `scope_reason`; centre_guard, the re-read queue and the OCR pass skip the marked ones, and the guard's numbers
    stay what they were.


    the two files are read on the same screen, so a row the centre dropped and
    this file kept (or the other way round) is worse than the extra bytes. The decision is the centre's: a row the
    centre still carries is kept whatever its own competition string says, and a row the centre does not carry is
    kept only when its competition is one the followed list shows or the fixture is one of the three followed clubs.

    Three states, three different sentences. `show` is a competition the table has classified and the followed list
    carries, so there is nothing unresolved about it and it says nothing. `hidden` is a competition the table has
    classified as out of scope. Only a string the table has never classified is unresolved, and only that one is
    flagged: a row on the followed list was being told "not in the 34 followed competitions and the alias table has
    never classified it" while the table said `show` about the same string - the flag was describing the filter's
    own gap, not the row's.
    """
    if hidden is None:
        hidden = set()
        try:
            with open(SCOPE_TABLE, encoding='utf-8') as f:
                _d = json.load(f) or {}
            _shown = {(n or '').strip() for n in _d.get('followed') or [] if (n or '').strip()}
            _shown |= {(e.get('centre_string') or '').strip() for e in _d.get('entries') or []
                       if e.get('render') == 'show'}
            hidden = {(e.get('centre_string') or '').strip() for e in _d.get('entries') or []
                      if e.get('render') == 'hide'} - _shown
        except Exception:                  # noqa: BLE001
            hidden = set()
    if shown is None:
        try:
            with open(SCOPE_TABLE, encoding='utf-8') as f:
                _doc = json.load(f) or {}
            shown = {(n or '').strip() for n in _doc.get('followed') or [] if (n or '').strip()}
            shown |= {(e.get('centre_string') or '').strip() for e in _doc.get('entries') or []
                      if e.get('render') == 'show'}
        except Exception as e:             # noqa: BLE001 - an unreadable table drops nothing
            print('scope: alias table unreadable (%s) - no channel row is dropped' % e)
            return rows, []
    if centre_keys is None:
        try:
            with open(CENTRE, encoding='utf-8') as f:
                centre_keys = {r.get('match_key') for r in (json.load(f) or {}).get('matches') or []}
        except Exception:                  # noqa: BLE001
            centre_keys = set()
    fav_ids = set(fav_ids or ())
    if not fav_ids:
        try:
            with open(FAVORITES, encoding='utf-8') as f:
                fav_ids = {str(v) for v in ((json.load(f) or {}).get('team_ids') or {}).values() if v}
        except Exception:                  # noqa: BLE001
            fav_ids = set()
    kept, dropped = [], []
    for row in rows:
        key = row.get('match_key')
        comp = (row.get('competition') or row.get('competition_ar') or '').strip()
        if key in centre_keys or (fav_ids & set(str(key or '').split('|'))):
            kept.append(row)
            continue
        if comp in shown:
            # classified as one the followed list shows: kept, and nothing about it is unresolved
            kept.append(row)
            continue
        if comp not in hidden:
            row['scope_unresolved'] = ('this competition string is not in the 34 followed competitions and the '
                                       'alias table has never classified it, so the row is kept and flagged '
                                       '(checked %s)' % now())
            kept.append(row)
            continue
        # outside the 34 followed competitions and not one of the three followed clubs: the row stays and is
        # marked, it is not removed
        row['scope'] = 'hidden'
        # the reason is the row's, not this run's: re-stamping it with this run's clock made the file's content
        # differ on every cycle that changed nothing, and the marker that says "the rows moved" moved with it.
        row['scope_reason'] = row.get('scope_reason') or (
            'this competition is outside the 34 competitions the launcher follows and the fixture '
            'is not one of the three clubs it follows, so the row stays in this file and is '
            'skipped by every lane that walks fixtures (checked %s)' % now())
        kept.append(row)
        dropped.append({'match_key': key, 'competition': comp, 'reason': 'out_of_scope_34', 'at_utc': now()})
    if dropped:
        try:
            with open(path or SCOPE_DROPPED, 'w', encoding='utf-8') as f:
                json.dump({'schema': 1, 'generated_at': now(),
                           'note': ('rows kept in match_channels.json and marked scope=hidden for being outside the '
                                    '34 competitions the launcher follows; this file is the record of which rows were '
                                    'marked, not a list of deletions. A match of Al Ahly, Real Madrid or Manchester '
                                    'United is never in this list.'),
                           'rows': dropped}, f, ensure_ascii=False, indent=1)
        except OSError as e:
            print('scope: could not record the dropped rows (%s)' % e)
    return kept, dropped


def is_hidden(row):
    """A row this lane marked as outside the 34 followed competitions. The rule lives in match_identity."""
    return match_identity.scope_hidden(row)


def main():
    write = '--write' in sys.argv
    only = sys.argv[sys.argv.index('--match') + 1] if '--match' in sys.argv else None
    show_disputed = '--disputed' in sys.argv
    doc = json.load(open(MC, encoding='utf-8'))
    order = {}
    for _i, _r in enumerate(doc['matches']):
        order.setdefault(_r.get('match_key'), _i)
    # the ceiling: a row outside the 34 followed competitions stays in the file, marked, and is not merged here
    all_rows, _scope_hidden = scope_filter(doc['matches'])
    if _scope_hidden:
        print('out of scope: %d row(s) kept in match_channels.json and marked scope=hidden (outside the 34 followed '
              'competitions, not one of the three followed clubs); not merged here, and skipped by every lane that '
              'walks fixtures' % len(_scope_hidden))
    rows = [r for r in all_rows if not is_hidden(r)]
    hidden_rows = [r for r in all_rows if is_hidden(r)]
    # 2026-12-10: the floor is measured here, on the file this run replaces, before the merge rewrites one of
    # them - the rows this lane is responsible for. The hidden rows are still in that file, so they count.
    # 2026-12-15 (parent): the floor and this run's count are both measured over the rows this cycle is about, not
    # over every date the file still holds. Eleven «الوان» rows from 2026-11-29 - sixteen days old, their source
    # gone - left the build and took the floor with them: a fixture no longer being built is not a value this run
    # dropped, and an old row cannot hold today's publish. The window starts one day before today (a fixture that
    # kicked off yesterday is still being finished and re-read) and has no end: every future fixture counts. The
    # same window is applied to both sides, because a window on one side only is not a comparison.
    _window_start = dt.date.today() - dt.timedelta(days=1)
    _in_window = sum(1 for r in all_rows
                     if (kickoff_date(r.get('match_key')) or dt.date.min) >= _window_start)
    print('platform floor window: kickoff from %s | %d of %d row(s) are in it; the rest are history and are not '
          'asked of this run' % (_window_start.isoformat(), _in_window, len(all_rows)))
    prev_value = platform_value(all_rows, since=_window_start)
    # Owner 2026-12-16 20:09 (parent): measured HERE, before the merge touches these rows. `all_rows` is one list of
    # the same row objects the merge writes into, so an entry list read after it measured the post-merge rows on both
    # sides and printed `0 no longer counted` while thirteen values were gone.
    prev_entries = platform_entry_list(all_rows, since=_window_start)
    doc['matches'] = rows
    ids = channel_ids()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    sources, health = {}, {}
    for name in SOURCES:
        if name == 'ysscores':
            sources[name], health[name] = read_ysscores(rows, ids)
        elif name == 'goal.com':
            sources[name], health[name] = read_goal_com(rows)
        elif name == 'telegram':
            sources[name], health[name] = read_telegram(rows)
        elif name == 'telegram-ocr':
            sources[name], health[name] = read_telegram_ocr(rows)
        elif name == 'filgoal:aux.channel':
            sources[name], health[name] = read_filgoal(rows)
        elif name == 'early_page_read':
            sources[name], health[name] = read_early_page_read(rows)
        elif name == 'centre_carried':
            sources[name], health[name] = read_centre_carried(rows)
        elif name == 'elgoal:weekly':
            sources[name], health[name] = read_elgoal(rows)
        elif name == 'app_feed':
            # held by the owner (2026-12-07): the feed is measured and reported, never merged. Its rows
            # are dropped on purpose, so it cannot settle or change anything the other sources say.
            _feed, health[name] = read_app_feed(rows)
            health[name]['held'] = True
            sources[name] = {}
        else:
            sources[name], health[name] = read_not_implemented(name)
    health = {k: dict(v, checked_at=now()) for k, v in health.items()}

    # Not a source: a verdict carries no channel and contributes no broadcast. It says which rows were read and
    # named nothing, so the row can stop claiming nobody read it.
    early_verdicts, early_verdict_health = read_early_page_verdicts()

    prev = {}
    try:
        prev = json.load(open(LOG, encoding='utf-8'))
    except Exception:  # noqa: BLE001
        prev = {}
    prev_merged = {}
    prev_platform = {}
    prev_fields = {}
    prev_name = {}
    for m in all_rows:
        for b in m.get('broadcasts') or []:
            prev_platform[row_key(m['match_key'], b)] = b.get('platform')
            # 2026-12-10: the id is the identity, but the two sides of this run need not carry one for the same
            # row: build_broadcasts.py writes a broadcast with no channel_id, the merge's rebuild gives that row
            # one, and every carry and every per-row check then looks under a key the previous row was never
            # filed under. The name is registered as a second key, only ever as a fallback, and only for the
            # exact normalised name - the same criterion the platform fill above already uses for a channel.
            if b.get('channel'):
                prev_platform.setdefault((m['match_key'], ('name', norm(b['channel']))), b.get('platform'))
            # 2026-12-14 (parent 01:31Z, the guard that refused every run: 1309 -> 1300): the file now carries the
            # Arabic display name and the ledger name beside it, so a rebuilt row can come back under the other
            # spelling and every key lookup misses it - the value is there, under a name this map never held. The
            # ledger name is registered as a second fallback, exact after folding, same as the display name.
            if b.get('channel_ledger_name'):
                prev_platform.setdefault((m['match_key'], ('name', norm(b['channel_ledger_name']))), b.get('platform'))
            prev_merged[(row_key(m['match_key'], b), norm(b.get('platform')))] = \
                (b.get('channel'), b.get('commentator_ar'))
            # owner 2026-12-07: the card reads these, so a rewrite carries them forward instead of dropping
            # them. A field the previous published row had and this build does not is a regression.
            prev_fields[row_key(m['match_key'], b)] = carried_fields(b)
            # the name the file already published for this slot, so a later build cannot flip it to Latin
            prev_name[row_key(m['match_key'], b)] = (b.get('channel'), b.get('channel_en'))

    changes, merged_rows, disputed = [], 0, []
    # Pipeline parent 2026-12-11: a lane that looked at a row and named nothing is a retraction, and the row's
    # broadcasts are emptied. A lane that found the value already carried is a confirmation, and a row no lane
    # looked at this run is not evidence of anything. Read together, the rebuild used to empty the rows whose
    # only source skipped as already-carried: 59 rows from the early read and 2 from the centre carry, 61 rows
    # and 61 platform values lost between one build and the next, on the same inputs.
    spoken = set()
    kept_without_a_lane = 0
    wrote_not_listed = wrote_announced = 0
    served_by_lane = {}  # lane -> rows it put into the file that is actually served, counted after the merge
    for r in rows:
        per_source = {}
        for s in SOURCES:
            recs = (sources.get(s) or {}).get(r['match_key'], [])
            if recs:
                spoken.add(r['match_key'])
            # a confirmation goes in like any other record. It names the channel the lane saw, so the Arabic
            # name it carries still holds the slot on a later build instead of the Latin spelling another lane
            # hands in; dropping it here lost that name, and the Latin one then collapsed the slot away with its
            # platform - one platform value every cycle (starzplay-admn on 2026-12-11|19:45|ys:8600|ys:9891).
            per_source[s] = recs
        merged = merge_match(per_source, ids)
        for b in merged:
            _pk = row_key(r['match_key'], b)
            carry = prev_fields.get(_pk) or {}
            for k2, v2 in carry.items():
                if b.get(k2) in (None, ''):
                    b[k2] = v2
            old = prev_merged.get((row_key(r['match_key'], b), norm(b.get('platform'))))
            if old and (old[0] != b['channel'] or old[1] != b['commentator_ar']):
                changes.append({'match_key': r['match_key'], 'platform': b['platform'],
                                'from': {'channel': old[0], 'commentator_ar': old[1]},
                                'to': {'channel': b['channel'], 'commentator_ar': b['commentator_ar']},
                                'attribution': b.pop('_attr', {}), 'at': now()})
            # Owner 2026-12-10 (parent): a source that reads and produces but does not reach the served file
            # is zero, not ok. Counted here, on the merged row that is about to be written, not on the record
            # this lane handed in.
            for _lane in ((b.get('_attr') or {}).get('sources') or []):
                served_by_lane[_lane] = served_by_lane.get(_lane, 0) + 1
            b.pop('_attr', None)
            if b['state'] == 'disputed':
                disputed.append((r['match_key'], b))
        if merged:
            merged_rows += 1
            # 2026-12-19 (parent 10:45 EET): a platform row is a row and it carries its own identity, so the guard
            # that requires one keeps its absolute rule instead of being given an exemption for platforms.
            for _b in merged:
                # only a row whose own name says it is a platform gets a minted identity. A satellite channel that
                # carries a platform tag (`platform=bein` on «بي إن سبورت HD») keeps its registry id or nothing.
                if (_b.get('platform') and not _b.get('channel_id')
                        and looks_like_a_platform_name(_b.get('channel'))):
                    _b['channel_id'] = platform_identity(_b['platform']) or None
            r['broadcasts'] = merged
        elif r.get('broadcasts'):
            # No lane named anything for this row. An absent record is not evidence that the channel is gone, so
            # the row keeps what the file carries: emptying it here deleted 61 rows' channels between one build
            # and the next, on identical inputs. A retraction has to be said, not inferred from silence.
            kept_without_a_lane += 1
        _wrote = apply_read_state(r, early_verdicts.get(r['match_key']))
        if _wrote == NOT_LISTED:
            wrote_not_listed += 1
        elif _wrote == 'announced':
            wrote_announced += 1
    print('merged rows %d | disputed rows %d | changes %d' % (merged_rows, len(disputed), len(changes)))
    _soon = soon_without_a_channel(file_rows if 'file_rows' in dir() else rows)
    print('soon: kickoff inside %dh %d row(s) | of them not_yet %d (must be 0) | of those, no read attempt ever %d'
          % (_soon['window_hours'], _soon['soon'], _soon['soon_not_yet'], _soon['soon_not_yet_no_attempt']))
    for _k in _soon['soon_not_yet_keys'][:10]:
        print('  soon and not_yet:', _k)
    print('rows no lane named this run: %d kept what the file carries (silence is not a retraction) | '
          'rows a lane named: %d' % (kept_without_a_lane, len(spoken)))
    _ev = early_verdict_health or {}
    if _ev.get('ok'):
        print('early read: %d fixture(s) read and named no channel | %d row(s) took that verdict this run | '
              '%d row(s) took announced from their own broadcasts | %d verdict(s) with no read time, not written'
              % (_ev.get('named_no_channel', 0), wrote_not_listed, wrote_announced, _ev.get('verdict_with_no_time', 0)))
    print('health: ' + ' '.join('%s=%s' % (k, 'ok' if v.get('ok') else ('not_built' if v.get('not_built') else 'fail'))
                                for k, v in health.items()))
    tg = health.get('telegram') or {}
    if tg.get('channels_read') is not None:
        print('telegram: read %d, failed %d %s | picture-only %s | truncated channels %s (%d posts) | posts mentioning a channel %d | rows contributed %d on %d matches'
              % (tg['channels_read'], len(tg.get('channels_failed') or []), tg.get('channels_failed'),
                 tg.get('picture_only'), tg.get('truncated_channels'), tg.get('truncated_posts', 0),
                 tg.get('posts_mentioning_channel'),
                 tg.get('rows_contributed', 0), tg.get('matches_contributed', 0)))
    for _lane, _read, _label in (('filgoal:aux.channel', 'pages read', 'filgoal'),
                                 ('elgoal:weekly', 'rows in the table', 'elgoal')):
        h = health.get(_lane) or {}
        if not h.get('ok'):
            continue
        h['contributed_to_served_file'] = served_by_lane.get(_lane, 0)
        print('%s: %s %d, %d carry a channel | rows contributed %d on %d matches | reached the served file %d | '
              'outside the window %d row(s)%s'
              % (_label, _read, h.get('pages_read', h.get('rows_in_table', 0)),
                 h.get('pages_with_channel', h.get('rows_with_channel', 0)), h['rows_contributed'],
                 h['matches_contributed'], h['contributed_to_served_file'], h['out_of_scope'],
                 (' (newest kickoff %s)' % h['out_of_scope_newest']) if h.get('out_of_scope_newest') else ''))
    if only:
        for r in rows:
            if r['match_key'] == only:
                print(json.dumps(r.get('broadcasts'), ensure_ascii=False, indent=1)[:1200])
    if show_disputed:
        for k, b in disputed[:3]:
            print('DISPUTED', k, json.dumps(b, ensure_ascii=False)[:300])
    # Owner 2026-12-07: the card reads platform, so an empty platform is filled from the alias table, and a
    # row whose platform was filled and would go empty is refused instead of published.
    # owner 2026-12-07: the merge rewrote broadcasts with platform null (66 -> 158 on the published file).
    # A platform the sources do not carry is taken from the published row for the same channel, matched by
    # match_key+name first and by channel name alone second, before the alias table is asked.
    prev_by_name = {}
    for _m in rows:
        for _b in _m.get('broadcasts') or []:
            if _b.get('platform') and _b.get('channel'):
                prev_by_name.setdefault((_m['match_key'], norm(_b['channel'])), _b['platform'])
                prev_by_name.setdefault((None, norm(_b['channel'])), _b['platform'])
                if _b.get('channel_ledger_name'):
                    prev_by_name.setdefault((_m['match_key'], norm(_b['channel_ledger_name'])), _b['platform'])
                    prev_by_name.setdefault((None, norm(_b['channel_ledger_name'])), _b['platform'])
    plats = platform_names()
    # 2026-12-11 (parent): the fills run on every row in the published file. The rows a merge pass may rewrite
    # stay `rows`; these three only write a platform where none exists. The hidden rows are already in the file
    # this run replaces, so the floor counts them - a row the floor counts must be a row the fills may reach.
    filled, alias_filled = fill_platforms(rows + hidden_rows, doc, plats, prev_by_name)
    # Owner 2026-12-07: one row per (match, channel). Done here, before the platform checks, because a
    # duplicate row is the class he catches by eye: the same channel twice, a generic parent beside its own
    # specific channel, or a satellite channel rendered as an app.
    coll = collapse_one_row_per_channel(doc)
    print('one row per channel: %d rows -> %d | %d collapsed | %d generic parents dropped | %d ids repaired | %d kinds fixed | %d matches touched'
          % (coll['rows_before'], coll['rows_after'], coll['collapsed'], coll['parent_dropped'],
             coll['ids_repaired'], coll['kind_fixed'], coll['matches']))
    rejected = reject_channel_name_platforms(rows, doc)
    if rejected:
        print('platform rejected as a channel name: %d rows | %s'
              % (len(rejected), ', '.join('%s=%s' % (x['channel'], x['platform_rejected']) for x in rejected[:5])))
    # Pipeline parent 2026-12-11: the row's primary value follows its broadcasts. This runs last, on the
    # broadcasts the merge actually publishes, so a channel the row kept from the file or gained from a lane
    # reaches the field the card reads instead of only the list.
    singles_filled = fill_singles_from_broadcasts(rows)
    print('primary value from broadcasts: %d row(s) carried a channel in broadcasts and none in the single '
          'fields' % singles_filled)
    # 2026-12-17 (parent 17:03 EET): the app may not outrank an Arabic television channel the same row carries,
    # and a television channel in `channel` belongs in `channel_ar`, the field the centre reads. Both run after the
    # broadcasts are final, on every row the file publishes (hidden rows included - the counters are measured over
    # the whole file), and before the guards, so the guards judge the file that is published.
    _kinds = registry_kinds()
    _published = rows + hidden_rows
    _moved = prefer_an_arabic_television_channel_over_an_app(_published, _kinds)
    print('primary channel moved from an app to the Arabic television channel: %d row(s)%s'
          % (len(_moved), '' if not _moved else ' | ' + ', '.join(
              '%s: %s -> %s' % (x['match_key'], x['was'], x['now']) for x in _moved[:5])))
    _ar_filled = fill_channel_ar_from_a_television_channel(_published, _kinds)
    print('channel_ar filled from a television channel carried in `channel`: %d row(s) | %d app row(s) left empty '
          'on purpose'
          % (len(_ar_filled), sum(1 for r in _published if not str(r.get('channel_ar') or '').strip()
                                  and str(r.get('channel') or '').strip()
                                  and (registry_kind(str(r.get('channel') or ''), _kinds) == 'app'
                                       or looks_like_a_platform(str(r.get('channel') or ''))))))    # owner 2026-12-07: platform stays null for a TV channel (channel_kind says it is a channel, not a
    # platform). An added row may carry no platform; a platform the file already carried may not be lost.
    file_rows = rows + hidden_rows
    # A pass that only fills runs on every row in the published file; a pass that can merge or delete runs on `rows`
    # only. The id repair lives inside `collapse_one_row_per_channel`, which merges and drops, so it cannot be moved
    # here - this is the fill-only half of it, and its count is published so a silent zero is visible.
    _ids_filled = fill_channel_ids_on_every_row(file_rows)
    if _ids_filled:
        print('channel ids filled on rows no merge pass reaches: %d' % _ids_filled)
    # 2026-12-15 11:27 Cairo (parent): a fill-only pass cannot correct an id the row already carries, and two of
    # them named another channel (a tombstone on six rows, and `sporttv1tv1` on the row printed `Sport TV 1`). This
    # one only rewrites an id that is provably the wrong channel - the row it merged into, or the registry channel
    # whose display name is the name on the row - and prints both counts so a silent zero is visible.
    _ids_pointed = point_every_id_at_the_channel_it_names(file_rows)
    print('channel ids pointed at the channel the row names: %d from a merged row, %d by the name on the row'
          % (_ids_pointed['tombstone'], _ids_pointed['name']))
    # 2026-12-14 (parent): a value the file already carried goes back on the row before the guard is asked. The
    # guard stays exactly as it is; what changes is that it is no longer asked about a file missing values the
    # previous one had only because a name was spelled the other way round.
    _carried = carry_platform_before_the_guard(file_rows, prev_platform,
                                              (prev or {}).get('describes_updated_at') or '')
    # 2026-12-14 (parent 02:36Z): the line prints even when it carried nothing - a silent zero reads as a pass
    # that never ran, and the whole point of the line is that a reader can tell a carry of 0 from no carry at all.
    print('platform carried from the file this run replaces: %d | %s'
          % (len(_carried), ', '.join('%s=%s' % (x['channel'], x['platform']) for x in _carried[:5]) or 'none'))
    # 2026-12-15 (parent): every stale input a row reached is written on that row, in the file the app reads, and
    # the counts go to data/channel_input_stale.json so /debug can show the last cycle without opening a log.
    _stale = mark_input_stale(file_rows, record=STALE_RECORD)
    print('input_stale: %d of %d row(s) marked | %d stale input(s)%s | decision: %s'
          % (_stale['rows_marked'], _stale['rows'],
             len(_stale['stale_inputs']),
             (' — ' + '; '.join('%s %.1f h (limit %.0f h)' % (i['input'], i['age_hours'], i['limit_hours'])
                                for i in _stale['inputs'] if i['state'] == 'stale')) if _stale['stale_inputs'] else '',
             _stale['decision']))
    entries, value, null = platform_counts(file_rows)
    recorded, blocking = platform_losses(prev_platform, file_rows)
    _placeholders = platform_placeholders(prev_platform, file_rows)
    # 2026-12-15 (parent): its own line, with its own name - a placeholder shown as a loss is a counter that lies.
    print('placeholder_rows: %d row(s) whose previous platform was a word for an absent value, not a value (%s); they are not losses and are not in the floor'
          % (len(_placeholders), ', '.join('%s=%s' % (x['channel'], x['platform']) for x in _placeholders[:5]) or 'none'))
    # 2026-12-11: the floor and this run's own count are made over the same rows - the ones that can carry a
    # platform. A terrestrial row cannot lose a value it cannot have, so it is not subtracted from the floor
    # either; subtracting it there while excluding it here would lower the floor by a row the count never held.
    _dropped = sum(1 for x in recorded
                   if (x.get('channel_kind') or '') not in FLOOR_KINDS_WITHOUT_ONE)
    # 2026-12-14 (parent): the floor is measured on the file this run replaces, but a fixture that left the centre
    # is not in this run at all - its row was never given to us, so its platform cannot be carried, and counting it
    # in the floor asks this run for a value it has no row to put on. Those values are subtracted and counted, the
    # same way the rules' own drops already are; a value on a match this run still carries is not subtracted and
    # still blocks.
    _now_matches = {r.get('match_key') for r in file_rows}
    _left_value = 0
    for _m in all_rows:
        if _m.get('match_key') in _now_matches:
            continue
        for _b in _m.get('broadcasts') or []:
            if _b.get('platform') and (_b.get('channel_kind') or '') not in FLOOR_KINDS_WITHOUT_ONE:
                _left_value += 1
    # 2026-12-15 (parent 15:35 Cairo): a platform this run does not carry stops being a refusal and becomes a
    # record. The source still names these values - read back on 2026-12-15 13:35Z through this lane's own
    # extractor, five of five pages returned `MBC \u0634\u0627\u0647\u062f` - so the drop is ours, and the guard that
    # names it was holding the whole file: 1208 rows stayed on an old screen while the six it refused over were
    # still on the source. A guard that blocks 1208 rows over 6 is the defect, twice over: the file is older than
    # the rows it protects, and the refusal taught people to skip red. The six are written on the file as
    # `not_carried_this_run` with their names, printed every cycle, and the guard refuses only for a value whose
    # match left the centre.
    #
    # This is a stopgap while the line that drops them is found, and it is visible on purpose: the record is in
    # match_channels.json itself, so /debug shows the names every cycle and a name cannot be lost quietly.
    _missing_now = platforms_not_carried(file_rows, prev_platform)
    _verdicts_now = getattr(platforms_not_carried, 'last_verdicts', {}) or {}
    _lost_now = [x for x in _missing_now if not x['match_left']]
    _not_carried = not_carried_marks(_lost_now, blocking)
    doc['not_carried_this_run'] = _not_carried
    floor = None if prev_value is None else prev_value - _dropped - _left_value - _not_carried['count']
    comparable = platform_value(file_rows, since=_window_start)
    # Owner 2026-12-16 19:20 (parent): name the entries on both sides. A refusal that cannot print what it counted
    # leaves the reader to guess whether a value moved or vanished, and today that guess held the file 7.5 hours.
    _prev_entries = prev_entries
    _now_entries = platform_entry_list(file_rows, since=_window_start)
    _prev_set, _now_set = set(_prev_entries), set(_now_entries)
    _gone = [x for x in _prev_entries if x not in _now_set]
    _new = [x for x in _now_entries if x not in _prev_set]
    print('platform entries: %d before, %d now, %d no longer counted, %d new'
          % (len(_prev_entries), len(_now_entries), len(_gone), len(_new)))
    for mk, ch, plat in _gone[:40]:
        print('  NO LONGER COUNTED %s channel=%s platform=%s' % (mk, ch or '-', plat))
    for mk, ch, plat in _new[:40]:
        print('  NEW %s channel=%s platform=%s' % (mk, ch or '-', plat))
    print('platform (the guard\'s basis, measured before the write): entries %d value %d null %d '
          '(value floor %s: %s on the file this run replaces, less %d the rules dropped, %d on fixtures that '
          'left the centre and %d not carried this run; this run %d on the same basis, terrestrial rows excluded)'
          % (entries, value, null, 'none' if floor is None else floor, prev_value, _dropped, _left_value,
             _not_carried['count'], comparable))
    # 2026-12-15 (parent): the three verdicts print on every run, not only when the guard refuses - a number a reader
    # only sees on a red run is a number nobody can trend.
    print('platform verdicts: %d lost | %d absent (never on this row) | %d respelled (value still on the row)'
          % (len(_lost_now),
             len(_verdicts_now.get('absent') or []), len(_verdicts_now.get('respelled') or [])))
    print('platform not carried this run: %d%s'
          % (_not_carried['count'],
             ' | ' + '; '.join('%s %s platform=%s (%s)' % (x['match_key'], x['identity'], x['platform'], x['how'])
                               for x in _not_carried['rows'][:25]) if _not_carried['rows'] else ' (none)'))
    _now_unidentified = platform_entries(file_rows, since=_window_start)[1]
    if _now_unidentified:
        print('platform entries with no identity: %d' % len(_now_unidentified))
        for _mk, _ch, _pl in _now_unidentified[:20]:
            print('  NO IDENTITY %s channel=%s platform=%s' % (_mk, _ch or '-', _pl))
    refusal = platform_refusal(entries, value, null, floor, comparable, ceiling=PLATFORM_LOST_CEILING,
                               unidentified=_now_unidentified)
    if refusal is None and floor is not None and comparable < floor:
        _doc = record_platform_loss(floor - comparable, floor, comparable, _lost_now, _verdicts_now.get('respelled'))
        print('platform lost within the ceiling: %d value(s) (%d -> %d, ceiling %d) recorded in health/channels_'
              'platform_lost.json%s' % (floor - comparable, floor, comparable, PLATFORM_LOST_CEILING,
                                        ' | ' + '; '.join('%s %s platform=%s' % (x.get('match_key'), x.get('identity'),
                                                                                 x.get('platform'))
                                                          for x in (_lost_now or [])[:10]) if _lost_now else ''))
    if refusal:
        # 2026-12-14 (parent): a refusal that cannot name its rows cannot be fixed. The rows are printed before the
        # refusal, and a value whose match has left this run is not a lost value - the fixture was not given to us.
        _missing = platforms_not_carried(file_rows, prev_platform)
        _left = [x for x in _missing if x['match_left']]
        _lost = [x for x in _missing if not x['match_left']]
        _verdicts = getattr(platforms_not_carried, 'last_verdicts', {}) or {}
        _absent, _respelled = _verdicts.get('absent') or [], _verdicts.get('respelled') or []
        if _missing or _absent or _respelled:
            print('platform verdicts: %d lost (blocks) | %d absent (this row never carried it) | %d respelled (the '
                  'value is still on the row under another spelling) | %d whose match left the centre'
                  % (len(_lost), len(_absent), len(_respelled), len(_left)))
            for x in _absent[:10]:
                print('  ABSENT   %s platform=%s' % (x['identity'], x['platform']))
            for x in _respelled[:10]:
                print('  RESPELLED %s %s platform=%s' % (x['match_key'], x['identity'], x['platform']))
            for x in _missing[:25]:
                print('  %s %s %s platform=%s' % ('MATCH-LEFT' if x['match_left'] else 'LOST',
                                                  x['match_key'], x['identity'], x['platform']))
        print(refusal)
        # Parent 2026-12-11: a run that refuses records the attempt, so a log with no identity can be read as "ran
        # and refused, here is why" instead of "never ran". Nothing is measured, so nothing is stamped.
        if write:
            merge_log_identity.note_attempt(LOG, 'refused', refusal)
        return 1
    print('platform filled from the alias table: %d (%d from platform_aliases) | platform would go empty on %d rows: recorded on %d TV rows, '
          'still blocking %d' % (filled, alias_filled, len(recorded) + len(blocking), len(recorded), len(blocking)))
    for k2 in recorded[:5]:
        print('platform dropped on a TV row', k2['match_key'], k2['channel'], k2['platform'])
    if blocking and write:
        # 2026-12-15 (parent 15:35 Cairo): this used to refuse the whole file. The values are named in
        # `not_carried_this_run` on the file itself now, printed above and shown on /debug every cycle, so the row
        # publishes without the platform and the loss is a line a reader can see rather than a lane standing still.
        for k2 in blocking[:25]:
            print('NOT CARRIED', k2['match_key'], k2['channel'], k2['platform'], k2['channel_kind'])
    # 2026-12-11: the names are counted from every row in the published file, the same rows the platform counts
    # above are measured on, so a name a hidden row carries cannot go unreported.
    unmapped = platform_unmapped(file_rows)
    if unmapped:
        # Owner 2026-12-10 (parent): every name, not the first five. A name the user sees on the card and no
        # platform can place is a question he asks himself, so it belongs in the report, not in a counter.
        print('platform unmapped (no alias, not guessed): %d record(s) on %d name(s) | %s'
              % (sum(unmapped.values()), len(unmapped),
                 ', '.join('%s=%d' % (n, c) for n, c in unmapped.items())))
    log = {'schema': 'channel-merge/1', 'run_at': now(),
           'platform_dropped_on_tv_rows': recorded[-100:],
           'platform_unmapped': unmapped,
           'platform_unmapped_records': sum(unmapped.values()),
           'rule': ('key is (platform, channel_id); a value one source carries and another does not is '
                    'confirmed; two different values are both kept as variants; no source name is written '
                    'into match_channels.json - attribution is here only'),
           'sources': health,
           'counts': {'merged_rows': merged_rows, 'disputed_rows': len(disputed), 'changes': len(changes),
                      'platform_entries': entries, 'platform_value': value, 'platform_null': null,
                      'channel_ids_filled_on_rows_no_merge_reaches': _ids_filled},
           'changes': (prev.get('changes') or [])[-200:] + changes}
    # Pipeline parent 2026-12-11: the same rule the centre builder runs, on this file's rows. Measured on the served
    # channels file: 27 rows named their own live key inside `rejected_legacy_keys`, 6 inside `legacy_keys`, and 29
    # carried `rekeyed_from` equal to their own key. A key a row sits on is not a dead key and not one it used to
    # have, and the merge is one of the two writers that publish these rows.
    _self_dropped = match_identity.drop_keys_a_row_calls_dead(file_rows)
    # 2026-12-11 (owner): the centre already settles a carried record whose own clock proves its value moved
    # (`build_match_center.settle_carried_sources`), and this file - the one the gate reads - did not. Seven rows
    # carried `kind: "restore"` beside a value from one read and a clock and zone from another, written by a repair
    # that no longer exists in the tree, and they sat here because nothing in this lane ever looked. One rule, one
    # implementation: the same function, imported, not a copy of it.
    from build_match_center import settle_carried_sources  # deferred: this module is imported by the centre's tests
    _settled = sum(1 for r in file_rows if isinstance(r, dict) and settle_carried_sources(r))
    if _settled:
        print('carried record settled from its own clock: %d row(s)' % _settled)
    _kinds = sum(kickoff_policy.stamp_zone_kind(r.get('kickoff_sources')) for r in file_rows if isinstance(r, dict))
    if _kinds:
        print('zone kind written from what the page said: %d block(s)' % _kinds)
    _no_zone = mark_reads_with_no_zone(file_rows)
    if _no_zone:
        print('a read that names no zone says so on the row: %d read(s)' % _no_zone)
    if _self_dropped:
        print('a row named its own live key as dead or as a legacy alias: %d row(s) cleared' % _self_dropped)
    # Pipeline parent 2026-12-11: every row leaves with the commentator state its evidence supports. Measured on
    # the file this run replaced: 735 of 1051 rows carried no state at all, so a card could not tell "not announced
    # yet" from "nobody looked".
    _box, _box_health = read_early_page_commentator_verdicts()
    _named = write_commentator_from_the_page(file_rows, _box)
    if _named:
        print('commentator from the page: %d row(s) took the name the page printed | %s'
              % (len(_named), ', '.join('%s=%s' % (n['match_key'], n['commentator_ar']) for n in _named[:5])))
    _comm = write_commentator_state(file_rows, early_verdicts, _box)
    log['commentator_state'] = {'before': _comm['before'], 'after': _comm['after'],
                                'changed': len(_comm['changed']),
                                'refused_announced_with_no_name': _comm['refused_announced'],
                                'named_but_not_carried': _comm['named_not_carried'],
                                'names_taken_from_the_page': _named,
                                'page_reads': _box_health.get('commentator_reads', 0),
                                'samples': _comm['changed'][:20]}
    print('commentator state: %d row(s) changed | before %s | after %s | a carried `announced` refused on %d row(s) '
          'with no name' % (len(_comm['changed']), fmt_states(_comm['before']), fmt_states(_comm['after']),
                            _comm['refused_announced']))
    if _box_health.get('ok'):
        print('commentator box: %d page(s) read | %d row(s) took the box\'s own state | %d page(s) named a '
              'commentator the row does not carry | %d verdict(s) with no read time, not written'
              % (_box_health.get('commentator_reads', 0), _comm['took_the_box'],
                 _comm['named_not_carried'], _box_health.get('verdict_with_no_time', 0)))
    # 2026-12-13 (parent): two sources naming two channels -> both values are published, none is preferred. The
    # evidence is `pipeline/channel_two_values.json`; this module is the only writer of match_channels.json, so the
    # layer module never writes the feed itself.
    try:
        import channel_two_values as _two_values  # noqa: PLC0415 - the layer module beside this one
        _tv = _two_values.apply_to_rows(file_rows, _two_values.load(_two_values.EVIDENCE, {}))
        log['channel_two_values'] = _tv
    except Exception as _e:  # noqa: BLE001 - a layer that cannot load must not stop the feed it explains
        print('channel two values: skipped (%r)' % (_e,))
        log['channel_two_values'] = {'error': repr(_e)}
    log['platform_carried_from_previous_file'] = {'count': len(_carried), 'rows': _carried}
    normalise_commentator_spellings(file_rows)
    # 2026-12-15 (parent): the two-values layer and the live-feed pair add rows AFTER the first fill ran, so a
    # channel named on one of them reached the file with no id - measured on the built file, `Starzplay Sport 1` on
    # three rows and `Thmanyah منصة ثمانية` on two, both names already in the registry as aliases. This fill is
    # idempotent and fill-only, so it runs once more after every pass that can add a row, and its count prints.
    _ids_late = fill_channel_ids_on_every_row(file_rows)
    if _ids_late:
        print('channel ids filled on rows a later pass added: %d' % _ids_late)
    # 2026-12-14 (parent): the last step before the write is the one that decides what the file says. A twin
    # created by a pass that ran after the collapse is still a twin in the served file.
    _dupes = drop_duplicate_channel_rows(file_rows)
    # prints on every run for the same reason as the carry line: 0 dropped is a number, not silence.
    print('duplicate channel rows dropped before the write: %d | %s'
          % (len(_dupes), ', '.join('%s=%s' % (x['channel_id'], x['dropped_channel']) for x in _dupes[:5]) or 'none'))
    log['duplicate_rows_dropped'] = {'count': len(_dupes), 'rows': _dupes}
    # 2026-12-15 (parent): `checked_at` has no writer here and rides along inside the file, reading hours behind the
    # file it sits in. `last_read_at` is the one time this file states, so the second field is removed at the writer
    # rather than left for a reader to trust.
    doc.pop('checked_at', None)
    # 2026-12-15 (parent): `checked_at` has no writer here and rides along inside the file, reading hours behind
    # the file it sits in. `last_read_at` is the one time this file states, so the second field is removed at the
    # writer rather than left for a reader to trust.
    doc.pop('checked_at', None)
    doc['matches'] = sorted(file_rows, key=lambda r: order.get(r.get('match_key'), len(order)))
    # Owner 2026-12-15 (parent 16:23): the owner's rule is Latin digits everywhere. The conversion is counted, not
    # swallowed: a figure that holds says the sources are stable, and a figure that grows says a new source is
    # sending Arabic-Indic digits. The font has no glyph for U+066B, so an unconverted one draws an empty box.
    _ld_strings, _ld_chars = latin_digits.latin_digits_everywhere(doc)
    _ld_left = latin_digits.arabic_indic_left(doc)
    print('latin_digits: %d text(s) converted, %d char(s), %d left' % (_ld_strings, _ld_chars, len(_ld_left)))
    if _ld_left:
        print('::error:: %d place(s) still carry an Arabic-Indic digit or separator: %s'
              % (len(_ld_left), ', '.join(p for p, _c in _ld_left[:5])))
        print('refusing to write match_channels.json: %d place(s) still carry an Arabic-Indic digit'
              % len(_ld_left))
        return 2
    if write:
        changed, stamp = feed_stamp.save_feed(MC, doc, scope={'merged': True, 'by': 'channel_merge',
                                                                     'dropped': _scope_hidden})
        # Parent 2026-12-11: the log names the file it measured, and it is stamped in the same step that writes the
        # file. The log used to carry only run_at, so a reader could not tell a log that described the served file
        # from one written two hours before another lane rewrote it.
        merge_log_identity.stamp(log, MC)
        json.dump(log, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', MC, '(version marker %s, %s) and' % (stamp, 'moved' if changed else 'unchanged'),
              LOG)
        # Pipeline parent 2026-12-11: the numbers a reader sees are the ones in the file that was written, read
        # back from it, not the variables this run carried. A count measured before the last steps that add
        # entries described a file that was never published (396/380 printed, 397/381 written).
        _raw = open(MC, 'rb').read()
        _e, _v, _n = platform_counts((json.loads(_raw.decode('utf-8')).get('matches') or []))
        print('file as written: %s | entries %d value %d null %d | sha256 %s'
              % (os.path.basename(MC), _e, _v, _n, hashlib.sha256(_raw).hexdigest()))
        print(merge_log_identity.verdict(log, MC)[1])
    return 0


if __name__ == '__main__':
    sys.exit(main())
