"""No absent-commentator reason is published without a read taken inside that fixture's own window.

Owner 2026-12-09 (parent): a verdict from an out-of-window read is not a less accurate verdict, it is not a
verdict. On the 08 December file every one of the eleven reads sat outside its window - seven 13.6 hours
before kickoff, four 35 hours - and one of them said the channel lists a commentator the page does not,
written a day and a half before the page could have known. So the reason a row carries is gated on the read
behind it:

  * a page-based reason (page_has_no_broadcast_block, channel_listed_commentator_not_listed,
    source_says_not_announced_yet) must carry provenance.read_at_utc inside kickoff-30 .. kickoff-10;
  * any read_at_utc on any row must sit inside its own window, whatever the reason;
  * not_read_in_window and outside_the_34 carry no read by design and are not gated.

Exit 1 on any failure, so the run that would publish the reason goes red before the file is committed.

Owner 2026-12-09 (parent), second pass: a gate that only judged page-based reasons went green on a file whose
seventy-one rows had been relabelled `not_read_in_window` - the same hole with a new name, and the gate called
it a pass. So the gate also COUNTS every row whose reason stands without an in-window read behind it
(`reason_rows_without_in_window_read`; `outside_the_34` is a scope decision, not a read, and is counted apart),
records it in health/commentator_reads.json and health/health.json with `in_window_share`, and fails when that
count goes UP against the last recorded run. Equal or lower passes: the existing seventy-one must not stop the
feed, and no new one may join them.

`--by-day` prints, per day, how many reads fell inside their window out of all reads - the number the owner
asked to watch: it has to be 100%.
"""
import argparse
import datetime as dt
import os
import json
import sys

PAGE_REASONS = ('page_has_no_broadcast_block', 'channel_listed_commentator_not_listed',
                'source_says_not_announced_yet')
NO_READ_REASONS = ('not_read_in_window', 'outside_the_34')
WINDOW_OPEN_MIN = 30
WINDOW_CLOSE_MIN = 10


def parse(ts):
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def audit(absent_doc, centre_doc):
    kickoff = {r['match_key']: r.get('kickoff_utc') for r in (centre_doc.get('matches') or []) if r.get('match_key')}
    rows = absent_doc.get('rows') or []
    failures, reads, by_day = [], [], {}
    for r in rows:
        key = r.get('match_key') or ''
        reason = (r.get('reason') or '').strip()
        prov = r.get('provenance') or {}
        read_at = parse(prov.get('read_at_utc'))
        ko = parse(kickoff.get(key))
        if read_at:
            entry = {'match_key': key, 'reason': reason, 'read_at_utc': prov.get('read_at_utc'),
                     'source_url': prov.get('source_url')}
            if not ko:
                entry['minutes_before_kickoff'] = None
                entry['in_window'] = False
                failures.append(dict(entry, why='the centre has no kickoff for this match_key, so the read cannot '
                                                'be placed inside a window'))
            else:
                m = (ko - read_at).total_seconds() / 60.0
                in_window = WINDOW_CLOSE_MIN <= m <= WINDOW_OPEN_MIN
                entry['minutes_before_kickoff'] = int(m)
                entry['in_window'] = in_window
                day = read_at.astimezone(dt.timezone(dt.timedelta(hours=2))).date().isoformat()
                d = by_day.setdefault(day, {'reads': 0, 'in_window': 0})
                d['reads'] += 1
                d['in_window'] += 1 if in_window else 0
                if not in_window:
                    failures.append(dict(entry, why='read outside the window (kickoff-30 .. kickoff-10); it says '
                                                    'nothing about the commentator'))
            reads.append(entry)
        elif reason in PAGE_REASONS:
            failures.append({'match_key': key, 'reason': reason, 'read_at_utc': None, 'source_url': None,
                             'why': 'a page-based reason with no read behind it: nothing places it in the window'})
        elif reason and reason not in NO_READ_REASONS:
            failures.append({'match_key': key, 'reason': reason, 'read_at_utc': None, 'source_url': None,
                             'why': 'reason is not one of the five allowed values'})
    unsupported = [r for r in rows
                   if (r.get('reason') or '').strip() not in ('', 'outside_the_34')
                   and not any(e['match_key'] == r.get('match_key') and e.get('in_window') for e in reads)]
    summary = {'rows': len(rows), 'reads': len(reads),
               'reason_rows': sum(1 for r in rows if (r.get('reason') or '').strip()),
               'out_of_scope_rows': sum(1 for r in rows if (r.get('reason') or '').strip() == 'outside_the_34'),
               'reason_rows_without_in_window_read': len(unsupported),
               'unsupported_by_reason': {},
               'reads_in_window': sum(1 for e in reads if e.get('in_window')),
               'failures': len(failures), 'by_day': by_day}
    for r in unsupported:
        k = (r.get('reason') or '').strip()
        summary['unsupported_by_reason'][k] = summary['unsupported_by_reason'].get(k, 0) + 1
    if summary['reads']:
        summary['in_window_share'] = round(summary['reads_in_window'] / summary['reads'], 4)
    return summary, failures


def load_record(path):
    try:
        return json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def record_run(path, summary, now):
    """Append this run to the series and keep the reference at the lowest count seen.

    The reference ratchets down: a run that lowers the count moves it, so the next run is judged against the
    better state, and the count can only be allowed to sit still or fall.
    """
    doc = load_record(path)
    ref = doc.get('reference')
    cur = summary['reason_rows_without_in_window_read']
    if not isinstance(ref, int) or cur < ref:
        ref = cur
    hist = doc.get('history') or []
    hist.append({'at': now, 'reason_rows_without_in_window_read': cur,
                 'in_window_share': summary.get('in_window_share'), 'reads': summary['reads'],
                 'reads_in_window': summary['reads_in_window']})
    doc.update({'schema': 1, 'reference': ref, 'last_run': hist[-1], 'history': hist[-50:],
                'rule': 'a reason with no in-window read behind it is counted, never passed as a success; the '
                        'count may fall or stay, and a rise fails the run'})
    doc.setdefault('first_recorded_at', now)
    try:
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
    except OSError as e:
        print('::warning::could not write %s (%s); the count is printed but not recorded' % (path, e))
    return doc


def record_health(path, summary, reference, now):
    """Put the same two numbers in health/health.json, which is where a reader looks first."""
    doc = load_record(path)
    if not doc:
        return
    doc['commentator_reads'] = {
        'generated_at': now,
        'reason_rows_without_in_window_read': summary['reason_rows_without_in_window_read'],
        'reference': reference,
        'in_window_share': summary.get('in_window_share'),
        'reads': summary['reads'], 'reads_in_window': summary['reads_in_window'],
        'unsupported_by_reason': summary.get('unsupported_by_reason') or {},
    }
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
    except OSError as e:
        print('::warning::could not write %s (%s)' % (path, e))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--absent', default='pipeline/commentator_absent.json')
    ap.add_argument('--centre', default='match_center.json')
    ap.add_argument('--reads-record', default='health/commentator_reads.json')
    ap.add_argument('--health', default='health/health.json')
    ap.add_argument('--by-day', action='store_true')
    ap.add_argument('--no-record', action='store_true')
    ap.add_argument('--max-failures', type=int, default=40)
    a = ap.parse_args(argv)
    try:
        absent = json.load(open(a.absent, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('::error::commentator_absent.json cannot be read (%s); the gate cannot judge what would publish' % e)
        return 1
    try:
        centre = json.load(open(a.centre, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('::error::match_center.json cannot be read (%s)' % e)
        return 1
    summary, failures = audit(absent, centre)
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc = load_record(a.reads_record)
    reference = doc.get('reference')
    cur = summary['reason_rows_without_in_window_read']
    regression = isinstance(reference, int) and cur > reference
    if not a.no_record:
        doc = record_run(a.reads_record, summary, now)
        reference = doc.get('reference')
        record_health(a.health, summary, reference, now)
    print(json.dumps({'summary': summary, 'reference': reference, 'regression': regression,
                      'failures': failures[:a.max_failures]}, ensure_ascii=False, indent=1))
    print('reasons without an in-window read: %d (reference %s) | in-window reads: %d of %d'
          % (cur, reference, summary['reads_in_window'], summary['reads']))
    if failures:
        for f in failures[:a.max_failures]:
            print('::error::%s %s' % (f.get('match_key'), f.get('why')))
        print('::error::%d absent reason(s) would publish without an in-window read; the file is not committed'
              % len(failures))
        return 1
    if regression:
        print('::error::reasons without an in-window read rose from %d to %d: a new reason is being published '
              'with nothing behind it' % (reference, cur))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
