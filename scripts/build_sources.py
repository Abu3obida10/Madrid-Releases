#!/usr/bin/env python3
"""sources.json: one file with the state of every source, for the sources screen.

Rules (parent 2026-12-08):
  * state is one of STATES (English, machine); state_ar is always Arabic.
  * age_min is computed from read_at_utc. When a file has no true source-read time, read_at_utc is its build stamp
    and the row says so: verified false with a verified_note. An unverified source is shown, with the reason beside it.
  * a source with no file in this repo is listed as unknown, never as ok.
  * off[] lists every source that is not published, with its reason.
"""
import datetime as dt
import json
import feed_stamp
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATES = ('ok', 'stale', 'degraded', 'refused', 'off', 'unknown')
STATE_AR = {'ok': 'تمام', 'stale': 'قديم', 'degraded': 'ناقص', 'refused': 'المصدر رافض الوصول', 'off': 'متوقف',
            'unknown': 'مش متأكد'}
BUILD_NOTE = 'وقت الملف هو وقت البناء مش وقت قراية المصدر، فمش متحقَّق إن المصدر اتقرا في الوقت ده'

# The per-source thresholds, in one place. They lived in build_match_satellite.py, whose builder no lane calls any
# more; the ages are computed here now, so the numbers live here and that module imports them instead of keeping a
# second copy.
SOURCE_STALE_AFTER_MINUTES = {'live-feed': 30, 'filgoal': 26 * 60, 'match_channels': None}


def jl(name):
    p = os.path.join(ROOT, name)
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return None


def parse(s):
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def newest(vals):
    ds = [x for x in (parse(v) for v in vals) if x]
    return max(ds) if ds else None


def newest_page_read(doc):
    """The newest `last_attempt_at` across the filgoal page records, or None.

    `data/filgoal_match_pages.json` records one attempt per page. It is the only clock filgoal has that moves: the
    entry in match_satellite.json carried 2026-12-05T02:05:35Z while 98 pages were read on 2026-12-11 alone.
    """
    best = None
    for rec in ((doc or {}).get('matches') or {}).values():
        stamp = str((rec or {}).get('last_attempt_at') or '').strip()
        if stamp and (best is None or stamp > best):
            best = stamp
    return best


def source_clocks():
    """{source: the stamp its own reader recorded}, read from the files that record the reads.

    2026-12-11 (parent): `match_satellite.json`'s `source_freshness` is a snapshot. It was last built
    2026-12-10T23:50:31Z and no lane runs that builder, so its `live-feed` entry carried `age_min: 0` forever and its
    `filgoal` entry carried a stamp nothing writes. An age is only true at the instant it is computed, so the ages are
    computed here, at render time, from each source's own clock.
    """
    out = {}
    out['filgoal'] = newest_page_read(jl(os.path.join('data', 'filgoal_match_pages.json')))
    sf = jl('sat_feeds.json') or {}
    out['live-feed'] = sf.get('read_at_utc') or sf.get('updated_at') or sf.get('generated_at')
    mc = jl('match_channels.json') or {}
    out['match_channels'] = mc.get('updated_at') or mc.get('updated')
    return out


def source_ages(now):
    """(rows by source, names past their threshold). Computed now, never read out of a file."""
    rows, stale = {}, []
    for name, stamp in source_clocks().items():
        then = parse(stamp)
        age = None if then is None else max(0, int((now - then).total_seconds() // 60))
        limit = SOURCE_STALE_AFTER_MINUTES.get(name)
        rows[name] = {'fetched_at_utc': stamp or 'unknown', 'age_min': age, 'stale_after_minutes': limit}
        if limit is not None and age is not None and age > limit:
            stale.append(name)
    return rows, sorted(stale)


def n_rows(d, key):
    v = d.get(key) if isinstance(d, dict) else None
    return len(v) if hasattr(v, '__len__') else None


# id, name_ar, file, stamp(d)->(time, true_read), rows key, limit minutes
def _stamp_key(*keys):
    def f(d):
        for k in keys:
            if d.get(k):
                return d[k]
        return None
    return f


def _standings(d):
    return newest(c.get('fetched_at') for c in (d.get('competitions') or {}).values() if isinstance(c, dict))


SPEC = [
    ('match_center', 'مركز المباريات', 'match_center.json', ('updated_at',), False, 'matches', 30),
    ('match_channels', 'القنوات الناقلة', 'match_channels.json', ('updated_at',), False, 'matches', 90),
    ('match_satellite', 'القمر الصناعي', 'match_satellite.json', ('livefeed_read_at_utc',), True, 'matches', 30),
    ('match_stats', 'إحصائيات المباريات', 'match_stats.json', ('updated_at',), False, 'matches', 120),
    ('match_scorers', 'الهدافون في المباريات', 'match_scorers.json', ('updated_at',), False, 'rows', 120),
    ('competition_standings', 'جداول البطولات', 'competition_standings.json', None, True, 'competitions', 180),
    ('competition_scorers', 'هدافو البطولات', 'competition_scorers.json', ('updated_at',), False, 'competitions', 360),
    ('expected_lineups', 'التشكيلات المتوقعة', 'expected_lineups.json', ('updated_at',), False, 'fixtures', 720),
    ('news', 'الأخبار', 'news.json', ('refreshed_at', 'updated_at'), False, 'items', 60),
    ('team_crests', 'شعارات الفرق', 'team_crests.json', ('checked_at',), True, 'teams', 10080),
    # 2026-12-10 (parent): the crests the screen draws are read from logos/provenance.json; this row
    # named crests_by_id.json, so the sources page described a file that is not the source of the logos.
    ('logos', 'اللوجوهات', 'logos/provenance.json', ('generated_at', 'updated_at'), False, 'channels', 10080),
    # 2026-12-10 (parent): three files the app reads had no row at all, so if one of them fell over the
    # sources page would not say. A row per file, in the shape the rest of this table uses.
    ('live_ticks', 'التحديثات الحية', 'live_ticks.json', ('updated_at',), False, 'matches', 30),
    ('player_names_ar', 'أسماء اللاعبين', 'player_names_ar.json', ('updated_at',), False, 'names', 720),
    ('update', 'تحديث البرنامج', 'update.json', ('updated_at', 'built_at'), False, None, 10080),
    ('channels_frequencies', 'ترددات القنوات', 'channels_frequencies.json', ('updated_at',), False, 'channels', 1440),
]
NO_FILE = [('quran', 'القرآن', 'ملف القرآن مش في الريبو ده ومفيش وقت قراية مسجَّل هنا'),
           ('adhkar', 'الأذكار', 'ملف الأذكار مش في الريبو ده ومفيش وقت قراية مسجَّل هنا'),
           ('weather', 'الطقس', 'مفيش ملف طقس في الريبو ده ومفيش وقت قراية مسجَّل هنا')]


def build(now=None, root=None):
    global ROOT
    if root:
        ROOT = root
    now = now or dt.datetime.now(dt.timezone.utc)
    out, off = [], []
    for sid, name, fn, keys, true_read, rows_key, limit in SPEC:
        d = jl(fn)
        row = {'id': sid, 'name_ar': name, 'kind': 'file', 'file': fn, 'state': 'unknown', 'state_ar': STATE_AR['unknown'],
               'detail': None, 'url': None, 'read_at_utc': None, 'age_min': None, 'rows': None, 'verified': False,
               'verified_note': None}
        if d is None:
            row['verified_note'] = 'الملف مش موجود أو مش بيتقرا'
            out.append(row)
            continue
        t = _standings(d) if sid == 'competition_standings' else parse(_stamp_key(*keys)(d))
        if rows_key:
            row['rows'] = n_rows(d, rows_key)
        if t is None:
            row['verified_note'] = 'مفيش وقت قراية في الملف'
        else:
            row['read_at_utc'] = t.strftime('%Y-%m-%dT%H:%M:%SZ')
            row['age_min'] = max(0, int((now - t).total_seconds() // 60))
            row['state'] = 'ok' if row['age_min'] <= limit else 'stale'
            if row['state'] == 'stale':
                row['detail'] = 'آخر قراية من %d دقيقة، والحد %d' % (row['age_min'], limit)
            row['verified'] = bool(true_read)
            row['verified_note'] = None if true_read else BUILD_NOTE
        if sid == 'match_satellite':
            # 2026-12-11 (parent): the alarm is computed here, from the clocks each source's own reader writes, and not
            # from `match_satellite.json`'s `source_freshness` - that block is a snapshot from the last build of a
            # builder no lane runs, so every age inside it is as old as that build. The block is still published for
            # display; nothing derives an alarm from it any more.
            ages, stale = source_ages(now)
            row['source_freshness'] = ages
            if stale:
                row['state'] = 'degraded'
                row['detail'] = 'مصادر قديمة: %s' % ', '.join(stale)
        row['state_ar'] = STATE_AR[row['state']]
        out.append(row)
    for sid, name, note in NO_FILE:
        out.append({'id': sid, 'name_ar': name, 'kind': 'external', 'file': None, 'state': 'unknown',
                    'state_ar': STATE_AR['unknown'], 'detail': None, 'url': None, 'read_at_utc': None, 'age_min': None,
                    'rows': None, 'verified': False, 'verified_note': note})
    news = jl('news.json') or {}
    for o in news.get('off') or []:
        off.append({'id': o.get('id'), 'name_ar': o.get('name_ar') or o.get('name'), 'reason': o.get('reason') or o.get('off_reason'),
                    'detail': o.get('detail'), 'url': o.get('url')})
    orph = os.path.join(ROOT, 'lineups_orphan')
    if os.path.isdir(orph):
        k = len([f for f in os.listdir(orph) if f.endswith('.json') and f != 'orphan_reason.json'])
        if k:
            off.append({'id': 'lineups_orphan', 'name_ar': 'تشكيلات متعزلة', 'reason': 'wrong_match_sheets_quarantined',
                        'detail': '%d ملف تشكيلة بتاع ماتش تاني، متعزل ومش مخدوم' % k, 'url': None})
    return {'generated_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'sources': out, 'off': off}


def main():
    doc = build()
    p = os.path.join(ROOT, 'sources.json')
    with open(p, 'w', encoding='utf-8') as f:
    # Owner 2026-12-19 (parent 21:56 EET): "الحارس اللي نزل النهاردة هو اللي موقّف المركز." The guard that refuses a
    # published file with no author landed before this writer named one, and this file is one of the three it named:
    # match_center.slim.json, match_goals.json, sources.json. The guard is right; the order was wrong. Written here,
    # from the commit the build started from, in the same shape save_feed writes.
        _sha, _state = feed_stamp.code_sha_and_state(ROOT)
        if _sha:
            doc['built_from_sha'] = _sha
            doc['built_from_sha_state'] = _state
        feed_stamp.stamp_generated(doc)
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('sources.json: %d sources, %d off' % (len(doc['sources']), len(doc['off'])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
