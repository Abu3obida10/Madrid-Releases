#!/usr/bin/env python3
"""Read each fixture's page once for its goals, keep the raw bytes, and record the read.

`data/goals_page_reads.json` had a reader in the tree
(`build_match_details_feed.py:1967`) and **no writer**. So a fixture's goals block could only ever be built from the
centre's `scorers`, with `source_urls: []`, and the record that would have witnessed it was 97 entries nobody in this
repo produced. This is the writer.

Owner 01:28: a writer that does not keep the bytes it parsed is the same defect one level down - every parser bug then
costs another read of the source. So **every read saves the raw body** and records `raw_html_path`, and `--reparse`
re-runs the parser over the saved bytes with zero network.

Rules, every one a refusal rather than a preference:

  * **one read per fixture.** A fixture with a page that carries `read_at_utc` is skipped. `--reread` is the only way
    past it, and it appends a second page entry marked `supersedes` - the first entry is never deleted.
  * **one GET per page, a gap between pages.** No parallel fetches, no retries.
  * **stop on the first 403 or 429.** A block is not an error to retry through. The run stops, prints where, and the
    state file keeps what was already recorded.
  * **a page that states no goal is a read too**: `goal_events: 0`, `state: read`.
  * **an item the parser did not understand is `parse_failed`, never a smaller number.** Zero is a fact; a failure is
    not zero.
  * **the score gate lives here.** When the target carries `expected_goals` (the fixture's own score, home+away) and
    the page disagrees, the entry is `unverified` - recorded, visible, and never promoted to `read`.
  * **no source is invented.** No parser for a host means `no_parser`, not a guess.
  * **`pages` holds reads, `attempts` holds failures.** `tests/test_goals_absence_reasons.py` already requires every
    page in this file to carry a url, a read time and an integer count; a failure that sat in `pages` would have had to
    fake a count to satisfy it. A failed attempt is a fact too, so it is recorded, in its own list, with its reason.

Usage:
  goals_page_reads.py --targets targets.json [--limit N] [--gap 1.5] [--reread]
  goals_page_reads.py --reparse            # re-run parsers over saved raw bytes, no network
  targets.json: [{"match_key": "...", "url": "...", "source": "filgoal|365scores", "expected_goals": 4}]
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
FILE = os.path.join(ROOT, 'data', 'goals_page_reads.json')
RAW_DIR = os.path.join(ROOT, 'data', 'goals_page_reads_raw')

import filgoal_events  # noqa: E402  the page shape is already read off live pages there

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/122 Safari/537.36')
BLOCKED = (403, 429)
PARSER_VERSION = 5
# The shape this file writes. Assigned on every load, never `setdefault`: a schema that can only be written once is
# how a published file ends up describing a shape it no longer has (the same mistake, and the same fix, as
# build_match_scorers.py's SHAPE_NOTE).
SCHEMA = 2


def now_z():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def load(path=None):
    try:
        with io.open(path or FILE, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (IOError, OSError, ValueError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    doc['schema'] = SCHEMA
    doc.setdefault('matches', {})
    doc['note'] = ('one page read per fixture: the url, the time it was read, the raw bytes it was parsed from and '
                   'how many goal events the page carried. A fixture with a read_at_utc is never fetched again '
                   'without --reread. Written by scripts/goals_page_reads.py.')
    return doc


def save(doc, path=None):
    doc['count'] = len(doc.get('matches') or {})
    doc['read_window_utc'] = now_z()
    target = path or FILE
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = target + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(tmp, target)


def save_raw(url, body, raw_dir=None):
    """The bytes this read was parsed from, so a parser bug costs a reparse and not a second read of the source."""
    d = raw_dir or RAW_DIR
    os.makedirs(d, exist_ok=True)
    name = '%s-%s.html' % (hashlib.sha1(url.encode('utf-8')).hexdigest()[:12],
                           dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    path = os.path.join(d, name)
    with io.open(path, 'w', encoding='utf-8') as fh:
        fh.write(body)
    return path


def pages(doc, match_key):
    return ((doc.get('matches') or {}).get(match_key) or {}).get('pages') or []


def attempts(doc, match_key):
    return ((doc.get('matches') or {}).get(match_key) or {}).get('attempts') or []


def already_read(doc, match_key):
    """A fixture is done when THIS parser has read it, and also when it has a recorded failure: a block is not retried.

    2026-12-12: `read_at_utc` alone was the whole test, so a page parsed by an older parser counted as read for ever.
    131 of the 220 stored pages carry no `parser_version` at all and 15 carry v2-v4 - a goal count is the opinion
    of the parser that produced it, so a read this parser did not make does not finish the fixture. The stored failure
    is still a failure: a block is not retried.
    """
    if any(p.get('read_at_utc') and p.get('parser_version') == PARSER_VERSION for p in pages(doc, match_key)):
        return True
    return any(p.get('read_at_utc') for p in attempts(doc, match_key))


def stale_parser(doc, match_key):
    """True when every read of this fixture was made by a parser older than this one."""
    return any(p.get('read_at_utc') and p.get('parser_version') != PARSER_VERSION
               for p in pages(doc, match_key))


def audit_versions(doc):
    """Every stored page by the parser that produced it, and what can still be done about the old ones.

    No network, no write: it counts the file as it stands and says, for each stale page, whether the bytes it was
    parsed from are still here to reparse or the source has to be read again. A page with neither is a count nobody
    can repair, and saying so is the point.
    """
    total = fixtures = 0
    by = {}
    reparse = reread = neither = 0
    for key, row in (doc.get('matches') or {}).items():
        fixtures += 1
        for p in (row.get('pages') or []) + (row.get('attempts') or []):
            total += 1
            v = p.get('parser_version')
            by[str(v) if v is not None else 'absent'] = by.get(str(v) if v is not None else 'absent', 0) + 1
            if v == PARSER_VERSION:
                continue
            path = p.get('raw_html_path')
            if path and os.path.exists(path):
                reparse += 1
            elif p.get('url'):
                reread += 1
            else:
                neither += 1
    print('pages %d in %d fixtures | parser versions %s' % (total, fixtures, by))
    print('stale (not v%d): reparse from saved bytes %d | re-read from the source %d | neither available %d'
          % (PARSER_VERSION, reparse, reread, neither))
    return 0


def fetch(url, timeout=25):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept': 'text/html,application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as fh:
        return fh.getcode(), fh.read().decode('utf-8', 'replace')


def goal_count(source, body):
    """(goal_events, reason) as the page itself states it, or (None, reason) when this cannot read the block."""
    if source == 'filgoal':
        parsed = filgoal_events.parse_events(body)
        rejected = parsed.get('rejected') or []
        if rejected:
            if {r.get('reason') for r in rejected} == {'no_events_block'}:
                return None, 'no_events_block'
            return None, 'rejected_%d_%s' % (len(rejected), rejected[0].get('reason'))
        if not parsed.get('events'):
            return None, 'no_events_block'
        return len(parsed.get('goals') or []), None
    if source == '365scores':
        try:
            doc = json.loads(body)
        except ValueError:
            return None, 'not_json'
        game = doc.get('game') if isinstance(doc.get('game'), dict) else doc
        events = game.get('events')
        if not isinstance(events, list):
            return None, 'no_events_list'
        goals = 0
        for ev in events:
            if not isinstance(ev, dict):
                continue
            # read off the saved bytes 2026-12-10: eventType is an object ({"id": 2, "name": "Yellow Card"}), and the
            # shootout stage is stageId, not stage. Comparing the object to 1 counted every page as zero goals.
            etype = ev.get('eventType')
            if isinstance(etype, dict):
                etype = etype.get('id')
            else:
                etype = etype if etype is not None else ev.get('type')
            if etype == 1 and ev.get('stageId', ev.get('stage')) != 11:
                goals += 1
        return goals, None
    if source == 'ysscores':
        # read off the saved bytes 2026-12-10: the page prints the timeline twice (a mini list near the top and the
        # full one below), and a goal is an item whose class carries `goal` and the side. The two lists are counted
        # separately and must agree - a page that disagrees with itself is a failure, not the smaller number.
        parts = body.split('match-events-wrap')
        if len(parts) < 2:
            return None, 'no_events_block'
        counts = [sum(1 for cls in re.findall(r'class="(match-event-item[^"]*)"', seg)
                      if 'goal' in cls.split() and ('for-team-a' in cls.split() or 'for-team-b' in cls.split()))
                  for seg in parts[1:]]
        if len(set(counts)) > 1:
            return None, 'two_lists_disagree_%s' % counts
        return counts[0], None
    return None, 'no_parser'


def judge(source, body, expected):
    """One place that turns bytes into (goal_events, state, reason). The score gate is part of the verdict."""
    count, reason = goal_count(source, body)
    if count is None:
        return None, 'parse_failed', reason
    if isinstance(expected, int) and count != expected:
        return count, 'unverified', 'page_goals_differ_from_fixture_score'
    return count, 'read', None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--targets')
    ap.add_argument('--out', default=FILE)
    ap.add_argument('--raw-dir', default=RAW_DIR)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--gap', type=float, default=1.5)
    ap.add_argument('--reread', action='store_true', help='read again a fixture that already has a read (appends)')
    ap.add_argument('--reparse', action='store_true', help='re-run parsers over saved raw bytes; no network')
    ap.add_argument('--audit-versions', action='store_true',
                    help='count every stored page by the parser that produced it; no network, no write')
    a = ap.parse_args(argv)
    doc = load(a.out)

    if a.audit_versions:
        return audit_versions(doc)

    if a.reparse:
        changed = seen = 0
        for key, row in (doc.get('matches') or {}).items():
            for page in (row.get('pages') or []) + (row.get('attempts') or []):
                path = page.get('raw_html_path')
                if not path or not os.path.exists(path):
                    continue
                seen += 1
                with io.open(path, encoding='utf-8') as fh:
                    body = fh.read()
                count, state, reason = judge(page.get('source'), body, page.get('expected_goals'))
                if (count, state) != (page.get('goal_events'), page.get('state')):
                    page['goal_events_prev'] = page.get('goal_events')
                    page['goal_events'] = count
                    page['state_prev'] = page.get('state')
                    page['state'] = state
                    page['reason'] = reason
                    page['reparsed_at_utc'] = now_z()
                    page['parser_version'] = PARSER_VERSION
                    if state in ('read', 'unverified') and page in (row.get('attempts') or []):
                        row['attempts'].remove(page)
                        row.setdefault('pages', []).append(page)
                        page['moved_from'] = 'attempts'
                    changed += 1
                    print('REPARSED %s | %s -> %s | goals %s -> %s %s'
                          % (key, page.get('state_prev'), state, page.get('goal_events_prev'), count,
                             reason or ''))
        save(doc, a.out)
        print('GOALS_REPARSE reparsed %d pages | changed %d' % (seen, changed))
        return 0

    if not a.targets:
        print('nothing to do: give --targets or --reparse')
        return 2
    with io.open(a.targets, encoding='utf-8') as fh:
        targets = json.load(fh)

    todo = [t for t in targets if t.get('url') and (a.reread or not already_read(doc, t['match_key']))]
    skipped = len(targets) - len(todo)
    _stale = [t for t in targets if t.get('url') and not a.reread and stale_parser(doc, t['match_key'])]
    if _stale:
        print('STALE PARSER: %d fixture(s) were read by an older parser and are queued again' % len(_stale))
    if a.limit:
        todo = todo[:a.limit]

    read = with_goals = empty = failed = unverified = 0
    for i, t in enumerate(todo):
        key, url, source = t['match_key'], t['url'], t.get('source') or ''
        expected = t.get('expected_goals')
        at = now_z()
        try:
            status, body = fetch(url)
        except urllib.error.HTTPError as exc:
            if exc.code in BLOCKED:
                print('STOPPED: %s answered %d on %s - a block is not retried' % (source, exc.code, url))
                save(doc, a.out)
                return 3
            entry = {'url': url, 'read_at_utc': at, 'http_status': exc.code, 'source': source,
                     'goal_events': None, 'state': 'fetch_failed'}
            failed += 1
        except (urllib.error.URLError, OSError) as exc:
            entry = {'url': url, 'read_at_utc': at, 'http_status': None, 'source': source,
                     'goal_events': None, 'state': 'fetch_failed', 'error': type(exc).__name__}
            failed += 1
        else:
            raw = save_raw(url, body, a.raw_dir)
            count, state, reason = judge(source, body, expected)
            entry = {'url': url, 'read_at_utc': at, 'http_status': status, 'source': source,
                     'raw_html_path': raw, 'raw_bytes': len(body.encode('utf-8')),
                     'parser_version': PARSER_VERSION, 'goal_events': count, 'state': state}
            if isinstance(expected, int):
                entry['expected_goals'] = expected
            if reason:
                entry['reason'] = reason
            if state == 'read':
                read += 1
                if count:
                    with_goals += 1
                else:
                    empty += 1
            elif state == 'unverified':
                unverified += 1
            else:
                failed += 1
            prior = [p for p in pages(doc, key) + attempts(doc, key) if p.get('read_at_utc')]
            if prior:
                entry['supersedes'] = prior[-1]['read_at_utc']
        row = doc['matches'].setdefault(key, {})
        row.setdefault('pages', [])
        if entry.get('state') in ('read', 'unverified'):
            row['pages'].append(entry)
        else:
            row.setdefault('attempts', []).append(entry)
        print('READ %s | %s | %s | goal_events=%s expected=%s %s'
              % (key, source, entry['state'], entry['goal_events'], expected, entry.get('reason') or ''))
        save(doc, a.out)
        if i + 1 < len(todo):
            time.sleep(a.gap)

    print('GOALS_PAGE_READS read %d | with goals %d | empty %d | unverified %d | failed %d | skipped %d'
          % (read, with_goals, empty, unverified, failed, skipped))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
