#!/usr/bin/env python3
"""Clear the provenance records the lanes wrote wrong, in the published file, once.

Pipeline parent 2026-12-10 (0224): four records in match_channels.json say something untrue about their own row, and
each one is cleared by the lane that should have written it right, not by editing the file by hand:

  self_key    47 rows name their own live match_key as a retired key (26 in rejected_legacy_keys, 21 in legacy_keys,
              3 in rekeyed_from). Cleared by match_identity.drop_self_keys, the one function that owns the rule, which
              scripts/apply_channel_key_repair.py now calls after the key is final.

  restored    Rows whose kickoff_policy says `restored_from_source`:
                * a row whose own source list states another time, and which records no change, gets
                  kickoff_corrected_from / kickoff_corrected_source / kickoff_corrected_note - the shape
                  scripts/apply_kickoff_contract.py has written since 2026-12-07 (11 rows);
                * a row with no source at all gets kickoff_conflict naming that. Which value is right cannot be read
                  off such a row and this lane does not decide it (2 rows).

  null_record Rows carrying `kickoff_corrected_from: null`, written by the contract lane when the row had no time to
              correct from. A null in a record field is a record of nothing, so it is dropped (9 rows).

The lane never invents a value. Every field it writes is read off the row it writes to: the retired key, the source
list, the conflict. It writes through feed_stamp.save_feed, so the file's marker moves only when the content does, and
it is idempotent: a second run finds nothing and writes nothing.

usage: repair_row_provenance.py [--root DIR] [--dry-run]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
sys.path.insert(0, HERE)
from feed_stamp import save_feed            # noqa: E402  the one place a feed's marker moves
from match_identity import drop_self_keys   # noqa: E402  the one owner of "a key is not its own retired key"

CHANNELS = 'match_channels.json'


def text(v):
    return str(v or '').strip()


def iso(v):
    return isinstance(v, str) and len(v) == 20 and v.endswith('Z')


def hours_apart(a, b):
    """How far apart two recorded moments are, in whole hours, or None when they are not both moments."""
    if not (iso(a) and iso(b)):
        return None
    import datetime as dt
    try:
        d = dt.datetime.strptime(a, '%Y-%m-%dT%H:%M:%SZ') - dt.datetime.strptime(b, '%Y-%m-%dT%H:%M:%SZ')
    except ValueError:
        return None
    secs = d.total_seconds()
    return int(secs // 3600) if secs % 3600 == 0 else None


def clear_null_record(row):
    """A correction record whose value is null is not a record, and its note describes nothing.

    The three fields are one record: the value the time was, the page that states the new one, and the note. Nine rows
    carried `kickoff_corrected_from: null` beside a note saying the key was generated from a corrected time - a
    sentence about a correction that never happened, because the row had no time to correct from. The writer is fixed
    in scripts/apply_kickoff_contract.py; the remains go together here.
    """
    if 'kickoff_corrected_from' in row and not iso(row.get('kickoff_corrected_from')):
        for f in ('kickoff_corrected_from', 'kickoff_corrected_note', 'kickoff_corrected_source'):
            row.pop(f, None)
        return True
    return False


def record_restoration(row):
    """A row that says it restored a source's time has to name what it restored, or say it cannot."""
    if text(row.get('kickoff_policy')) != 'restored_from_source':
        return None
    if isinstance(row.get('kickoff_conflict'), dict):
        return None
    ko = text(row.get('kickoff_utc'))
    srcs = [s for s in (row.get('kickoff_sources') or []) if isinstance(s, dict)]
    if not srcs:
        # The policy says a source held this time and the row lists no source at all. That is the conflict, and it
        # is recorded even when a value was written: the value names what the time was, not what backs it.
        row['kickoff_conflict'] = {'rejected_reading': None,
                                   'why': 'restored_from_source_with_no_source',
                                   'kept_time_utc': ko}
        return 'conflict: no source on the row'
    if iso(row.get('kickoff_corrected_from')):
        return None
    other = [s for s in srcs if text(s.get('value_utc')) and s.get('value_utc') != ko]
    if not other:
        return None
    values = sorted({text(s.get('value_utc')) for s in other})
    if len(values) > 1:
        row['kickoff_conflict'] = {'rejected_reading': [dict(s) for s in other],
                                   'why': 'restored_from_source_many_readings',
                                   'kept_time_utc': ko}
        return 'conflict: %d readings disagree' % len(values)
    s = other[0]
    row['kickoff_corrected_from'] = s['value_utc']
    if text(s.get('url')):
        row['kickoff_corrected_source'] = s['url']
    gap = hours_apart(s['value_utc'], ko)
    row['kickoff_corrected_note'] = (
        'the row publishes %s and the only read on it states %s%s; nothing recorded the change, so this field names '
        'the value the row\'s own source list still carries'
        % (ko, s['value_utc'], (' (%d hours later)' % gap) if gap else ''))
    return 'corrected_from %s' % s['value_utc']


def repair(doc):
    """Clear every record the rules above name. Returns the counts and the keys it touched."""
    out = {'self_key': [], 'restored': [], 'null_record': []}
    for row in doc.get('matches') or []:
        key = text(row.get('match_key')) or '<no key>'
        before = json.dumps(row, sort_keys=True, ensure_ascii=False)
        drop_self_keys(row)
        if json.dumps(row, sort_keys=True, ensure_ascii=False) != before:
            out['self_key'].append(key)
            before = json.dumps(row, sort_keys=True, ensure_ascii=False)
        if clear_null_record(row):
            out['null_record'].append(key)
        what = record_restoration(row)
        if what:
            out['restored'].append((key, what))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    path = os.path.join(a.root, CHANNELS)
    doc = json.load(open(path, encoding='utf-8'))
    res = repair(doc)
    print('self_key    cleared %d row(s)' % len(res['self_key']))
    _cf = sum(1 for _k, what in res['restored'] if what.startswith('corrected_from'))
    print('restored    recorded %d row(s): %d kickoff_corrected_from, %d kickoff_conflict'
          % (len(res['restored']), _cf, len(res['restored']) - _cf))
    for key, what in res['restored']:
        print('   %-34s %s' % (key, what))
    print('null_record dropped %d row(s)' % len(res['null_record']))
    if a.dry_run:
        print('dry run: nothing written')
        return 0
    if not (res['self_key'] or res['restored'] or res['null_record']):
        print('nothing to repair: the file already says where every row came from')
        return 0
    save_feed(path, doc)
    print('wrote %s' % path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
