#!/usr/bin/env python3
"""Turn the live-feed browser read into /tmp/feed/livefeed.json, and never let a parse failure pass as a zero.

Why this exists (parent 2026-12-17): live-feed.net changed its TV-guide markup and the old reader returned
`count: 0` with a success exit. Downstream that reads as "live-feed has no matches today" when the page had 19.
The rule this enforces: **zero is a result, not a default success state.** A page that carries fixture elements
but yields nothing is a parse failure and must be red, not zero.

Usage:  python3 lf_write.py [raw.json] [out.json]
Exit:   0 written · 2 parse failure (nothing written) · 3 unexpected shape (nothing written)
"""
import json
import sys

RAW = sys.argv[1] if len(sys.argv) > 1 else '/tmp/lf_raw.json'
OUT = sys.argv[2] if len(sys.argv) > 2 else '/tmp/feed/livefeed.json'


def load(path):
    d = json.load(open(path, encoding='utf-8'))
    if isinstance(d, dict) and 'structured' in d:
        d = d['structured']
    # a background execute-js job returns {status, result}: the reader's object is under result
    if isinstance(d, dict) and isinstance(d.get('result'), dict):
        return d['result']
    if isinstance(d, dict) and 'structured' in d:
        return d['structured']
    if isinstance(d, dict) and 'content' in d:
        c = d['content']
        if isinstance(c, str):
            try:
                return json.loads(c)
            except ValueError:
                return None
    return d if isinstance(d, dict) else None


def main():
    s = load(RAW)
    if not isinstance(s, dict):
        print('parse_failed: reader output is not an object - nothing written')
        return 3
    if 'parse_state' not in s:
        print('parse_failed: reader did not report parse_state (old script?) - nothing written')
        return 3

    state = s.get('parse_state')
    cand = s.get('candidates') or {}
    count = s.get('count') or 0
    total = s.get('total_channels') or 0
    named = s.get('named_channels') or 0
    from_dlg = s.get('fixtures_read_from_dialog') or 0

    # 2026-12-19 (parent 13:12 EET): the reader names three different zeros now, and only one of them is a result.
    # A refused page is a read failure: writing it as "0 matches" publishes a blocked site as a day with no matches.
    if state in ('page_refused', 'page_unread'):
        print('read_failed: %s - nothing written, and this is not a day with no matches' % state)
        if s.get('note'):
            print('  reader note: %s' % s['note'])
        if s.get('page_head'):
            print('  the page said: %s' % s['page_head'])
        return 2
    if state in ('page_refused', 'page_unread'):
        print('read_failed: %s - nothing written, and this is not a day with no matches' % state)
        if s.get('note'):
            print('  reader note: %s' % s['note'])
        if s.get('page_head'):
            print('  the page said: %s' % s['page_head'])
        return 2
    if state == 'page_empty' or (state == 'read_ok' and count == 0):
        print('read_ok: 0 matches (page had %s fixture elements) - a real zero, written'
              % (cand.get('li_fixture') or cand.get('match_pair') or 0))
    elif state == 'read_ok':
        print('read_ok: %d matches (page had %s fixture elements) · %d channel rows · %d named · %d with satellite+tuning · %d/%d fixtures read from dialog'
              % (count, cand.get('li_fixture') or cand.get('match_pair'), total, named,
                 s.get('channels_with_satellite_and_tuning') or 0, from_dlg, count))
        if named < total:
            print('names_lost: %d of %d channel rows have no name (site masked them and the dialog did not reveal them)'
                  % (total - named, total))
    else:
        print('parse_failed: page structure changed (0 of %s fixture elements matched the selector) - nothing written'
              % (cand.get('li_fixture') or cand.get('match_pair') or 0))
        if s.get('note'):
            print('  reader note: %s' % s['note'])
        return 2

    json.dump({'structured': s}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
    print('wrote %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
