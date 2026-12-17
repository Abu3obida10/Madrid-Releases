# -*- coding: utf-8 -*-
"""Read the live-feed tv-guide card and write `pipeline/channels_lane/state/livefeed.json`.

Why this exists
---------------
`scripts/build_kingofsat_channels.py` gives a channel the frequency the card prints, but only when the card in the
repo is under an hour old. That card was 72.7 hours old on 2026-12-14 and no workflow wrote it, so the guard refused
every run and the count stayed at 67 - the guard was right and the pipeline was missing a producer.

What it does
------------
* fetches https://live-feed.net/tv-guide with a browser user agent (the page is server-rendered; the card is in each
  `<article class="sch-match">`: `data-full-channels` carries the channel rows, `data-server-date` / `data-server-time`
  are the card's own clock, UTC+3);
* writes `{"structured": {"read_at", "matches": [...]}}` - the shape the builder reads;
* fails (exit 2) if the fetch fails, if the page carries no match, or if the card is empty: a failed read never
  overwrites a good card with an old one;
* `read_at` is the read clock and moves on every successful read; `payload_sha256` moves only when the card's content
  does, so "we looked and nothing changed" is visible without pretending the content moved.

Usage
-----
    python3 scripts/read_livefeed_card.py                 # report only
    python3 scripts/read_livefeed_card.py --write         # write the state file
    python3 scripts/read_livefeed_card.py --from-html F   # parse a saved page (offline test)
"""
import argparse
import datetime as dt
import hashlib
import html as html_mod
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'channels_lane', 'state', 'livefeed.json')
URL = 'https://live-feed.net/tv-guide'
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36')
# 2026-12-14 (parent): the card is 22 articles, and 8 of them carry `class="sch-match sch-match-warm"` - a live
# card, warm. Matching the class by equality read 14 of 22: measured on the 16:43Z card, the reader reported 14
# matches / 101 channels / 132 rows where the page holds 22 / 137 / 195, and the 8 it dropped included Zed x
# Petrojet and a match that was in play with no channel on it. Any class that names `sch-match` is the card.
_ART = re.compile(r'<article class="sch-match(?: [^"]*)?"(.*?)</article>', re.S)
_ATTR = re.compile(r'data-([a-z-]+)="([^"]*)"')
_ROW = re.compile(r'<div class="sch-ch-row">(.*?)(?=<div class="sch-ch-row">|$)', re.S)
_NAME = re.compile(r'class="sch-ch-name"><strong>(.*?)</strong>', re.S)
_COMM = re.compile(r'class="sch-ch-commentator">(.*?)</div>', re.S)
# one row can carry several `sch-ch-coverage` blocks - the same channel on more than one satellite, each with its
# own tp. Reading only the first block lost the rest: 155 channel rows carried 10 positions that way.
_COV = re.compile(r'<div class="sch-ch-coverage">(.*?)</div>\s*</div>', re.S)
_SAT = re.compile(r'class="sch-ch-sat-name">(.*?)</div>', re.S)
_TP = re.compile(r'class="sch-ch-tp">(.*?)</span>', re.S)
_I18N = re.compile(r'data-i18n-ar="([^"]*)"')


def unescape(v):
    """A name the site stored as literal \\uXXXX is a name, not a string of backslashes."""
    if not isinstance(v, str) or '\\u' not in v:
        return v
    try:
        return json.loads('"' + v + '"')
    except Exception:                                            # noqa: BLE001
        return v


def text(fragment):
    return unescape(html_mod.unescape(re.sub(r'<[^>]+>', '', fragment or ''))).strip()


def parse(page):
    matches = []
    for body in _ART.findall(page):
        attrs = dict(_ATTR.findall(body))
        # the attribute is a JSON-ish string: html-escaped, and with its own quotes backslash-escaped
        row_html = html_mod.unescape(attrs.get('full-channels') or '').replace('\\"', '"')
        channels = []
        # rows sit inside `sch-sat-group-body`, under a `sch-sat-group-label` naming the satellite. The label is the
        # only place most rows say where they are: reading rows without their group left 125 of 135 carriers with no
        # position.
        marks = list(re.finditer(r'class="sch-sat-group-label">(.*?)</span>', row_html, re.S))
        for n, mark in enumerate(marks):
            group = text(mark.group(1))
            block = row_html[mark.end(): marks[n + 1].start() if n + 1 < len(marks) else len(row_html)]
            for row in _ROW.findall(block):
                name = _NAME.search(row)
                if not name:
                    continue
                comm = text(_COMM.search(row).group(1)) if _COMM.search(row) else None
                coverages = _COV.findall(row) or [row]
                for cov in coverages:
                    tp = _TP.search(cov)
                    if not tp:
                        continue
                    sat = _SAT.search(cov)
                    channels.append({
                        'channel': text(name.group(1)),
                        'commentator': comm,
                        'group': group or None,
                        'satellite': text(sat.group(1)) if sat else (group or None),
                        'tp': text(tp.group(1)),
                    })
        # the compact list at the top of the card carries the Arabic channels with their satellite name and no
        # sat-group wrapper; without this pass those rows were lost (125 carriers from the groups, 173 in the DOM).
        seen = {(c['channel'], c['tp']) for c in channels}
        for row in _ROW.findall(body):
            name = _NAME.search(row)
            if not name:
                continue
            comm = text(_COMM.search(row).group(1)) if _COMM.search(row) else None
            for cov in _COV.findall(row):
                tp = _TP.search(cov)
                sat = _SAT.search(cov)
                if not tp:
                    continue
                key = (text(name.group(1)), text(tp.group(1)))
                if key in seen:
                    continue
                seen.add(key)
                channels.append({'channel': key[0], 'commentator': comm,
                                 'group': text(sat.group(1)) if sat else None,
                                 'satellite': text(sat.group(1)) if sat else None,
                                 'tp': key[1]})
        home = re.search(r'sch-compact-team-home.*?<span class="sch-i18n-name"[^>]*data-i18n-ar="([^"]*)"[^>]*>(.*?)</span>', body, re.S)
        away = re.search(r'sch-compact-team-away.*?<span class="sch-i18n-name"[^>]*data-i18n-ar="([^"]*)"[^>]*>(.*?)</span>', body, re.S)
        tm = re.search(r'class="sch-time">(.*?)</div>', body)
        matches.append({
            'competition': unescape(attrs.get('league-title') or ''),
            'competition_ar': unescape(attrs.get('league-title-ar') or ''),
            'home': text(home.group(2)) if home else None,
            'home_ar': unescape(home.group(1)) if home else None,
            'away': text(away.group(2)) if away else None,
            'away_ar': unescape(away.group(1)) if away else None,
            'kickoff_card': text(tm.group(1)) if tm else None,
            'server_date': attrs.get('server-date'),
            'server_time': attrs.get('server-time'),
            'server_next_day': attrs.get('server-next-day'),
            'sats': (attrs.get('sats') or '').split(),
            'channels': channels,
        })
    return matches


def fetch(url=URL, timeout=45):
    cmd = ['curl', '-sS', '--max-time', str(timeout), '-A', UA, '-H', 'Accept-Language: en-US,en;q=0.9',
           '-w', '\n%{http_code}', url + ('&' if '?' in url else '?') + 'cb=%d' % int(dt.datetime.now().timestamp())]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError('curl failed: %s' % (r.stderr or r.returncode))
    body, _, code = r.stdout.rpartition('\n')
    if code.strip() != '200':
        raise RuntimeError('http %s from %s' % (code.strip(), url))
    return body


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--from-html')
    ap.add_argument('--url', default=URL)
    args = ap.parse_args(argv)
    try:
        page = open(args.from_html, encoding='utf-8', errors='replace').read() if args.from_html else fetch(args.url)
    except Exception as exc:                                     # noqa: BLE001 - a failed read is a loud failure
        print(json.dumps({'read_failed': str(exc), 'wrote': False}, ensure_ascii=False))
        return 2
    matches = parse(page)
    carriers = sum(1 for m in matches for c in m['channels'] if c.get('tp'))
    # Owner 2026-12-17 (parent 09:32 EET): this reader already refuses a zero, but it could not say WHICH zero it saw:
    # a page that carries match cards and yielded none (the site changed its markup, the reader is stale) read the
    # same as a page with no card at all. The count of `<article` blocks is what the page holds before this reader's
    # own selectors run. `parse_state` names the difference, and pipeline/channels_lane/code/lf_write.py turns
    # `parse_failed` into a red run that writes nothing.
    candidates = {'articles': page.count('<article'), 'matches_parsed': len(matches)}
    parse_state = ('read_ok' if matches and carriers
                   else ('parse_failed' if candidates['articles'] else 'empty_page'))
    if parse_state != 'read_ok':
        print(json.dumps({'read_failed': 'no card on the page', 'parse_state': parse_state,
                          'candidates': candidates, 'matches': len(matches), 'carriers_with_tp': carriers,
                          'wrote': False}, ensure_ascii=False))
        return 2
    read_at = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
    payload = {'matches': matches, 'parse_state': parse_state, 'candidates': candidates}
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    previous = {}
    try:
        previous = (json.load(open(OUT, encoding='utf-8')).get('structured') or {})
    except Exception:                                            # noqa: BLE001
        previous = {}
    changed = previous.get('payload_sha256') != digest
    doc = {'structured': dict(payload, read_at=read_at, payload_sha256=digest,
                              content_changed_at=read_at if changed else previous.get('content_changed_at'))}
    print(json.dumps({'matches': len(matches), 'carriers_with_tp': carriers, 'payload_sha256': digest[:16],
                      'content_changed': changed, 'previous_content_changed_at': previous.get('content_changed_at'),
                      'read_at': read_at, 'wrote': bool(args.write)}, ensure_ascii=False))
    if args.write:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        json.dump(doc, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
