#!/usr/bin/env python3
"""Every published file, measured against the state contract (docs/state-contract.md).

This is S2 of the contract: it judges, it never writes, and it publishes a number per file so the migration has a
before and an after rather than a claim. The JSON it prints is the baseline; the step that publishes it stages
`health/state_contract.json` in its own commit (§10.3), because a guard that writes its own baseline is a guard
that writes the tree it guards.

Measured 2026-12-11 on 5f5737c, the reason each clause exists:
  - `match_center.json` carried `state` and `status` in the same row with the same word and two different counts
    (424 `not_started` against 467). Two fields, one word, two meanings (§4.1).
  - 2,199 `*_reason` fields across 22 files held sentences; `match_satellite_verified.json` held 805
    `access_evidence` strings. A sentence cannot be counted or asserted (§3.5, §5.2).
  - `match_stats.json` published 41 rows with empty `stats` and 40 with no `stats_absent` (§6.2).
  - 155 rows carried the reader inside the state (`single_source_365scores`), and 91 carried one of five labels
    for "not from a full read" (§4.3, §4.5).

Usage:
  state_contract_guard.py                 report, exit 0 (the numbers)
  state_contract_guard.py --json          one JSON object on stdout
  state_contract_guard.py --enforce       exit 1 for a file that claims `state_contract: "1"` and breaks a clause
  state_contract_guard.py --file NAME     one file only
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import published_state as P  # noqa: E402

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The root files that are not served data: the index itself and the ones make_state.py SKIPs by name.
NOT_SERVED = {'state.json', 'manifest.json'}

STATE_FIELD = re.compile(r'(^|_)(state|status|absent|probed)$', re.I)
PROSE_FIELD = re.compile(r'(^|_)evidence$|(^|_)source$|(^|_)reason$', re.I)
# Words this repo used for "there is no value" before the contract. The list is not the vocabulary: it is what the
# guard looks for so the number of old words can go to zero. A new word that is not on it is caught by the
# registered-vocabulary check instead.
LEGACY_ABSENCE = re.compile(
    r'^(not_published|not_published_yet|not_announced|not_announced_yet|not_checked|not_attempted|not_parsed|'
    r'unreadable|could_not_read|page_read_failed|not_listed|no_rows|no_table|no_table_in_source|no_link|no-source|'
    r'none_available|not_started|missing|never_read|not_found|not_in_this_run|no_data|unknown_state)$', re.I)


def served_files():
    out = []
    for name in sorted(os.listdir(ROOT)):
        if name.endswith('.json') and name not in NOT_SERVED:
            out.append(name)
    health = os.path.join(ROOT, 'health')
    if os.path.isdir(health):
        for name in sorted(os.listdir(health)):
            if name.endswith('.json'):
                out.append('health/' + name)
    return out


def rows_of(doc):
    """The rows a file publishes: its largest list of objects, so a row-level check has rows to walk."""
    best = []
    for value in doc.values():
        if isinstance(value, list) and value and isinstance(value[0], dict) and len(value) > len(best):
            best = value
    return best


def measure(name, doc):
    rows = rows_of(doc)
    counts = {'rows': len(rows)}
    bare = set()
    state_values = set()
    legacy = set()
    prose = 0
    empty_unrecorded = 0
    for row in rows:
        for key, value in row.items():
            if key in ('state', 'status'):
                bare.add(key)
            if STATE_FIELD.search(key) and isinstance(value, (str, bool, int, float)):
                text = str(value)
                state_values.add(text)
                if LEGACY_ABSENCE.match(text):
                    legacy.add(text)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool) and value not in ('', None):
                continue
            if key.endswith(('_absent', '_state')) or key in ('state', 'status'):
                continue
            if isinstance(value, (list, dict)) and value:
                continue
            if key + '_absent' in row or key + '_state' in row:
                continue
            covered = False
            if isinstance(row.get('fields'), dict):
                for group, (names, _marker) in P.GROUPS.items():
                    if key in names and group in row['fields']:
                        covered = True
                        break
                if not covered and key == 'stats' and 'stats' in row['fields']:
                    covered = True
            if not covered:
                empty_unrecorded += 1
        for key, value in row.items():
            if PROSE_FIELD.search(key) and isinstance(value, str) and len(value) > 40:
                prose += 1
    with_channels = [r for r in rows if isinstance(r.get('channels'), list) and r['channels']]
    satellites = [s for r in with_channels for c in r['channels'] if isinstance(c, dict)
                  for s in (c.get('satellites') or []) if isinstance(s, dict)]
    tuned = [s for s in satellites if s.get('frequency_mhz') not in (None, '', 0)
             or s.get('frequency') not in (None, '', 0)]
    # A row that names a channel but carries no channels[]: counted, not refused. The array is preferred by the app,
    # so a flat name alone reaches the screen without a frequency - a gap worth seeing, not a broken row.
    channel_without_array = sum(1 for r in rows
                                if str(r.get('channel_ar') or '').strip()
                                and not (isinstance(r.get('channels'), list) and r['channels']))
    shaped = [r for r in rows if isinstance(r.get('fields'), dict)]
    used = set()
    for r in shaped:
        used |= set(r['fields'])
    groups_missing = sum(1 for r in shaped for g in used if g not in r['fields'])
    counters = [k for k, v in doc.items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    unregistered = [c for c in counters if c not in P.COUNTERS.get(name, {})]
    counts.update({
        'bare_state_or_status': sorted(bare),
        'distinct_state_values': len(state_values),
        'legacy_absence_words': sorted(legacy),
        'empty_fields_without_reason': empty_unrecorded,
        'prose_provenance_fields': prose,
        'counters': len(counters),
        'unregistered_counters': unregistered,
        'state_contract': doc.get('state_contract'),
        'rows_carrying_the_new_shape': len(shaped),
        'rows_with_channels_array': len(with_channels),
        'satellites_in_arrays': len(satellites),
        'satellites_with_a_frequency': len(tuned),
        'channel_without_array': channel_without_array,
        'groups_without_a_record': groups_missing,
    })
    return counts


def judge(name, counts):
    """The clauses this file breaks, in the order of the contract. A file with a marker is held to all of them."""
    broken = []
    if counts['bare_state_or_status']:
        broken.append('§4.1 bare state/status: ' + ', '.join(counts['bare_state_or_status']))
    if counts['legacy_absence_words']:
        broken.append('§3.2 absence words outside the dictionary: %d' % len(counts['legacy_absence_words']))
    if counts['empty_fields_without_reason']:
        broken.append('§6.2 empty fields with no absence record: %d' % counts['empty_fields_without_reason'])
    if counts.get('groups_without_a_record'):
        broken.append('§B1 groups with no absence record: %d' % counts['groups_without_a_record'])
    if counts['prose_provenance_fields']:
        broken.append('§5.2 provenance held as prose: %d' % counts['prose_provenance_fields'])
    return broken


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--enforce', action='store_true')
    parser.add_argument('--file')
    args = parser.parse_args(argv)

    files = [args.file] if args.file else served_files()
    report = {'schema': 'state-contract-audit/1', 'contract': P.STATE_CONTRACT_VERSION,
              'measured_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'files': {}}
    for name in files:
        path = os.path.join(ROOT, name)
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            report['files'][name] = {'unreadable': str(e)}
            continue
        if not isinstance(doc, dict):
            continue
        counts = measure(name, doc)
        counts['breaks'] = judge(name, counts)
        report['files'][name] = counts

    # §B7: a file that had channels[] and lost them is refused. The comparison is against the last published audit
    # (health/state_contract.json), which this guard reads and never writes. Without it the guard can only see this
    # run, and an array that stops being published looks exactly like a file that never had one.
    previous = {}
    baseline_path = os.path.join(ROOT, 'health', 'state_contract.json')
    try:
        with open(baseline_path, encoding='utf-8') as fh:
            previous = (json.load(fh) or {}).get('files') or {}
    except (OSError, ValueError):
        previous = {}
    for name, counts in report['files'].items():
        if not isinstance(counts, dict):
            continue
        was = (previous.get(name) or {}).get('rows_with_channels_array')
        now = counts.get('rows_with_channels_array')
        if isinstance(was, int) and isinstance(now, int) and now < was:
            counts.setdefault('breaks', []).append(
                '§B7 channels[] regressed: %d row(s) carried the array in the last audit, %d now' % (was, now))

    marked = {n: f for n, f in report['files'].items() if isinstance(f, dict) and f.get('state_contract')}
    report['totals'] = {
        'files': len(report['files']),
        'files_with_a_state_field': sum(1 for f in report['files'].values() if isinstance(f, dict) and f.get('distinct_state_values')),
        'marked_migrated': len(marked),
        'files_breaking_a_clause': sum(1 for f in report['files'].values() if isinstance(f, dict) and f.get('breaks')),
        'empty_fields_without_reason': sum(f.get('empty_fields_without_reason', 0) for f in report['files'].values() if isinstance(f, dict)),
        'prose_provenance_fields': sum(f.get('prose_provenance_fields', 0) for f in report['files'].values() if isinstance(f, dict)),
        'bare_state_or_status_files': sum(1 for f in report['files'].values() if isinstance(f, dict) and f.get('bare_state_or_status')),
        'legacy_absence_words': sum(len(f.get('legacy_absence_words', [])) for f in report['files'].values() if isinstance(f, dict)),
        'unregistered_counters': sum(len(f.get('unregistered_counters', [])) for f in report['files'].values() if isinstance(f, dict)),
        'rows_with_channels_array': sum(f.get('rows_with_channels_array', 0) for f in report['files'].values() if isinstance(f, dict)),
        'satellites_in_arrays': sum(f.get('satellites_in_arrays', 0) for f in report['files'].values() if isinstance(f, dict)),
        'satellites_with_a_frequency': sum(f.get('satellites_with_a_frequency', 0) for f in report['files'].values() if isinstance(f, dict)),
        'channel_without_array': sum(f.get('channel_without_array', 0) for f in report['files'].values() if isinstance(f, dict)),
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True))
    else:
        t = report['totals']
        print('files in scope: %d | with a state field: %d | marked migrated: %d'
              % (t['files'], t['files_with_a_state_field'], t['marked_migrated']))
        print('files breaking a clause: %d' % t['files_breaking_a_clause'])
        print('empty fields with no absence record: %d' % t['empty_fields_without_reason'])
        print('provenance held as prose: %d' % t['prose_provenance_fields'])
        print('files with a bare state/status: %d' % t['bare_state_or_status_files'])
        print('legacy absence words in use: %d' % t['legacy_absence_words'])
        print('counters with no registered derivation: %d' % t['unregistered_counters'])
        for name in sorted(report['files']):
            f = report['files'][name]
            if isinstance(f, dict) and f.get('breaks'):
                print('  ! %s: %s' % (name, ' | '.join(f['breaks'])))
        judged = t['files']
        refused = t['files_breaking_a_clause']
        no_array = sum(f.get('channel_without_array', 0) for f in report['files'].values() if isinstance(f, dict))
        print('judged %d · accepted %d · refused %d · channel_without_array %d'
              % (judged, judged - refused, refused, no_array))
        print('RESULT: %s' % ('CLEAN' if not refused else 'BREAKS'))

    if args.enforce:
        bad = [n for n, f in marked.items() if f.get('breaks')]
        if bad:
            for name in bad:
                print('::error::%s claims state_contract %r and breaks: %s'
                      % (name, marked[name].get('state_contract'), ' | '.join(marked[name]['breaks'])))
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
