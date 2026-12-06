#!/usr/bin/env python3
"""Fill match channels and commentators from the ysscores match page.

Why this source: the ysscores per-match page (/ar/match/<id>/x) server-renders a
"معلومات اللقاء" block that names the broadcaster, the commentator, the stadium and the
referee. Verified 2026-12-06 00:47Z on two pages from two competitions that the goal.com/ar
daily table does not cover at all (Ajax-Utrecht -> "دبي الرياضية 1" / "أحمد العبيدلي";
Erzurumspor-Kocaelispor -> "beIN Sports HD 2 TR" / "غير مدرج").

Rules this script follows:
  * one GET per page, 62 s apart (the data owners' rule for ysscores), honest UA;
  * nothing is invented: a row gets a channel only when the page names one, copied verbatim
    with its source; a placeholder ("غير مدرج", "غير متوفر") becomes null, never a value;
  * it writes channel_ys_layer.json ONLY. match_channels.json is written by one lane
    (refresh_channels.py + --apply here, run by the publisher), so the scheduled Action
    that fills this layer is never a second writer on the published file.

Usage:
  ys_channel_layer.py --max-pages 14      refresh the layer for upcoming fixtures
  ys_channel_layer.py --apply             merge the layer into match_channels.json (no network)
  ys_channel_layer.py --dry-run           print what would be fetched / applied
"""
import datetime as dt
import difflib
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# MR_ROOT lets the publisher lane run this from /downloads against the checked-out tree in /tmp/mr,
# where git reset --hard origin/main has just brought the newest layer and match_channels.json.
CHANNELS = os.path.join(ROOT, 'match_channels.json')
LAYER = os.path.join(ROOT, 'channel_ys_layer.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
BASE = 'https://www.ysscores.com'
TODAY_PAGES = ['/ar/today_matches', '/ar/tomorrow_matches']
GAP = 62          # seconds between two ysscores GETs
PLACEHOLDERS = ('غير مدرج', 'غير متوفر', 'غير معروف', 'غير محدد', 'لا يوجد', 'بدون معلق', '-')
LOOKBACK_H = 2    # keep filling rows whose kickoff just passed
LOOKAHEAD_H = 40  # and the next day and a half
REFRESH_H = 6     # re-check a page at most this often when it named no channel yet
SOON_H = 12       # ... but every run once the match is this close


def now():
    return dt.datetime.now(dt.timezone.utc)


def stamp(d=None):
    return (d or now()).strftime('%Y-%m-%dT%H:%M:%SZ')


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    with urllib.request.urlopen(req, timeout=35) as r:
        return r.read().decode('utf-8', 'replace')


def flat(page):
    """Page -> one pipe-separated line of visible text (scripts and tags removed)."""
    t = re.sub(r'<script.*?</script>|<style.*?</style>', '', page, flags=re.S)
    t = re.sub(r'<[^>]+>', ' | ', t)
    t = html.unescape(re.sub(r'\s+', ' ', t))
    return re.sub(r'(\s*\|\s*)+', ' | ', t)


def clean(v):
    v = (v or '').strip(' |')
    if not v or any(p in v for p in PLACEHOLDERS):
        return None
    return re.sub(r'\s+', ' ', v)


def extract(page):
    """channel / commentator / stadium / referee from a match page, or {} when absent."""
    t = flat(page)
    out = {}
    m = re.search(r'القناة \| ([^|]{2,70}?) \| المعلق \| ([^|]{2,70}?)( \||$)', t)
    if m:
        out['channel'], out['commentator'] = clean(m.group(1)), clean(m.group(2))
    else:
        m = re.search(r'القناة \| ([^|]{2,70}?)( \||$)', t)
        if m:
            out['channel'] = clean(m.group(1))
        m = re.search(r'المعلق \| ([^|]{2,70}?)( \||$)', t)
        if m:
            out['commentator'] = clean(m.group(1))
    for label, key in (('ملعب المباراة', 'stadium'), ('الحكم', 'referee')):
        m = re.search(label + r' \| ([^|]{2,70}?)( \||$)', t)
        if m:
            out[key] = clean(m.group(1))
    return {k: v for k, v in out.items() if v}


def norm(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    s = re.sub(r'\b(سبور|الرياضي|نادي|فريق|كلوب|sc|fc)\b', '', s, flags=re.I)
    return re.sub(r'[^\w]+', '', s.lower())


def ys_index(need_tomorrow=True, gap=GAP):
    """{match_id: (home, away)} from the day pages we actually need, one GET each."""
    idx = {}
    pages = TODAY_PAGES if need_tomorrow else TODAY_PAGES[:1]
    for path in pages:
        try:
            page = get(BASE + path)
        except Exception as e:
            print('day page %s failed: %s' % (path, e))
            continue
        n0 = len(idx)
        for mid, _slug, h, a in re.findall(
                r'href="https://www\.ysscores\.com/ar/match/(\d+)/([^"]+)"[^>]*home_name="([^"]*)"\s+away_name="([^"]*)"',
                page, re.S):
            idx[mid] = (html.unescape(h), html.unescape(a))
        print('day page %s: +%d fixtures (%d total)' % (path, len(idx) - n0, len(idx)))
        time.sleep(gap)
    return idx


def best_match(home, away, idx):
    """(score, match_id, swapped) for the closest ys fixture, or (0, None, False)."""
    nh, na = norm(home), norm(away)
    best = (0.0, None, False)
    for mid, (yh, ya) in idx.items():
        same = difflib.SequenceMatcher(None, nh, norm(yh)).ratio() + difflib.SequenceMatcher(None, na, norm(ya)).ratio()
        swap = difflib.SequenceMatcher(None, nh, norm(ya)).ratio() + difflib.SequenceMatcher(None, na, norm(yh)).ratio()
        if max(same, swap) > best[0]:
            best = (max(same, swap), mid, swap > same)
    return best


def kickoff(row):
    try:
        return dt.datetime.strptime(row['kickoff_utc'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def has_channel(row):
    return any((p.get('channel') or '').strip() for p in (row.get('pairs') or []))


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except OSError:
        return default


def write(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def fetch(args):
    max_pages = int(args.get('--max-pages', '14'))
    dry = '--dry-run' in args
    pub = load(CHANNELS, None)
    if not pub or 'matches' not in pub:
        sys.exit('match_channels.json not found next to this script')
    layer = load(LAYER, {'schema': 1, 'matches': []})
    have = {r['match_key']: r for r in layer.get('matches', [])}

    t0 = now()
    todo = []
    for row in pub['matches']:
        k = kickoff(row)
        if not k or not (t0 - dt.timedelta(hours=LOOKBACK_H) <= k <= t0 + dt.timedelta(hours=LOOKAHEAD_H)):
            continue
        if has_channel(row):
            continue
        prev = have.get(row.get('match_key'))
        if prev:
            fetched = prev.get('fetched_at')
            try:
                age_h = (t0 - dt.datetime.strptime(fetched, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)).total_seconds() / 3600
            except Exception:
                age_h = 99
            close = k - t0 < dt.timedelta(hours=SOON_H)
            if prev.get('channel') or (age_h < REFRESH_H and not close):
                continue
        todo.append((k, row))
    todo.sort(key=lambda x: x[0])
    print('targets without a channel in the window: %d (this run: %d)' % (len(todo), min(len(todo), max_pages)))
    if not todo:
        return 0

    need_tomorrow = any(k.date() > t0.date() for k, _ in todo[:max_pages])
    gap = float(args.get('--gap', GAP))
    idx = ys_index(need_tomorrow, gap)
    if not idx:
        print('no ys fixtures parsed - nothing fetched, layer unchanged')
        return 0

    got = 0
    for i, (k, row) in enumerate(todo[:max_pages]):
        home = row.get('home_name_ar') or row.get('home')
        away = row.get('away_name_ar') or row.get('away')
        score, mid, swapped = best_match(home, away, idx)
        if not mid or score < 1.35:
            print('  no ys fixture for %s - %s (best %.2f) - left empty' % (home, away, score))
            continue
        url = '%s/ar/match/%s/x' % (BASE, mid)
        if dry:
            print('  WOULD GET %s  (%s - %s, score %.2f)' % (url, home, away, score))
            continue
        if got:
            time.sleep(gap)
        try:
            page = get(url)
        except Exception as e:
            print('  GET failed %s: %s' % (url, e))
            continue
        got += 1
        info = extract(page)
        rec = {'match_key': row.get('match_key'), 'ys_match_id': mid, 'url': url,
               'home': home, 'away': away, 'competition': row.get('competition'),
               'kickoff_utc': row.get('kickoff_utc'), 'fetched_at': stamp(),
               'source': 'ysscores', 'match_score': round(score, 2), 'home_away_swapped': swapped}
        rec.update(info)
        rec['channel_state'] = 'listed' if info.get('channel') else 'not_listed'
        have[row['match_key']] = rec
        print('  %-30s %-24s channel=%s commentator=%s' % (
            (home + ' - ' + away)[:30], (row.get('competition') or '')[:24],
            info.get('channel'), info.get('commentator')))

    if dry:
        return 0
    layer['matches'] = sorted(have.values(), key=lambda r: (r.get('kickoff_utc') or '', r.get('match_key') or ''))
    layer['schema'] = 1
    layer['updated'] = stamp()
    layer['source'] = 'ysscores match pages (/ar/match/<id>/x), "معلومات اللقاء" block'
    layer['note'] = ('Channel/commentator layer for match_channels.json. One GET per match page, 62 s apart. '
                     'A row carries only what the page named; placeholders became null. Applied into '
                     'match_channels.json by this script --apply, never by the Action that fills it.')
    layer['counts'] = {'rows': len(layer['matches']),
                       'with_channel': sum(1 for r in layer['matches'] if r.get('channel')),
                       'with_commentator': sum(1 for r in layer['matches'] if r.get('commentator'))}
    write(LAYER, layer)
    print('layer written: %d rows, %d with a channel, %d with a commentator' % (
        layer['counts']['rows'], layer['counts']['with_channel'], layer['counts']['with_commentator']))
    return 0


def chan_id(c):
    t = (c or '').lower()
    t = re.sub(r'\bbe ?in\b|\bbein\b|بي إن|بي ان|بى إن', 'bein', t)
    t = t.replace('سبورت', 'sports').replace('إتش دي', 'hd')
    return re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', t).strip()


def apply_layer(args):
    dry = '--dry-run' in args
    pub = load(CHANNELS, None)
    layer = load(LAYER, None)
    if not pub or 'matches' not in pub:
        sys.exit('match_channels.json not found')
    if not layer or not layer.get('matches'):
        print('no layer rows to apply')
        return 0
    by_key = {r.get('match_key'): r for r in pub['matches']}
    added = pairs_added = comm_added = 0
    for rec in layer['matches']:
        row = by_key.get(rec.get('match_key'))
        if row is None:
            continue
        changed = False
        ch, cm = rec.get('channel'), rec.get('commentator')
        if ch:
            ids = {chan_id(p.get('channel')) for p in (row.get('pairs') or [])}
            if chan_id(ch) not in ids:
                row.setdefault('pairs', []).append({
                    'channel': ch, 'commentator': cm or None,
                    'sources': ['ysscores'], 'platform': None,
                    'tags': [{'origin': 'ys', 'source': 'ysscores'}],
                    'origin': 'ys', 'origin_set': ['ys'],
                    'source_label': 'ysscores.com', 'channel_id': chan_id(ch)})
                pairs_added += 1
                changed = True
            elif cm:
                for p in row['pairs']:
                    if chan_id(p.get('channel')) == chan_id(ch) and not p.get('commentator'):
                        p['commentator'] = cm
                        comm_added += 1
                        changed = True
                        break
        if changed:
            origins = set()
            for p in row.get('pairs') or []:
                origins.update(p.get('origin_set') or [p.get('origin')] if p.get('origin') else [])
            row['status'] = 'confirmed' if len(origins) >= 2 else 'single-source'
            row['channel_state'] = 'listed'
            row['channel_note'] = 'ysscores match page %s (fetched %s)' % (rec.get('ys_match_id'), rec.get('fetched_at'))
            if any(p.get('commentator') for p in row.get('pairs') or []):
                row['commentator_state'] = 'announced'
            added += 1
    if not added:
        print('layer already applied - no change')
        return 0
    if dry:
        print('WOULD apply: %d rows, %d pairs, %d commentators' % (added, pairs_added, comm_added))
        return 0
    pub['updated'] = stamp()
    write(CHANNELS, pub)
    print('applied: %d rows, %d channel pairs, %d commentators' % (added, pairs_added, comm_added))
    return 0


def main():
    args = dict()
    mode = 'fetch'
    i = 1
    while i < len(sys.argv):
        a = sys.argv[i]
        if a == '--apply':
            mode = 'apply'
        elif a.startswith('--') and a in ('--max-pages', '--gap'):
            i += 1
            args[a] = sys.argv[i]
        else:
            args[a] = True
        i += 1
    return apply_layer(args) if mode == 'apply' else fetch(args)


if __name__ == '__main__':
    sys.exit(main())
