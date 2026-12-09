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
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
EVIDENCE = 'pipeline/channel_evidence.json'
PRE_READ_HOURS = 24.0
MAX_READS = 2
T = lambda s: html.unescape(re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', s))).strip()


class Stop(Exception):
    pass


def get(u):
    u = urllib.parse.quote(u, safe=":/?#[]@!$&'()*+,;=%")
    try:
        return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=20).read().decode('utf8')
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


def parse_channels(h):
    """Every channel the page prints, each with its own commentator.

    A one-channel match prints «القناة» and «المعلق» as two items; a two-channel match prints one row per
    channel (beIN and Al Kass, for instance), each with a different commentator. Both shapes are read so the
    second name is kept instead of lost. Nothing is invented: a row whose commentator cell is empty keeps
    commentator_ar=None.
    """
    out = []
    if 'match-info-item sub' in h:
        for m in ROW_SUB.finditer(h):
            out.append({'channel_ar': T(m.group(2)) or None, 'commentator_ar': T(m.group(3)) or None})
    else:
        ch, co = parse(h)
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


def main(argv=None, fetch=get, sleep=time.sleep):
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-pages', type=int, default=40)
    ap.add_argument('--pause', type=float, default=62)
    ap.add_argument('--now')
    ap.add_argument('--back-hours', type=float, default=3)
    ap.add_argument('--ahead-hours', type=float, default=30)
    a = ap.parse_args(argv)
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
    todo = []
    for r in live['rows']:
        if not r.get('source_url') or r.get('status') in ('postponed', 'cancelled'):
            continue
        k = pt(r['kickoff_utc'])
        if now - dt.timedelta(hours=a.back_hours) <= k <= now + dt.timedelta(hours=a.ahead_hours):
            todo.append((abs((k - now).total_seconds()), r))
    todo.sort(key=lambda x: x[0])
    # Owner 2026-12-09 (parent): a channel read inside the window arrives half an hour before kickoff, which is
    # too late for a screen that exists to say where to watch. A fixture that still has no channel is read ONCE
    # at kickoff -24h as well, and the window read still happens if that first read found nothing. Two reads per
    # fixture is the ceiling, and a fixture that already has a channel is never pre-read.
    _have = {mk for mk, _ in ev_rows}
    pre_read = []
    for r in live['rows']:
        if not r.get('source_url') or r.get('status') in ('postponed', 'cancelled'):
            continue
        k = pt(r['kickoff_utc'])
        if not (now + dt.timedelta(hours=PRE_READ_HOURS - 1) <= k <= now + dt.timedelta(hours=PRE_READ_HOURS + 1)):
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
    evidence_added = 0
    stopped = None
    for _, r in todo[:a.max_pages]:
        if reads.get(r['match_key'], 0) >= MAX_READS:
            continue
        if pages:
            sleep(a.pause)
        try:
            h = fetch(r['source_url'])
        except Stop as e:
            stopped = str(e)
            break
        pages += 1
        if not h:
            continue
        # Owner 2026-12-09 (parent): the run reads up to 40 pages an hour and used to record only one stamp for
        # the whole run, so no reader could tell whether any page had been read inside its own window - the
        # gate counted zero reads because nobody wrote them, not because nobody read. The stamp is the time of
        # THIS request, not the end of the run: a page read at 17:02 says 17:02. A row this run did not fetch
        # keeps the time of its last real read; nothing inherits a fresh stamp.
        read_stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        ch, co = parse(h)
        chans = parse_channels(h)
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
                'source_url': r['source_url'], 'read_at_utc': read_stamp,
                'kickoff_utc': r.get('kickoff_utc'),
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
                         top={'commentators_checked_at': stamp})
        guard.merge_rows(os.path.join(ROOT, 'match_center.json'), center.get('matches') or [],
                         ('commentator_ar', 'commentators', 'commentator_read_at_utc'),
                         top={'commentators_checked_at': stamp})
    if pages:
        os.makedirs(os.path.join(ROOT, os.path.dirname(EVIDENCE)), exist_ok=True)
        dump(EVIDENCE, {'schema': 'channel-evidence/1',
                        'note': ('Every channel the match page printed, with the page it was read from and the '
                                 'time of that read. The page prints القناة beside المعلق, so this lane was '
                                 'already reading the channel and dropping it whenever the row had none. '
                                 '`reads` counts page reads per fixture: the -24h read and the window read are '
                                 'two, and there is never a third.'),
                        'updated_at': stamp,
                        'channels': sorted(ev_rows.values(), key=lambda e: (e['match_key'], e['channel_ar'])),
                        'reads': reads})
    json.dump({'run_at': stamp, 'pages_fetched': pages, 'candidates': len(todo),
                                  'fields_changed': changed, 'stopped': stopped, 'changes': log,
                                  'channel_discrepancies_not_written': seen,
                                  'channel_evidence_added': evidence_added,
                                  'pre_read_candidates': len(pre_read),
                                  'reads_total': sum(reads.values())}, open(os.environ.get('COMMENTATOR_REPORT', '/tmp/commentator_run.json'), 'w'), ensure_ascii=False, indent=1)
    print('pages=%d candidates=%d changed=%d stopped=%s' % (pages, len(todo), changed, stopped))
    return 0


if __name__ == '__main__':
    sys.exit(main())
