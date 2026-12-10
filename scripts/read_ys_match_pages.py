#!/usr/bin/env python3
"""Read the ysscores match pages and write `ys_match_page.json`, one page at a time, each with its own stamp.

Why this exists (parent, 2026-12-10 14:56): `ys_match_page.json` had four readers in this repo and no writer. Its 222
pages carried one stamp for the whole file (`generated_at` 2026-12-06T01:11:48Z), so every referee, round and stadium
the centre drew out of it was exactly as old as that file and nobody could refresh a single page. The fresher page
stores do not overlap it - `data/ys_probe_pages.json` shares 0 of its page ids and `channel_ys_layer.json` shares 2 of
222 - so the only way those pages get younger is to read them again.

What it does, and what it refuses to do:
  * one GET per page, `--delay` seconds apart (default 3), never two at once;
  * the fields the page states are written per page: comp, round, stadium, referee. A field the read did not produce
    keeps the value the page already had - this script never empties a field and never invents one;
  * each page carries `read_at_utc` = the moment it was read, so the age of a value is the age of its own read, not
    of the file (build_match_center.load_ys_match_pages reads that stamp);
  * it STOPS on 403, 429, a challenge page, or five failures in a row, writes what it has, and says how many pages
    came back 200. It does not retry a blocked request, change identity, or route around a block.

Usage:
  read_ys_match_pages.py                     # refresh the pages whose read is older than --max-age-days
  read_ys_match_pages.py --limit 30          # at most 30 pages this run (resumable)
  read_ys_match_pages.py --pages 123 456     # named page ids only
  read_ys_match_pages.py --dry-run           # print the order it would read, fetch nothing

Exit: 0 read everything it planned, 2 nothing to do, 3 stopped on a block, 4 stopped on repeated errors.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, 'ys_match_page.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
URL = 'https://www.ysscores.com/ar/match/%s/x'
UA = 'MadridTV-personal-app (+https://madrid-live.mostafahassan1582000.workers.dev)'
BLOCK_STATUS = (403, 429)
CHALLENGE_WORDS = ('captcha', 'cf-challenge', 'just a moment', 'access denied', 'are you a robot',
                   'unusual traffic')


def now_utc():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_at(at):
    for fmt in ('%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%dT%H:%M:%S.%fZ'):
        try:
            return datetime.datetime.strptime(at, fmt)
        except (TypeError, ValueError):
            continue
    return None


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _text(html, pattern):
    m = re.search(pattern, html, re.S)
    if not m:
        return None
    v = re.sub(r'<[^>]+>', ' ', m.group(1))
    v = re.sub(r'\s+', ' ', v).strip()
    return v or None


def _after_label(html, label):
    """The text of the first anchor that follows a labelled block: <div class="title">label</div> ... <a>text</a>."""
    i = html.find(label)
    if i < 0:
        return None
    m = re.search(r'<a\b[^>]*>(.*?)</a>', html[i:i + 1200], re.S)
    if not m:
        return None
    v = re.sub(r'<[^>]+>', ' ', m.group(1))
    return re.sub(r'\s+', ' ', v).strip() or None


def recount(doc):
    """The summary block is counted from the pages on every write, never carried over.

    Pipeline parent 2026-12-10 (15:23): the file arrived with `counts: {pages: 222, with_stadium: 129,
    with_referee: 74, with_pairs: 146}` while the pages underneath carried 219 stadiums and 154 referees - the block
    described an older read of the same file, which is the same defect as a label naming a read that never happened.
    Nothing reads it; a number that is wrong on its own file is still a number that will be believed.
    """
    pages = doc.get('pages') or {}

    def carries(field):
        return sum(1 for v in pages.values()
                   if isinstance(v, dict) and v.get(field) not in (None, '', [], {}))

    doc['counts'] = {'pages': len(pages), 'with_stadium': carries('stadium'),
                     'with_referee': carries('referee'), 'with_pairs': carries('pairs')}
    return doc['counts']


def parse_page(html):
    """What the page states, in the shape ys_match_page.json holds: comp, round, stadium, referee, pairs."""
    out = {
        'comp': _text(html, r'class="mm-league-name"[^>]*>(.*?)</span>'),
        'round': _text(html, r'class="mm-league-round"[^>]*>(.*?)</span>'),
        'stadium': _after_label(html, 'ملعب المباراة'),
        'referee': _text(html, r'class="match-info-referees__name"[^>]*>(.*?)</a>'),
    }
    return {k: v for k, v in out.items() if v}


def read_one(page_id, timeout):
    req = urllib.request.Request(URL % page_id, headers={'User-Agent': UA, 'Accept-Language': 'ar'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode('utf-8', 'replace')


def targets_in_order(pages, centre_rows, max_age_days):
    """Pages to read, most useful first: the ones behind the most drawn cells, then the oldest read."""
    uses = {}
    for rec in centre_rows:
        for key, val in rec.items():
            if not key.endswith('_provenance') or not isinstance(val, dict):
                continue
            label = str(val.get('source_label') or '')
            m = re.match(r'ys_match_page\.json#(\S+)', label)
            if m:
                uses[m.group(1)] = uses.get(m.group(1), 0) + 1
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=max_age_days)
    out = []
    for pid, page in pages.items():
        at = parse_at((page or {}).get('read_at_utc'))
        if at and at >= cutoff:
            continue
        out.append((-uses.get(str(pid), 0), at or datetime.datetime(1970, 1, 1), str(pid)))
    return [pid for _u, _a, pid in sorted(out)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', nargs='*', default=None, help='page ids to read (default: every stale page)')
    ap.add_argument('--limit', type=int, default=0, help='stop after N pages (0 = no limit)')
    ap.add_argument('--delay', type=float, default=3.0, help='seconds between requests')
    ap.add_argument('--timeout', type=float, default=25.0)
    ap.add_argument('--max-age-days', type=float, default=2.0, help='a page read more recently than this is skipped')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    doc = load(STORE, {})
    pages = doc.get('pages') or {}
    if not pages:
        print('no pages in %s - nothing to refresh' % STORE)
        return 2
    centre = (load(CENTRE, {}) or {}).get('matches') or []
    todo = args.pages or targets_in_order(pages, centre, args.max_age_days)
    if args.limit:
        todo = todo[:args.limit]
    print('pages in the file: %d | stale: %d | reading this run: %d | delay %.1fs'
          % (len(pages), len(targets_in_order(pages, centre, args.max_age_days)), len(todo), args.delay))
    if args.dry_run:
        print('would read: %s' % ' '.join(todo[:40]))
        return 0

    ok = 0
    failures = 0
    stopped = None
    for i, pid in enumerate(todo):
        if i:
            time.sleep(args.delay)
        try:
            status, html = read_one(pid, args.timeout)
        except urllib.error.HTTPError as e:
            if e.code in BLOCK_STATUS:
                stopped = 'http %d on page %s' % (e.code, pid)
                break
            failures += 1
            print('  %s -> http %d' % (pid, e.code))
            if failures >= 5:
                stopped = 'five failures in a row'
                break
            continue
        except Exception as e:  # timeout, dns, tls: count it, do not retry it
            failures += 1
            print('  %s -> %s' % (pid, e.__class__.__name__))
            if failures >= 5:
                stopped = 'five failures in a row'
                break
            continue
        low = html.lower()
        if status in BLOCK_STATUS or any(w in low for w in CHALLENGE_WORDS):
            stopped = 'challenge page on %s (http %d)' % (pid, status)
            break
        got = parse_page(html)
        if not got:
            failures += 1
            print('  %s -> read, but the page stated none of the fields' % pid)
            if failures >= 5:
                stopped = 'five pages in a row with no fields'
                break
            continue
        failures = 0
        ok += 1
        page = dict(pages.get(pid) or {})
        page.update(got)
        page['read_at_utc'] = now_utc()
        page['read_url'] = URL % pid
        pages[pid] = page
        print('  %s -> %s' % (pid, ', '.join('%s=%s' % (k, got[k]) for k in sorted(got))))
        doc['pages'] = pages
        doc['generated_at'] = now_utc()
        doc['ingested_at'] = doc.get('ingested_at') or doc['generated_at']
        recount(doc)
        with open(STORE, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)

    print('\nread %d page(s) with fields | %d of %d attempted' % (ok, ok, len(todo)))
    if stopped:
        print('STOPPED: %s' % stopped)
        print('wrote %s with %d page(s) carrying their own read time' % (STORE, ok))
        return 3 if 'challenge' in stopped or 'http 4' in stopped else 4
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
