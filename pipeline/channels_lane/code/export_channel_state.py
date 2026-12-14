"""Export the channel state per fixture for the centre to copy.

The channels lane owns this state: it reads the pages, so it is the only writer. A reader copies
`channel_state` and `channel_state_read_at` and never invents either. A row with no read stamp is
`not_read` - not an old value relabelled as a read.

Run after build_upcoming.py on every cycle; the file carries its own `generated_at_utc` and
`source_read_at` so a reader can see it is old and say `source_stale` instead of taking it.
"""
import json, datetime

FEED = '/downloads/channels_freq_feed.json'
OUT = '/downloads/channel_state_export.json'


def main():
    d = json.load(open(FEED, encoding='utf-8'))
    sources = d.get('sources_read') or []
    stamps = [s.get('read_at_utc') for s in sources if s.get('read_at_utc')]
    generated = d.get('generated_at_utc')
    # 2026-12-14 (parent 06:04 EET): the feed's generated_at_utc is now the CONTENT's stamp, not this build's. The
    # clamp below asks whether a source read is ahead of the clock that built this file, so it must compare against
    # feed_built_utc; comparing against the content stamp would clamp every fresh read back to the centre's stamp on
    # every build and call a source read "ahead of the build" when it is simply newer than the content.
    build_stamp = d.get('feed_built_utc') or generated
    source_read_at = max(stamps) if stamps else None
    # 2026-12-12 (parent): a published file can carry an `updated_at` ahead of this build's clock - the registry
    # did, 20:30:00Z against a 20:29:22Z build. A stamp in the future is never shown as a read: it is clamped to
    # this build, and the raw value is recorded so the clamp is visible instead of silent.
    stamp_ahead = bool(source_read_at and build_stamp and source_read_at > build_stamp)
    source_read_at_raw = source_read_at
    if stamp_ahead:
        source_read_at = build_stamp
    out = {
        'schema': 'channel-state-export/1',
        'generated_at_utc': d.get('generated_at_utc'),
        'content_generated_utc': d.get('content_generated_utc'),
        'feed_built_utc': d.get('feed_built_utc'),
        'source_read_at': source_read_at,
        'source_stamp_ahead': stamp_ahead,
        'source_stamp_ahead_raw': source_read_at_raw if stamp_ahead else None,
        'source_stamp_ahead_note': ('a source file stamped itself ahead of this build; the stamp is clamped to '
                                    'generated_at_utc here and the raw value is kept, because a stamp in the future '
                                    'is not a read') if stamp_ahead else None,
        'source_read_at_note': 'the newest read behind any channel state in this file; a reader older than this is stale',
        'channel_state_source': 'channels_lane',
        'feed_schema': d.get('schema'),
        'rule': ('one channel state per fixture, written by the channels lane. a reader copies it and never invents one. '
                 'no read stamp = not_read, never an old value relabelled as a read.'),
        'rows': [],
    }
    cnt = {}
    for r in d['matches']:
        ca = r.get('channel_absent') or {}
        st = r.get('channel_status')
        if st == 'announced':
            state = 'announced'
            read_at = max([((c.get('source') or {}).get('read_at_utc') or '') for c in (r.get('channels') or [])] or ['']) or None
        elif st == 'foreign_only':
            state = 'foreign_only'; read_at = ca.get('read_at_utc')
        elif st == 'source_stale':
            state = 'source_stale'; read_at = None
        elif ca.get('reason') == 'no_source_page':
            state = 'no_source_page'; read_at = None
        elif ca.get('reason') == 'not_announced_yet':
            state = 'not_announced_yet'; read_at = ca.get('read_at_utc')
        else:
            state = 'not_read'; read_at = None
        if state not in ('not_read', 'no_source_page', 'source_stale') and not read_at:
            state = 'not_read'
        ahead = None
        if read_at and generated and read_at > generated:
            ahead = read_at
            read_at = generated
        # the row's own read is the page read; a transponder witness carries its own stamp, and that is the one the
        # registry moved ahead. Either one in the future is recorded on the row, never shown as a read.
        wstamps = [w.get('read_at_utc') for c in (r.get('channels') or [])
                   for sat in (c.get('satellites') or []) for w in (sat.get('witnesses') or [])
                   if w.get('read_at_utc')]
        w_ahead = [x for x in wstamps if generated and x > generated]
        if w_ahead and not ahead:
            ahead = max(w_ahead)
        cnt[state] = cnt.get(state, 0) + 1
        out['rows'].append({
            'match_key': r['match_key'],
            'kickoff_utc': r['kickoff_utc'],
            'channel_state': state,
            'channel_state_read_at': read_at,
            'source_stamp_ahead': ahead,
            'channel_state_source': 'channels_lane',
            'channels_n': len(r.get('channels') or []),
            'channel_absent_reason': ca.get('reason'),
            'next_recheck_at': ca.get('next_recheck_at'),
            'last_read_at': r.get('last_read_at'),
        })
    # 2026-12-12 (parent): the export must say where it applies. Without a window, a centre that holds 806 rows
    # reads 365 fixtures it never asked about as `not_read` - "nobody read 365 matches" when they are simply
    # outside the window. A fixture inside the window and missing from this file is `not_read`; outside it is
    # `outside_window`.
    kicks = sorted(r['kickoff_utc'] for r in out['rows'])
    out['window_from_utc'] = kicks[0] if kicks else None
    out['window_to_utc'] = kicks[-1] if kicks else None
    out['coverage_rule'] = ('rows = every upcoming fixture this lane holds (kickoff >= now-3h). a finished fixture '
                            'leaves the file; it is not missing. every read time in this file is absolute.')
    out['window_rule'] = ('a fixture with kickoff before window_from_utc is outside_window (not read, not missing); '
                          'one inside the window and absent from rows is not_read; the fixture list is open-ended '
                          'towards the future, so window_to_utc is the last fixture this lane holds today.')
    # a fixture the centre carries with a date but no kickoff time cannot be slotted into a window, so this lane
    # cannot schedule a read for it. It is listed, with its reason, instead of being silently absent.
    try:
        mc = json.load(open('/tmp/feed/match_center.json', encoding='utf-8')).get('matches') or []
    except Exception:
        mc = []
    have = {r['match_key'] for r in out['rows']}
    out['excluded_rows'] = [{'match_key': m.get('match_key'), 'date': m.get('date'),
                             'home': m.get('home_ar'), 'away': m.get('away_ar'),
                             'reason': 'kickoff_time_unknown',
                             'kickoff_time_unknown': bool(m.get('kickoff_time_unknown')),
                             'note': 'the centre carries a date but no kickoff time, so this lane cannot schedule a read'}
                            for m in mc if m.get('match_key') not in have and not m.get('kickoff_utc')]
    out['counts'] = cnt
    out['counts_note'] = 'announced + not_announced_yet + foreign_only + no_source_page + source_stale + not_read = %d rows' % len(out['rows'])
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=1)
    print(json.dumps({'generated_at_utc': out['generated_at_utc'], 'source_read_at': source_read_at,
                      'rows': len(out['rows']), 'counts': cnt}, ensure_ascii=False))


if __name__ == '__main__':
    main()
