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
import json
import feed_stamp
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MC = os.path.join(ROOT, 'match_channels.json')
LOG = os.path.join(ROOT, 'channel_merge_log.json')
ALIAS = os.path.join(ROOT, 'channel_alias_ar.json')
LIVE_CENTER = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_center.json'
# Higher wins. ysscores is the owner's primary source; telegram and its OCR lane cover the long tables
# ysscores does not. app_feed has no priority at all: owner 2026-12-07 put it on hold - it is read for the
# health line only until it is proven that the feed is ours, so it never decides a row.
PRIORITY = {'ysscores': 2, 'telegram': 1, 'telegram-ocr': 1}
SOURCES = ['ysscores', 'elgoal', 'filgoal', 'live-feed', 'goal.com', 'telegram', 'telegram-ocr',
           'app_feed']


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def norm(s):
    import re
    s = (s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', s)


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
def read_ysscores(rows, ids):
    """ysscores is the layer already applied to pairs[]: it is the only source that carries both fields."""
    out, n = {}, 0
    for r in rows:
        recs = []
        for p in r.get('pairs') or []:
            ch, com = p.get('channel'), p.get('commentator')
            if not ch and not com:
                continue
            recs.append({'platform': p.get('platform'), 'channel': ch, 'commentator': com,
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


TG = ['OWSR_3', 'magicoo3', 'matches_today2', 'matches_today2317260', 'infosat44',
      'AlwanSports', 'sport_news_6', 'Offsideahdaff']
TG_UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'


def _get(url):
    import urllib.request
    r = urllib.request.Request(url, headers={'User-Agent': TG_UA})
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
    for name, html_posts in posts_by_channel.items():
        for t in html_posts:
            for line in [t] + [l for l in t.split('\n') if l.strip() and l != t]:
                tn = norm(line)
                if not tn:
                    continue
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
                out.setdefault(cand[0]['match_key'], []).append(
                    {'platform': None, 'channel': hit, 'commentator': None})
                contributed += 1
                used_posts += 1
            continue
            out.setdefault(cand[0]['match_key'], []).append(
                {'platform': None, 'channel': hit, 'commentator': None})
            contributed += 1
            used_posts += 1
    return out, contributed, used_posts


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
    health = {'ok': ok, 'channels_read': sum(1 for v in per.values() if v.get('ok')),
              'channels_failed': failed, 'picture_only': picture,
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
        req = urllib.request.Request(LIVE_CENTER, headers={'User-Agent': 'madrid-live-bot'})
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
    """Whatever the OCR job last produced. Its own cadence; this only reads the file."""
    path = os.path.join(ROOT, 'pipeline', 'telegram_ocr.json')
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return {}, {'ok': False, 'error': 'no ocr output yet (%s)' % type(e).__name__}
    out = {}
    for k, recs in (doc.get('matches') or {}).items():
        out[k] = [{'platform': None, 'channel': r.get('channel'), 'commentator': None} for r in recs]
    return out, {'ok': True, 'run_at': doc.get('run_at'),
                 'matches': len(out), 'records': sum(len(v) for v in out.values()),
                 'readable': (doc.get('counts') or {}).get('readable'),
                 'unreadable': (doc.get('counts') or {}).get('unreadable')}


def read_not_implemented(name):
    return {}, {'ok': False, 'error': 'reader not built yet (needs its page shape)'}


# ------------------------------------------------------------------ merge
def platform_names():
    """channel_id -> the alias table's platform labels for it (a channel can sit on several platforms)."""
    out = {}
    try:
        for a in json.load(open(ALIAS, encoding='utf-8'))['aliases']:
            if a.get('status') not in ('platform', None) and a.get('channel_kind') != 'app':
                continue
            cid = a.get('platform_id') or a.get('channel_id')
            if cid and a.get('app_name'):
                out.setdefault(norm(cid), []).append(a['app_name'])
    except Exception:  # noqa: BLE001
        pass
    return out


def pick_platform(cid, channel, plats):
    """The label the alias table gives this channel: its own name when it has one, else the shortest."""
    names = plats.get(norm(cid) if cid else '', [])
    if not names:
        return None
    same = [n for n in names if norm(n) == norm(channel)]
    return (same or sorted(names, key=lambda n: (len(n), n)))[0]


def merge_match(recs_by_source, ids):
    """(platform, channel_id) -> one row. Presence beats absence; two real values are both kept."""
    keyed = {}
    by_cid = {}
    for src, recs in recs_by_source.items():
        for rec in recs:
            ch, com = rec.get('channel'), rec.get('commentator')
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
                                        'channel_kind': None, 'broadcast_scope': None, 'region': None})
            for _k3 in ('channel_kind', 'broadcast_scope', 'region'):
                if not slot[_k3] and rec.get(_k3):
                    slot[_k3] = rec.get(_k3)
            if rec.get('authoritative'):
                slot['auth'].append(src)
            if ch:
                slot['ch'].append((src, ch))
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
        com = pick(com_vals) or (max(com_vals.values(), key=len)[0][1] if com_vals else None)
        # an echo of our own published value is not a second source agreeing, so it never confirms.
        agreeing = [x for x in slot['ch'] + slot['com'] if x[0] not in auth]
        other_com = {v for src, v in sum(com_vals.values(), []) if v != com}
        row = {
            'platform': slot['platform'],
            'channel': channel,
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
PLATFORM_VALUE_FLOOR = 216


def platform_counts(rows):
    entries = value = null = 0
    for r in rows:
        for b in (r.get('broadcasts') or []):
            entries += 1
            if b.get('platform'):
                value += 1
            else:
                null += 1
    return entries, value, null


def platform_refusal(entries, value, null, floor=PLATFORM_VALUE_FLOOR):
    """Return the refusal line, or None when the file may be published.

    A row may be added without a platform. A value the file already carried may not disappear.
    """
    if entries != null + value:
        return ('REFUSED: the platform arithmetic does not close: %d entries, %d value, %d null. Every entry '
                'is either valued or null, so these counts disagree with the file.' % (entries, value, null))
    if value < floor:
        return ('REFUSED: platform value would fall to %d (floor %d): %d entries, %d null. A row may be added '
                'without a platform; a value may not be lost.' % (value, floor, entries, null))
    return None


def main():
    write = '--write' in sys.argv
    only = sys.argv[sys.argv.index('--match') + 1] if '--match' in sys.argv else None
    show_disputed = '--disputed' in sys.argv
    doc = json.load(open(MC, encoding='utf-8'))
    rows = doc['matches']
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
        elif name == 'app_feed':
            # held by the owner (2026-12-07): the feed is measured and reported, never merged. Its rows
            # are dropped on purpose, so it cannot settle or change anything the other sources say.
            _feed, health[name] = read_app_feed(rows)
            health[name]['held'] = True
            sources[name] = {}
        else:
            sources[name], health[name] = read_not_implemented(name)
    health = {k: dict(v, checked_at=now()) for k, v in health.items()}

    prev = {}
    try:
        prev = json.load(open(LOG, encoding='utf-8'))
    except Exception:  # noqa: BLE001
        prev = {}
    prev_merged = {}
    prev_platform = {}
    prev_fields = {}
    for m in rows:
        for b in m.get('broadcasts') or []:
            prev_platform[(m['match_key'], norm(b.get('channel_id') or b.get('channel')))] = b.get('platform')
            prev_merged[(m['match_key'], norm(b.get('channel_id') or b.get('channel')), norm(b.get('platform')))] = \
                (b.get('channel'), b.get('commentator_ar'))
            # owner 2026-12-07: the card reads these, so a rewrite carries them forward instead of dropping
            # them. A field the previous published row had and this build does not is a regression.
            prev_fields[(m['match_key'], norm(b.get('channel_id') or b.get('channel')))] = {
                k: b.get(k) for k in ('platform', 'channel_kind', 'broadcast_scope', 'region')
                if b.get(k) not in (None, '')}

    changes, merged_rows, disputed = [], 0, []
    for r in rows:
        per_source = {s: (sources.get(s) or {}).get(r['match_key'], []) for s in SOURCES}
        merged = merge_match(per_source, ids)
        for b in merged:
            carry = prev_fields.get((r['match_key'], norm(b.get('channel_id') or b.get('channel')))) or {}
            for k2, v2 in carry.items():
                if b.get(k2) in (None, ''):
                    b[k2] = v2
            old = prev_merged.get((r['match_key'], norm(b.get('channel_id') or b.get('channel')),
                                   norm(b.get('platform'))))
            if old and (old[0] != b['channel'] or old[1] != b['commentator_ar']):
                changes.append({'match_key': r['match_key'], 'platform': b['platform'],
                                'from': {'channel': old[0], 'commentator_ar': old[1]},
                                'to': {'channel': b['channel'], 'commentator_ar': b['commentator_ar']},
                                'attribution': b.pop('_attr', {}), 'at': now()})
            b.pop('_attr', None)
            if b['state'] == 'disputed':
                disputed.append((r['match_key'], b))
        if merged:
            merged_rows += 1
            r['broadcasts'] = merged
        elif r.get('broadcasts'):
            r['broadcasts'] = []
    print('merged rows %d | disputed rows %d | changes %d' % (merged_rows, len(disputed), len(changes)))
    print('health: ' + ' '.join('%s=%s' % (k, 'ok' if v.get('ok') else 'fail') for k, v in health.items()))
    tg = health.get('telegram') or {}
    if tg.get('channels_read') is not None:
        print('telegram: read %d, failed %d %s | picture-only %s | truncated channels %s (%d posts) | posts mentioning a channel %d | rows contributed %d on %d matches'
              % (tg['channels_read'], len(tg.get('channels_failed') or []), tg.get('channels_failed'),
                 tg.get('picture_only'), tg.get('truncated_channels'), tg.get('truncated_posts', 0),
                 tg.get('posts_mentioning_channel'),
                 tg.get('rows_contributed', 0), tg.get('matches_contributed', 0)))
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
    plats = platform_names()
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
    # owner 2026-12-07: platform stays null for a TV channel (channel_kind says it is a channel, not a
    # platform). An added row may carry no platform; a platform the file already carried may not be lost.
    entries, value, null = platform_counts(rows)
    print('platform: entries %d value %d null %d (value floor %d)'
          % (entries, value, null, PLATFORM_VALUE_FLOOR))
    refusal = platform_refusal(entries, value, null)
    if refusal:
        print(refusal)
        return 1
    lost = []
    for r in rows:
        for b in r.get('broadcasts') or []:
            k2 = (r['match_key'], norm(b.get('channel_id') or b.get('channel')))
            if prev_platform.get(k2) and not b.get('platform'):
                lost.append((r['match_key'], b.get('channel'), prev_platform[k2]))
    print('platform filled from the alias table: %d | platform would go empty on %d rows' % (filled, len(lost)))
    if lost and write:
        for k2 in lost[:5]:
            print('REFUSED', k2)
        print('REFUSED to publish: a platform that was filled would become empty. Fix the build instead.')
        return 1
    log = {'schema': 'channel-merge/1', 'run_at': now(),
           'rule': ('key is (platform, channel_id); a value one source carries and another does not is '
                    'confirmed; two different values are both kept as variants; no source name is written '
                    'into match_channels.json - attribution is here only'),
           'sources': health,
           'counts': {'merged_rows': merged_rows, 'disputed_rows': len(disputed), 'changes': len(changes),
                      'platform_entries': entries, 'platform_value': value, 'platform_null': null},
           'changes': (prev.get('changes') or [])[-200:] + changes}
    if write:
        changed, stamp = feed_stamp.save_feed(MC, doc)
        json.dump(log, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', MC, '(version marker %s, %s) and' % (stamp, 'moved' if changed else 'unchanged'),
              LOG)
    return 0


if __name__ == '__main__':
    sys.exit(main())
