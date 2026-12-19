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
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'channels_lane', 'state', 'livefeed.json')
NAMES = os.path.join(ROOT, 'pipeline', 'channels_lane', 'state', 'livefeed_names.json')
URL = 'https://live-feed.net/tv-guide'
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36')
# 2026-12-18: the site now marks a card that carries its channel rows `sch-match sch-match-warm`. The old
# pattern required the class attribute to be exactly `sch-match`, so every warm card was invisible and the
# read reported "no card on the page" on a page that carried 18.
_ART = re.compile(r'<article class="sch-match[^"]*"(.*?)</article>', re.S)
_CARD_ARTICLE = '<article class="sch-match'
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



def load_names_doc(path=NAMES):
    """The map file itself, so its build clock can be reported next to the counts it produced."""
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except Exception:  # noqa: BLE001 - no map is a stated state, not a crash
        return {}
    return doc if isinstance(doc, dict) else {}


def load_names(path=NAMES):
    """The hash -> channel-name map a browser read builds. Absent map means every name stays unresolved."""
    doc = load_names_doc(path)
    if isinstance(doc.get('names'), dict):
        return doc['names']
    return doc

def card_html(page):
    """The card markup, wherever the page keeps it.

    2026-12-18: the guide stopped being server-rendered. The tv-guide HTML now ships one `<article class="feed-card">`
    shell and the whole schedule as a JSON string inside a `<script>` element (escaped `\\u003c`, `\\"`). Reading the
    raw page therefore found no `<article class="sch-match">` and reported `no card on the page` while the card was
    there, one decode away. Decode the script payloads first; fall back to the page itself when it is still plain HTML.
    """
    if _CARD_ARTICLE in page:
        return page, 'server_rendered'
    decoded = []
    for body in re.findall(r'<script[^>]*>(.*?)</script>', page, re.S):
        body = body.strip()
        if not body or body[0] not in '"[{':
            continue
        try:
            value = json.loads(body)
        except Exception:                                        # noqa: BLE001 - not a JSON payload, skip it
            continue
        if isinstance(value, str) and _CARD_ARTICLE in value:
            decoded.append(value)
        elif isinstance(value, dict):
            text_value = json.dumps(value, ensure_ascii=False)
            if _CARD_ARTICLE in text_value:
                decoded.append(text_value)
    if decoded:
        return ''.join(decoded), 'script_payload'
    return page, 'no_card_markup'



def attach_tokens(channels, row_html):
    """Give every parsed channel the page's own `data-chm` token and its beam flag.

    2026-12-18: the page stopped printing channel names. Each row carries `<span class="sch-chm"
    data-chm="hash">••••••</span>` and the name is resolved by the page's own session; the hash is the only stable
    identity in the HTML. It is read here so `livefeed_names.json` can resolve it, and a row whose hash is missing
    from that map is published as unresolved rather than as a row of bullets. A coverage block that carries
    `sch-beam-flag` is a narrow beam the source states; its absence is not proof of a wide one.
    """
    dom = []
    for row in re.split(r'<div class="sch-ch-row">', row_html or '') [1:]:
        token = re.search(r'data-chm="([^"]+)"', row)
        beams = {}
        for cov in re.split(r'<div class="sch-ch-coverage">', row)[1:]:
            tp = _TP.search(cov)
            if not tp:
                continue
            beams[text(tp.group(1))] = 'sch-beam-flag' in cov
        dom.append((token.group(1) if token else None, beams))
    i = 0
    for ch in channels:
        # 2026-12-18 (parent 08:54 Cairo): this wrote `token`/`beam` as None and filled them in the loop below - a
        # clear followed by a fill, which reads as "a value was taken away". Nothing is taken away here: the row is
        # built in this pass. The two values are computed first and assigned once, so what the row carries is the
        # answer and not a blank that was later overwritten.
        token = beam = None
        for j in range(i, len(dom)):
            if ch['tp'] in dom[j][1]:
                token = dom[j][0]
                beam = dom[j][1][ch['tp']]
                i = j + 1
                break
        ch['token'] = token
        ch['beam'] = beam


def resolve_names(channels, names):
    """A name the map knows becomes the channel; a name it does not is stated, not invented."""
    for ch in channels:
        token = ch.get('token')
        name = names.get(token) if token else None
        ch['channel_token'] = token
        if name:
            ch['channel'] = name
            ch.pop('channel_name_unresolved', None)
        elif not token:
            # 2026-12-19 (parent 02:34 Cairo): a row with no data-chm token cannot be named by any map, so it is not
            # "unresolved" - that word belongs to a row whose token the map does not know. Two reasons, two numbers,
            # never added together.
            ch['channel'] = None
            ch['channel_no_token'] = True
            ch['channel_unresolved_reason'] = 'no_token'
            ch['channel_name_seen'] = ch.get('channel_name_seen')
        else:
            # 2026-12-18 (parent 08:54 Cairo): an empty channel said only "unresolved", not why. The row records the
            # reason beside the empty field, so a reader does not have to open this function to learn it.
            ch['channel'] = None
            ch['channel_name_unresolved'] = True
            ch['channel_unresolved_reason'] = 'no name in livefeed_names.json for the page token %r' % token
            ch['channel_name_seen'] = ch.get('channel_name_seen')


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
                        'channel_name_seen': text(name.group(1)),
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
                channels.append({'channel_name_seen': key[0], 'channel': key[0], 'commentator': comm,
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
        attach_tokens(channels, row_html)
    return matches


THIN_RATIO = 0.5   # rows per match below which a read is "the source is still filling", not a parse
THIN_RETRIES = 3
THIN_WAIT_S = 45


def thin_read(matches):
    """True when the page carries cards but almost no channel rows: the source is mid-turn, not broken."""
    rows = sum(len(m['channels']) for m in matches)
    return bool(matches) and (rows == 0 or rows / float(len(matches)) < THIN_RATIO)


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
    # 2026-12-19 (parent 02:24 Cairo): at the day's turn the guide publishes the new day's cards before it fills
    # their channel rows, so a read taken in those minutes carries matches and almost no rows. That is the source
    # still filling, not a broken parse: 2026-12-18 23:49Z and 2026-12-19 00:03Z both read 12 matches and 1 row
    # with the same payload_sha256, while the same script read 17 matches / 124 rows an hour later. Wait inside the
    # run and read again - three attempts, 45 s apart - and then take what is there.
    attempts = 0
    matches, parse_state = [], 'no_page'
    while True:
        attempts += 1
        try:
            page = open(args.from_html, encoding='utf-8', errors='replace').read() if args.from_html else fetch(args.url)
        except Exception as exc:                                 # noqa: BLE001 - a failed read is a loud failure
            print(json.dumps({'read_failed': str(exc), 'wrote': False}, ensure_ascii=False))
            return 2
        card, parse_state = card_html(page)
        matches = parse(card)
        if args.from_html or attempts >= THIN_RETRIES or not thin_read(matches):
            break
        rows = sum(len(m['channels']) for m in matches)
        print('thin read: matches %d, rows %d (%.2f rows per match) - the source is still filling this day; '
              'waiting %d s and reading again (attempt %d of %d)'
              % (len(matches), rows, rows / float(len(matches)), THIN_WAIT_S, attempts, THIN_RETRIES), flush=True)
        time.sleep(THIN_WAIT_S)
    names = load_names()
    for m in matches:
        resolve_names(m['channels'], names)
    carriers = sum(1 for m in matches for c in m['channels'] if c.get('tp'))
    if not matches or not carriers:
        print(json.dumps({'read_failed': 'no card on the page', 'parse_state': parse_state,
                          'candidates': {'articles': card.count(_CARD_ARTICLE), 'matches_parsed': len(matches)},
                          'matches': len(matches), 'carriers_with_tp': carriers, 'wrote': False}, ensure_ascii=False))
        return 2
    read_at = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
    payload = {'matches': matches}
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    previous = {}
    try:
        previous = (json.load(open(OUT, encoding='utf-8')).get('structured') or {})
    except Exception:                                            # noqa: BLE001
        previous = {}
    changed = previous.get('payload_sha256') != digest
    doc = {'structured': dict(payload, read_at=read_at, payload_sha256=digest,
                              content_changed_at=read_at if changed else previous.get('content_changed_at'))}
    unresolved = sum(1 for m in matches for c in m['channels'] if c.get('channel_name_unresolved'))
    no_token = sum(1 for m in matches for c in m['channels'] if c.get('channel_no_token'))
    rows_total = sum(len(m['channels']) for m in matches)
    map_doc = load_names_doc()
    map_built = map_doc.get('built_at')
    map_age_hours = None
    if map_built:
        try:
            built = dt.datetime.strptime(str(map_built), '%Y-%m-%dT%H:%MZ').replace(tzinfo=dt.timezone.utc)
            map_age_hours = round((dt.datetime.now(dt.timezone.utc) - built).total_seconds() / 3600.0, 1)
        except Exception:                                        # noqa: BLE001 - an unreadable clock is stated, not fatal
            map_age_hours = None
    beamed = sum(1 for m in matches for c in m['channels'] if c.get('beam'))
    print(json.dumps({'matches': len(matches), 'carriers_with_tp': carriers, 'parse_state': parse_state,
                      'rows': rows_total, 'names_unresolved': unresolved, 'no_token': no_token,
                      'unresolved_pct': round(100.0 * unresolved / rows_total, 1) if rows_total else None,
                      'map_names': len(names), 'map_built_at': map_built, 'map_age_hours': map_age_hours,
                      'beam_flagged': beamed,
                      'payload_sha256': digest[:16],
                      'content_changed': changed, 'previous_content_changed_at': previous.get('content_changed_at'),
                      'read_at': read_at, 'attempts': attempts, 'thin_read': thin_read(matches),
                      'wrote': bool(args.write)}, ensure_ascii=False))
    if args.write:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        json.dump(doc, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
