# -*- coding: utf-8 -*-
"""One line per (channel, satellite) in channels_frequencies.json.

Why this exists
---------------
The same channel was published twice on one satellite - `mbcaction` on 7.3W at both 11559 V and 11553.9 V, and
`thmanyah1` on 26.0E at both 11919 H and 12016.2 V - and the channel window on the phone drew both, so one channel
looked like two. A second line on a *different* satellite is a real fact and stays: 43 channels carry those.

The rule (parent 2026-12-14 17:48), applied to one position at a time:
  1. `status: confirmed` wins over `single_witness` / `recorded` / `unverified`;
  2. if both are the same status, `primary_line: true` wins;
  3. if still level, the line from the documented registry (LyngSat, Flysat, Sporsat, Nilesat, the broadcaster's own
     page) wins over a line that only KingOfSat's map carries;
  4. the loser is never deleted silently: it goes into `frequency_lines_dropped_log` with its value, its sources and
     the time they were read.

Usage
-----
    python3 scripts/dedupe_channel_lines.py            # report only
    python3 scripts/dedupe_channel_lines.py --write    # write channels_frequencies.json
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREQ = os.path.join(ROOT, 'channels_frequencies.json')

# strongest first. `broadcaster_confirmed` is the broadcaster's own page, which outranks a third-party "confirmed".
STATUS_RANK = {'broadcaster_confirmed': 5, 'confirmed': 4, 'recorded': 3, 'single_witness': 2, 'open_alternative': 1}
# a source that lists the channel on the transponder, not only that the transponder exists
DOCUMENTED = ('lyngsat', 'flysat', 'sporsat', 'nilesat', 'thmanyah', 'official', 'broadcaster', 'help article')
_READ_AT = re.compile(r'(?:checked|read|updated|verified)[^0-9]{0,12}(\d{4}-\d{2}-\d{2}[T ]?[\d:]*)', re.I)


def pos_key(line):
    return str(line.get('position') or '').strip().upper().replace(' ', '')


def source_text(line):
    return ' '.join(str(s) for s in (line.get('sources') or [])).lower()


def rank(line):
    st = STATUS_RANK.get(str(line.get('status') or ''), 0)
    primary = 1 if line.get('primary_line') else 0
    documented = 1 if any(w in source_text(line) for w in DOCUMENTED) else 0
    from_card = 0 if line.get('freq_source') == 'card' else 1
    has_tune = 1 if line.get('frequency_tune_mhz') else 0
    return (st, primary, documented, from_card, has_tune)


def read_at(line):
    for s in line.get('sources') or []:
        m = _READ_AT.search(str(s))
        if m:
            return m.group(1).strip()
    return None


def why(kept, dropped):
    ks, ds = STATUS_RANK.get(str(kept.get('status') or ''), 0), STATUS_RANK.get(str(dropped.get('status') or ''), 0)
    if ks != ds:
        return 'status: %s beats %s' % (kept.get('status'), dropped.get('status'))
    if bool(kept.get('primary_line')) != bool(dropped.get('primary_line')):
        return 'primary_line: %s is the primary line' % ('kept' if kept.get('primary_line') else 'dropped')
    kd = any(w in source_text(kept) for w in DOCUMENTED)
    dd = any(w in source_text(dropped) for w in DOCUMENTED)
    if kd != dd:
        return 'documented registry beats %s' % ('the KingOfSat map' if kd else 'a documented page')
    return 'same status, same weight: the first line on the position is kept'


def dedupe(doc, stamp=None):
    """Drop the weaker of any two lines a channel carries on one position. Returns the log."""
    stamp = stamp or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    log = []
    for ch in doc.get('channels') or []:
        lines = [s for s in ch.get('satellites') or [] if s.get('frequency')]
        if len(lines) < 2:
            continue
        groups = {}
        for s in lines:
            groups.setdefault(pos_key(s), []).append(s)
        for pos, group in groups.items():
            if len(group) < 2:
                continue
            group_sorted = sorted(group, key=rank, reverse=True)
            kept = group_sorted[0]
            for dropped in group_sorted[1:]:
                log.append({
                    'channel_id': ch.get('channel_id'),
                    'channel_ar': ch.get('channel_ar'),
                    'position': pos,
                    'kept': {k: kept.get(k) for k in ('satellite', 'position', 'frequency', 'polarity',
                                                      'symbol_rate', 'fec', 'status', 'primary_line',
                                                      'freq_source', 'source_count', 'sources')},
                    'dropped': {k: dropped.get(k) for k in ('satellite', 'position', 'frequency', 'polarity',
                                                            'symbol_rate', 'fec', 'status', 'primary_line', 'role',
                                                            'freq_source', 'source_count', 'sources')},
                    'dropped_read_at': read_at(dropped),
                    'dropped_read_at_reason': None if read_at(dropped) else 'the dropped line names no source, so it has no read time',
                    'reason': why(kept, dropped),
                    'decided_at_utc': stamp,
                })
                ch['satellites'] = [s for s in ch.get('satellites') or [] if s is not dropped]
    if log:
        previous = doc.get('frequency_lines_dropped_log') or []
        keys = {(e.get('channel_id'), e.get('position'), (e.get('dropped') or {}).get('frequency')) for e in previous}
        for entry in log:
            k = (entry['channel_id'], entry['position'], entry['dropped'].get('frequency'))
            if k not in keys:
                previous.append(entry)
        doc['frequency_lines_dropped_log'] = previous
    return log


def offenders(doc):
    out = []
    for ch in doc.get('channels') or []:
        pos = [pos_key(s) for s in ch.get('satellites') or [] if s.get('frequency')]
        if len(pos) != len(set(pos)):
            out.append((ch.get('channel_id'), pos))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    doc = json.load(open(FREQ, encoding='utf-8'))
    before = offenders(doc)
    log = dedupe(doc)
    after = offenders(doc)
    print(json.dumps({'channels_with_two_lines_on_one_position_before': len(before),
                      'channels_with_two_lines_on_one_position_after': len(after),
                      'lines_dropped_now': len(log),
                      'log_size': len(doc.get('frequency_lines_dropped_log') or []),
                      'dropped': [{ 'channel_id': e['channel_id'], 'position': e['position'],
                                    'frequency': e['dropped'].get('frequency'),
                                    'status': e['dropped'].get('status'),
                                    'read_at': e['dropped_read_at'], 'reason': e['reason']} for e in log]},
                     ensure_ascii=False))
    if args.write:
        # Owner 2026-12-19 (parent 19:33 EET): this file is published, so it is written through the one writer
        # every published file goes through - that is where the Latin-digit conversion and the write stamp live.
        import feed_stamp
        _changed, _stamp = feed_stamp.save_feed(FREQ, doc)
        print('written channels_frequencies.json (changed=%s)' % _changed)
    return 0


if __name__ == '__main__':
    sys.exit(main())
