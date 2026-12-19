#!/usr/bin/env python3
"""Refresh ONLY commentator_ar (match_live.json rows, match_center.json matches). channel_ar is owned by the channels worker:
it is read and reported as a discrepancy in commentator_run.json, never written.

Source: the ysscores match page (static HTML, 'القناة' and 'المعلق' info items), same etiquette as live_job.py:
honest UA, ONE GET per page, 62 s apart, stop at once on 403/429. Nothing is guessed: a field the page does not
print is left exactly as it was (never nulled). Scores/status are owned by the scores worker and are not touched.
Usage: commentator_job.py [--max-pages N] [--pause SECONDS] [--now ISO] [--back-hours 3] [--ahead-hours 30]
"""
import argparse, datetime as dt, json, os, re, sys, time, html, urllib.parse, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import publish_guard as guard  # a published file is never written back older than the copy on disk
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from placeholder_values import not_a_placeholder  # «غير مدرج» is a sentence about absence, never a name
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
EVIDENCE = 'pipeline/channel_evidence.json'
APPLIED = os.environ.get('COMMENTATOR_APPLIED', '/tmp/commentator_applied.json')
# The fields this lane owns on the two shared files. Everything else on those rows - the score, the status,
# the goals, the fotmob ids the centre filled - belongs to another lane and is never written from here.
OWN_FIELDS = ('commentator_ar', 'commentators', 'commentator_read_at_utc')
CANDIDATES = 'pipeline/commentator_urls.json'
PRE_READ_HOURS = 24.0
MAX_READS = 2
T = lambda s: html.unescape(re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', s))).strip()


class Stop(Exception):
    pass


def get(u):
    u = urllib.parse.quote(u, safe=":/?#[]@!$&'()*+,;=%")
    try:
        return urllib.request.urlopen(urllib.request.Request(quote_url(u), headers={'User-Agent': UA}), timeout=20).read().decode('utf8')
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Stop('%s %s' % (e.code, u))
        return None
    except (urllib.error.URLError, OSError):
        return None


def parse(h):
    """-> (channel, commentator) as printed, None when absent."""
    def item(title):
        m = re.search(r'<div class="title">%s</div>\s*<div class="content">((?:(?!<div class="title">).)*?)</div>' % title, h, re.S)
        return (T(m.group(1)) or None) if m else None
    ch = item('القناة')
    co = item('المعلق')
    if co:
        co = re.sub(r'\s*,\s*', ' / ', co)
    return ch, co


ROW_SUB = re.compile(
    r'<div class="match-info-item sub">\s*<div class="title"><a[^>]*channel_id="(\d+)"[^>]*>(.*?)</a></div>'
    r'\s*<div class="content">(.*?)</div>', re.S)


def parse_channels(h, match_key=None):
    """Every channel the page prints, each with its own commentator.

    A one-channel match prints «القناة» and «المعلق» as two items; a two-channel match prints one row per
    channel (beIN and Al Kass, for instance), each with a different commentator. Both shapes are read so the
    second name is kept instead of lost. Nothing is invented: a row whose commentator cell is empty keeps
    commentator_ar=None.

    a cell that prints «غير مدرج» prints a sentence about absence, and this
    function was passing it on as a name - 12 rows of the served centre carried it inside `commentators`, where
    every counter and the card read it as a person. The word never leaves here: the entry keeps its channel and
    its commentator_ar is None, which is what the page actually said.
    """
    out = []
    if 'match-info-item sub' in h:
        for m in ROW_SUB.finditer(h):
            out.append({'channel_ar': T(m.group(2)) or None,
                        'commentator_ar': not_a_placeholder(T(m.group(3)))})
    else:
        ch, co = parse(h)
        co = not_a_placeholder(co)
        if ch or co:
            out.append({'channel_ar': ch, 'commentator_ar': co})
    seen, uniq = set(), []
    for x in out:
        k = (x['channel_ar'], x['commentator_ar'])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    return uniq


def load(p):
    with open(os.path.join(ROOT, p), encoding='utf8') as f:
        return json.load(f)


def dump(p, o):
    with open(os.path.join(ROOT, p), 'w', encoding='utf8') as f:
        json.dump(o, f, ensure_ascii=False, indent=1)


def pt(s):
    return dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)


FILL = os.path.join('pipeline', 'commentator_fill.json')
FILL_SCHEMA = 'commentator-fill/2'
BACKFILL = os.path.join('pipeline', 'commentator_backfill.json')
NOTE_NOT_ANNOUNCED = 'لسه ما اتعلنوش'
DISPLAY_NOT_ANNOUNCED = 'القناة والمعلق لسه ما اتعلنوش'


def _cairo(ts):
    """A kickoff as the reader of the file reads it: the clock in Cairo, not UTC."""
    try:
        from zoneinfo import ZoneInfo
        return pt(ts).astimezone(ZoneInfo('Africa/Cairo'))
    except (ValueError, TypeError, KeyError):
        return None


def fill_doc(center, live, keys, failed, stamp, ahead_hours, prev=None, backfill=None):
    """The fill, in the shape merge_channel_fill.load_commentator_notes reads: note_state and display.

    2026-12-10: the file on disk was generated_at 2026-12-07T19:18:32Z with window_hours 6 - every row in it
    describes a window that closed two days earlier - and nothing in the repo writes it, while the channels writer
    reads it every cycle as if it were today's. This lane is the one that opens the page, so this lane writes the
    file, out of the read it just made and nothing else: a row says announced only when the row carries a name.

    2026-12-10: the header carries two clocks, because one clock cannot say both things. generated_at is when the
    pages in this file were last read - it does not move in a cycle that read nothing, and with no previous file it
    is the newest read_at the rows carry. written_at is when the file was written, and moves every time. A field
    named generated_at that moved on a cycle with no read would call old rows fresh.
    """
    by_key = {}
    for m in center.get('matches') or []:
        if m.get('match_key'):
            by_key.setdefault(m['match_key'], {})['centre'] = m
    for r in live.get('rows') or []:
        if r.get('match_key'):
            by_key.setdefault(r['match_key'], {})['live'] = r
    rows = []
    named = 0
    for key in sorted(keys):
        rec = by_key.get(key) or {}
        src = rec.get('centre') or rec.get('live') or {}
        if not src:
            continue
        chans = [c for c in (src.get('commentators') or []) if isinstance(c, dict)]
        name = str(src.get('commentator_ar') or '').strip()
        page = str(src.get('source_url') or '').strip() or str(src.get('candidate_url') or '').strip() or None
        read_at = src.get('commentator_read_at_utc')
        ko = _cairo(src.get('kickoff_utc'))
        if key in failed:
            # a page nobody could open is not a page that had nothing to say
            state, note, display = 'lookup_failed', None, None
        elif name:
            state, note, display = 'announced', None, None
            named += 1
        else:
            state, note, display = 'not_published_yet', NOTE_NOT_ANNOUNCED, DISPLAY_NOT_ANNOUNCED
        sources = [{'name': 'ysscores', 'url': page, 'read_at': read_at}] if page else []
        rows.append({
            'match_key': key,
            'competition': src.get('competition_ar') or src.get('competition'),
            'home': src.get('home_ar') or src.get('home'),
            'away': src.get('away_ar') or src.get('away'),
            'kickoff_cairo': ko.strftime('%Y-%m-%d %H:%M') if ko else None,
            'read_window_cairo': ('%s-%s' % ((ko - dt.timedelta(minutes=30)).strftime('%H:%M'),
                                             (ko - dt.timedelta(minutes=10)).strftime('%H:%M'))) if ko else None,
            'state': state,
            'commentator_ar': name or None,
            'primary': chans[0] if chans else None,
            'secondary': chans[1:],
            'page_url': page,
            'centre_channel_state': (rec.get('centre') or {}).get('channel_state'),
            # two page reads are still one source, so this is true only when the row's own source list names two
            'confirmed_by_two_independent': len({s['name'] for s in sources}) > 1,
            'sources': sources,
            'read_at': read_at,
            'read_evidence': {'page_url': page, 'read_at': read_at, 'channel_rows': len(chans),
                              'commentator_named': bool(name), 'lane': 'commentator_job'},
            'display': display,
            'note_ar': note,
            'note_state': state,
        })
    # 2026-12-19 (parent 03:19, and measured again at 04:37): a rebuild that carries no state erases the one an
    # earlier read established. Nine rows whose page has no commentator field at all were corrected to
    # `source_page_has_no_field`, and the next cycle wrote `commentator_state: null` over them because this builder
    # only ever wrote `state` from the read it just made. A state the page does not produce is not a state this
    # cycle disproved: the row keeps the word it had, and a read that names a commentator still wins.
    _prev_rows = {r.get('match_key'): r for r in ((prev or {}).get('rows') or []) if isinstance(r, dict)}
    for row in rows:
        if str(row.get('state') or '') == 'announced' or row.get('commentator_state'):
            continue
        was = _prev_rows.get(row.get('match_key')) or {}
        if was.get('commentator_state'):
            row['commentator_state'] = was['commentator_state']
            if was.get('reason'):
                row['reason'] = was['reason']
    have = {r['match_key'] for r in rows}
    for key in sorted(backfill or {}):
        if key in have:
            continue
        rows.append(dict((backfill or {})[key]))
    rows.sort(key=lambda r: r['match_key'])
    named = sum(1 for r in rows if (r.get('commentator_ar') or '').strip())
    reads = [r['read_at'] for r in rows if r.get('read_at')]
    prev_gen = (prev or {}).get('generated_at') if isinstance(prev, dict) else None
    if any(r.get('read_at') == stamp for r in rows):
        generated_at = stamp           # this cycle opened a page
    elif prev_gen:
        generated_at = prev_gen        # this cycle read nothing: the rows are as old as they were
    elif reads:
        generated_at = max(reads)
    else:
        generated_at = None
    return {
        'schema': FILL_SCHEMA,
        'generated_at': generated_at,
        'written_at': stamp,
        'center_updated_at': center.get('updated_at'),
        'ahead_hours': ahead_hours,
        'note': ('One row per fixture this lane looked at in its own queue, written by the lane that opened the '
                 'page. note_ar is «لسه ما اتعلنوش» only when a page was read and named nobody; a page that could '
                 'not be read carries no note and state=lookup_failed, so a failure is never written as «not '
                 'announced». generated_at is when the pages in this file were last read and does not move in a '
                 'cycle that read nothing; written_at is when the file was written; each row carries its own '
                 'read_at, so a row carried from an earlier cycle shows its age beside fresh rows.'),
        'summary': {'rows': len(rows), 'named': named,
                    'failed': sum(1 for r in rows if r['state'] == 'lookup_failed')},
        'rows': rows,
    }


def read_fill(root=None):
    """The fill as it is on disk now, so a cycle that read nothing can keep its generated_at."""
    root = root or ROOT
    try:
        with open(os.path.join(root, FILL), encoding='utf8') as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError):
        return None


def read_backfill(root=None):
    """{match_key: row} from the committed backfill, or {} when there is none. A row this lane read itself wins."""
    root = root or ROOT
    try:
        with open(os.path.join(root, BACKFILL), encoding="utf8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {r["match_key"]: r for r in (doc.get("rows") or []) if isinstance(r, dict) and r.get("match_key")}


def write_fill(doc, root=None):
    root = root or ROOT
    path = os.path.join(root, FILL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return doc['summary']


def applied_doc(center, live, stamp):
    """What this run read, small enough to carry: one row per fixture it touched, its own fields only."""
    def rows_of(rows):
        out = []
        for r in rows or []:
            if not r.get('commentator_read_at_utc'):
                continue
            out.append(dict((k, r.get(k)) for k in ('match_key',) + OWN_FIELDS if r.get(k) is not None))
        return out
    return {'schema': 'commentator-applied/1', 'written_at': stamp,
            'rule': 'the reads this run made, field by field. A lost push race replays this onto the base that '
                    'won the race; it never puts an older copy of match_center.json or match_live.json back',
            'centre': rows_of(center.get('matches') or []), 'live': rows_of(live.get('rows') or [])}


def header_from_rows(rows):
    """The header a reader can trust: the newest per-row read stamp, and how many rows carry one.

    Pipeline parent 2026-12-11. Measured on the served files: `commentators_checked_at` said
    `2026-12-05T16:00:00Z` while the newest per-row `commentator_read_at_utc` was `2026-12-09T20:04Z` on
    match_live and `2026-12-10T11:28Z` on the centre - the header was a third fact, older than the data it
    claimed to summarise, and it is the number every lane and every guard reads. A header derived from the rows
    cannot say something the rows contradict, and carrying the coverage beside it stops "Dec 10" reading as
    "everything was checked": 103 rows carried a stamp out of 704 that name a commentator.

    `commentators_checked_at` is omitted when no row carries a stamp, so a write cannot replace a real stamp with
    a blank one.
    """
    stamps, named = [], 0
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        st = str(r.get('commentator_read_at_utc') or '').strip()
        if st:
            stamps.append(st)
        if str(r.get('commentator_ar') or '').strip():
            named += 1
    top = {'commentators_rows_read': len(stamps), 'commentators_rows_named': named}
    if stamps:
        top['commentators_checked_at'] = max(stamps)
    return top


def replay(path=None, root=None):
    """Owner 2026-12-09 (parent): a lost push race re-applies the reads, it does not restore the files.

    This lane's product is what its reads said about each fixture, not a copy of two files the centre and the
    live lane own. So the reads are merged onto the file as it is on disk right now: a newer updated_at, newer
    scores and the centre's filled team ids all survive, and only the three commentator fields move.
    """
    root = root or ROOT
    with open(path or APPLIED, encoding='utf-8') as f:
        doc = json.load(f)
    # 2026-12-11 (parent): the header is derived from the rows this replay carries, not from when the file
    # was written. A replay of old reads must not claim a check it never made.
    out = {}
    for name, block, list_key in (('match_center.json', 'centre', 'matches'),
                                  ('match_live.json', 'live', 'rows')):
        rows = doc.get(block) or []
        out[name] = guard.merge_rows(os.path.join(root, name), rows, OWN_FIELDS, list_key=list_key) if rows else 0
        # 2026-12-13 (parent): the header was derived from the rows this replay carried - two reads produced
        # `commentators_checked_at 2026-12-12T20:54:53Z` and `commentators_rows_read 2` on a file where 517
        # rows carry a stamp and the newest is 10:04:48Z. A header written from a subset claims a check the
        # file cannot support. It is derived here from the merged file itself, after the rows landed.
        path = os.path.join(root, name)
        if os.path.exists(path):
            fresh = guard.read_json(path)
            guard.merge_rows(path, [], (), top=header_from_rows(fresh.get(list_key) or []),
                             list_key=list_key)
    return out


def main(argv=None, fetch=get, sleep=time.sleep):
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-pages', type=int, default=40)
    ap.add_argument('--pause', type=float, default=62)
    ap.add_argument('--now')
    ap.add_argument('--back-hours', type=float, default=3)
    ap.add_argument('--ahead-hours', type=float, default=30)
    # Owner 2026-12-09 (parent): the push-race path in refresh-commentators.yml used to restore this lane's whole
    # copy of match_center.json on top of the newer base - it put updated_at back from 00:22:48Z to 23:46:29Z and
    # erased 561 rows of team ids 16 seconds after the centre published them. With this flag the race path reads
    # no page and writes nothing whole: it re-applies the reads onto the new base.
    ap.add_argument('--replay', nargs='?', const=APPLIED, default=None)
    a = ap.parse_args(argv)
    if a.replay:
        print('replay: %s' % json.dumps(replay(a.replay), ensure_ascii=False))
        return 0
    now = pt(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    live = load('match_live.json')
    center = load('match_center.json')
    cmap = {m['match_key']: m for m in center.get('matches', [])}
    # Owner 2026-12-09 (parent): the page prints «القناة» beside «المعلق», so this lane has always read the
    # channel - and dropped it, because it only ever logged a channel that CONTRADICTED the row. A row with no
    # channel at all lost what the page said in silence. Every channel the page prints is now written to
    # `pipeline/channel_evidence.json` with the page it came from and the time of that read, for the channel
    # lane to consume. Nothing here writes `channel_ar`: that field is the channel lane's.
    try:
        evidence_doc = load(EVIDENCE)
    except OSError:
        evidence_doc = {}
    ev_rows = {(e.get('match_key'), e.get('channel_ar')): e for e in (evidence_doc.get('channels') or [])
               if e.get('match_key') and e.get('channel_ar')}
    reads = dict(evidence_doc.get('reads') or {})
    # Owner 2026-12-09 (parent): the page a fixture may be read from lives in its own field. `source_url` means
    # this row WAS read from that page; a page prep resolved and nobody opened is a `candidate_url`, and writing
    # it into `source_url` would claim a read that never happened. Reading a candidate is the same one GET.
    try:
        cand_doc = load(CANDIDATES)
    except (OSError, ValueError):
        cand_doc = {}
    cands = cand_doc.get('matches') or {}

    def candidate_url(match_key):
        row = cands.get(match_key) or {}
        return (row.get('best') or '').strip()

    def page_url(r):
        return ((r.get('source_url') or '').strip() or (r.get('candidate_url') or '').strip()
                or candidate_url(r.get('match_key')))

    # Owner 2026-12-09 (parent): a row this lane cannot read used to leave by a silent `continue`, so a fixture
    # nobody read reached the card looking exactly like a fixture that was read and had nothing to say. The count
    # is per kickoff day and it is written where the coverage number is read.
    skipped = {}
    _skipped_keys = set()

    def skip_no_url(r):
        mk = r.get('match_key') or ''
        if mk in _skipped_keys:
            return
        _skipped_keys.add(mk)
        day = (r.get('kickoff_utc') or '')[:10] or 'no_kickoff'
        skipped[day] = skipped.get(day, 0) + 1

    def in_window(r):
        try:
            k = pt(r['kickoff_utc'])
        except (KeyError, TypeError, ValueError):
            return None
        if now - dt.timedelta(hours=a.back_hours) <= k <= now + dt.timedelta(hours=a.ahead_hours):
            return k
        return None

    todo = []
    # Owner 2026-12-09 (parent): a fixture with no announced kickoff has no kickoff window, so this lane never read
    # it - and `time_rejected_by_schedule` in the centre means exactly that: there is no time to open a window on,
    # not that the fixture is still to come. The page was therefore never asked, so a commentator that was
    # published stayed missing while the row looked like it was waiting its turn. Such a fixture is read on its own
    # date and on the day before, from the date the row carries. The read is recorded like any other one (`reads`
    # and the row's `commentator_read_at_utc`), which is what tells «لسه ماتعلنش» apart from «عمرنا ما سألنا».
    def date_window(r):
        if (r.get('kickoff_utc') or '').strip():
            return None
        day = str(r.get('date') or (r.get('match_key') or '')[:10])[:10]
        try:
            d0 = dt.datetime.strptime(day, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None
        if d0 in (now.date(), now.date() + dt.timedelta(days=1)):
            return dt.datetime.combine(d0, dt.time(12, 0), tzinfo=dt.timezone.utc)
        return None

    for r in live['rows']:
        if r.get('status') in ('postponed', 'cancelled'):
            continue
        k = in_window(r) or date_window(r)
        if k is None:
            continue
        if not page_url(r):
            skip_no_url(r)
            continue
        todo.append((abs((k - now).total_seconds()), r))
    # Owner 2026-12-09 (parent): this lane's queue was match_live.json's rows only, so a followed fixture the live
    # file does not carry was never read - and, because it was never in the queue, never counted as unread either.
    # A followed fixture inside the window with no commentator joins the queue; its page comes from the candidate
    # prep resolved, and a row with no page at all is counted in skipped_no_url instead of disappearing.
    _in_todo = {x[1]['match_key'] for x in todo}
    for r in center.get('matches') or []:
        mk = r.get('match_key')
        if not mk or mk in _in_todo or not r.get('followed'):
            continue
        if r.get('status') in ('postponed', 'cancelled'):
            continue
        if (r.get('commentator_ar') or '').strip():
            continue
        k = in_window(r) or date_window(r)
        if k is None:
            continue
        if not page_url(r):
            skip_no_url(r)
            continue
        todo.append((abs((k - now).total_seconds()), r))
        _in_todo.add(mk)
    todo.sort(key=lambda x: x[0])
    # Owner 2026-12-09 (parent): a channel read inside the window arrives half an hour before kickoff, which is
    # too late for a screen that exists to say where to watch. A fixture that still has no channel is read ONCE
    # at kickoff -24h as well, and the window read still happens if that first read found nothing. Two reads per
    # fixture is the ceiling, and a fixture that already has a channel is never pre-read.
    _have = {mk for mk, _ in ev_rows}
    pre_read = []
    for r in live['rows']:
        if r.get('status') in ('postponed', 'cancelled'):
            continue
        k = in_window(r)
        if k is None:
            continue
        if not (now + dt.timedelta(hours=PRE_READ_HOURS - 1) <= k <= now + dt.timedelta(hours=PRE_READ_HOURS + 1)):
            continue
        if not page_url(r):
            skip_no_url(r)
            continue
        if (r.get('channel_ar') or '').strip() or r['match_key'] in _have:
            continue
        if reads.get(r['match_key'], 0) >= MAX_READS:
            continue
        pre_read.append((abs((k - now).total_seconds()), r))
    _in_todo = {x[1]['match_key'] for x in todo}
    for item in sorted(pre_read, key=lambda x: x[0]):
        if item[1]['match_key'] not in _in_todo:
            todo.append(item)
            _in_todo.add(item[1]['match_key'])
    log, seen, changed, pages = [], [], 0, 0
    failed = set()
    evidence_added = 0
    stopped = None
    for _, r in todo[:a.max_pages]:
        if reads.get(r['match_key'], 0) >= MAX_READS:
            continue
        if pages:
            sleep(a.pause)
        _url = page_url(r)
        if not _url:
            skip_no_url(r)
            continue
        try:
            h = fetch(_url)
        except Stop as e:
            failed.add(r['match_key'])
            stopped = str(e)
            break
        pages += 1
        if not h:
            failed.add(r['match_key'])
            continue
        # Owner 2026-12-09 (parent): the run reads up to 40 pages an hour and used to record only one stamp for
        # the whole run, so no reader could tell whether any page had been read inside its own window - the
        # gate counted zero reads because nobody wrote them, not because nobody read. The stamp is the time of
        # THIS request, not the end of the run: a page read at 17:02 says 17:02. A row this run did not fetch
        # keeps the time of its last real read; nothing inherits a fresh stamp.
        read_stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        ch, co = parse(h)
        chans = parse_channels(h, match_key=r['match_key'])
        reads[r['match_key']] = reads.get(r['match_key'], 0) + 1
        for _c in (chans or []):
            _name = (_c.get('channel_ar') or '').strip()
            if not _name:
                continue
            _prev = ev_rows.get((r['match_key'], _name))
            if _prev and str(_prev.get('read_at_utc') or '') > read_stamp:
                continue
            ev_rows[(r['match_key'], _name)] = {
                'match_key': r['match_key'], 'channel_ar': _name,
                'commentator_ar': _c.get('commentator_ar'),
                'source_url': _url, 'read_at_utc': read_stamp,
                'kickoff_utc': r.get('kickoff_utc'),
                'window': 'kickoff' if (r.get('kickoff_utc') or '').strip() else 'date',
                'competition_ar': (cmap.get(r['match_key']) or {}).get('competition_ar')}
            evidence_added += 1
        # a column title read as a channel is not a discrepancy: on the two-channel markup the old parse()
        # returned «المعلق» as the channel, and logging that would put a fake conflict in the report.
        if ch and ch not in ('القناة', 'المعلق') and r.get('channel_ar') and r.get('channel_ar') != ch:
            seen.append({'match_key': r['match_key'], 'file_channel': r.get('channel_ar'), 'page_channel': ch})
        for tgt in (r, cmap.get(r['match_key'])):
            if tgt is None:
                continue
            tgt['commentator_read_at_utc'] = read_stamp
            if chans and tgt.get('commentators') != chans:
                log.append({'match_key': r['match_key'], 'field': 'commentators',
                            'old': tgt.get('commentators'), 'new': chans})
                tgt['commentators'] = chans
                changed += 1
            for key, val in (('commentator_ar', co),):
                if val and tgt.get(key) != val:
                    log.append({'match_key': r['match_key'], 'field': key, 'old': tgt.get(key), 'new': val})
                    tgt[key] = val
                    changed += 1
    stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    # A run that read pages says so even when every field already agreed. A stamp that only moves on a change
    # reads as «nobody has looked since the last change», which is not what happened.
    if changed or pages:
        # Owner 2026-12-09 (parent): this run reads pages for up to an hour, so the two documents loaded at the
        # top of it are stale by the time it writes. Commit a0eeae4f5 dumped those snapshots whole and put
        # match_center.json's updated_at back from 22:19:12Z to 21:40:15Z, turning twelve finished fixtures back
        # to live on the wire. So re-read both files here and write ONLY the fields this lane owns: the centre's
        # scores, status and goals_state are somebody else's and are taken from the copy on disk, not from ours.
        guard.merge_rows(os.path.join(ROOT, 'match_live.json'), live.get('rows') or [],
                         ('commentator_ar', 'commentators', 'commentator_read_at_utc'),
                         top=header_from_rows(live.get('rows') or []))
        guard.merge_rows(os.path.join(ROOT, 'match_center.json'), center.get('matches') or [],
                         OWN_FIELDS,
                         top=header_from_rows(center.get('matches') or []))
        # Owner 2026-12-09 (parent): what was read is kept apart from the files it was written to, so a lost
        # push race can re-apply it on the winning base instead of putting an older copy of the centre back.
        with open(APPLIED, 'w', encoding='utf-8') as _f:
            json.dump(applied_doc(center, live, stamp), _f, ensure_ascii=False, indent=1)
    skipped_total = sum(skipped.values())
    # Owner 2026-12-09 (parent): a run that read nothing because it had no page to read is a result, not silence.
    # The file is written when there is something to say - pages read, or fixtures the lane could not open - so an
    # hour with neither leaves the copy on disk alone instead of committing the same numbers again.
    if todo or failed:
        # 2026-12-10: the fill is this lane's product and nothing wrote it. It is written whenever this run had a
        # queue at all - not only when a page was fetched - because the merge that consumes it runs in this same job
        # a step later: a run that read nothing still has to say which fixtures it looked at and what it knows.
        _fill = write_fill(fill_doc(center, live, {r['match_key'] for _, r in todo} | failed, failed, stamp,
                                    a.ahead_hours, prev=read_fill(), backfill=read_backfill()))
        print('commentator fill: %d rows, %d named, %d lookup_failed' % (_fill['rows'], _fill['named'], _fill['failed']))
    if pages or skipped_total:
        os.makedirs(os.path.join(ROOT, os.path.dirname(EVIDENCE)), exist_ok=True)
        dump(EVIDENCE, {'schema': 'channel-evidence/1',
                        'note': ('Every channel the match page printed, with the page it was read from and the '
                                 'time of that read. The page prints القناة beside المعلق, so this lane was '
                                 'already reading the channel and dropping it whenever the row had none. '
                                 '`reads` counts page reads per fixture: the -24h read and the window read are '
                                 'two, and there is never a third.'),
                        'updated_at': stamp,
                        'channels': sorted(ev_rows.values(), key=lambda e: (e['match_key'], e['channel_ar'])),
                        'reads': reads,
                        'skipped_no_url': {
                            'days': dict(sorted(skipped.items())),
                            'total': skipped_total,
                            'run_at_utc': stamp,
                            'note': ('Fixtures inside this lane window that have no page at all to read, by '
                                     'kickoff date. These are not "no commentator announced" - they are "nobody '
                                     'read this fixture" - and a coverage number that counts them as announced '
                                     'is measuring itself.')}})
    json.dump({'run_at': stamp, 'pages_fetched': pages, 'candidates': len(todo),
                                  'fields_changed': changed, 'stopped': stopped, 'changes': log,
                                  'channel_discrepancies_not_written': seen,
                                  'channel_evidence_added': evidence_added,
                                  'pre_read_candidates': len(pre_read),
                                  'skipped_no_url': skipped_total,
                                  'skipped_no_url_by_day': skipped,
                                  'reads_total': sum(reads.values())}, open(os.environ.get('COMMENTATOR_REPORT', '/tmp/commentator_run.json'), 'w'), ensure_ascii=False, indent=1)
    print('pages=%d candidates=%d changed=%d skipped_no_url=%d stopped=%s'
          % (pages, len(todo), changed, skipped_total, stopped))
    return 0


if __name__ == '__main__':
    sys.exit(main())
