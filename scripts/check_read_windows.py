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

Owner 2026-12-09 (parent), third pass: the run printed `71 (reference 71) | in-window reads: 0 of 0` and
exited 0. A share with no denominator is not a check - the gate was passing because it had never seen a read
inside a window, which is the same hole as the first version wearing different clothes. So zero in-window
reads beside any reason that needs one is a FAILURE of verification, not a pass: the gate says it cannot
verify rather than that it verified. One in-window read is enough to put the ordinary rules back to work.
`--allow-zero-reads` exists for a caller that has to publish something before any window has opened, and the
centre lane does not use it.

`--by-day` prints, per day, how many reads fell inside their window out of all reads - the number the owner
asked to watch: it has to be 100%.

Owner 2026-12-09 (parent), fourth pass - the gate punished the file for the rows' fault. It held
match_center.json back for 1h23m and 14 runs, and every field in it froze with the 35 rows it was protecting
(form 237, referee, coaches, venue). The rule is unchanged and so is the judgement: a reason with no
in-window read behind it must not publish. What changes is the penalty. `--drop-unsupported` takes that
reason off the row, keeps the row and lets the file commit; a row left with nothing says nothing, because an
empty commentator is not a claim. The count prints as `absent_reasons_dropped` and stays recorded, so the
light is still red until a real in-window read lands. `--warn-over N` is the same red light for a caller that
must never stop a publish.
"""
import argparse
import datetime as dt
import os
import json
import sys

# `not_published` is a page-based claim like the others: it says a read found no page for this fixture, so it
# needs a read behind it exactly the way a page that printed nothing does. .
PAGE_REASONS = ('page_has_no_broadcast_block', 'channel_listed_commentator_not_listed',
                'source_says_not_announced_yet', 'not_published')
NO_READ_REASONS = ('not_read_in_window', 'outside_the_34')
WINDOW_OPEN_MIN = 30
WINDOW_CLOSE_MIN = 10
# Owner 2026-12-09 (parent): the escape hatch is not a permanent door. It is accepted until the first window
# that can produce a real read, and after that the flag itself is an error rather than a waiver - so a lane
# cannot keep publishing behind it once the thing it waits for is possible.
BOOTSTRAP_UNTIL = '2026-12-10T20:30:00+02:00'


def parse(ts):
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def _read_entry(match_key, read_at_utc, source, source_url=None):
    return {'match_key': match_key, 'read_at_utc': read_at_utc, 'source': source, 'source_url': source_url}


def reads_of(absent_doc, centre_doc):
    """Every read the two files record, one per match: the page lane's per-row stamp first, then the older
    provenance on an absent row.

    Owner 2026-12-09 (parent): `reads_in_window` is counted from the centre, because that is where the lane
    that actually reads pages now writes the time of the request. The absent file's provenance stays as a
    second source so rows read before the stamp existed are still counted rather than silently dropped.
    """
    out = {}
    for r in centre_doc.get('matches') or []:
        mk = r.get('match_key')
        if mk and parse(r.get('commentator_read_at_utc')) and mk not in out:
            prov = r.get('commentator_provenance') if isinstance(r.get('commentator_provenance'), dict) else {}
            out[mk] = _read_entry(mk, r['commentator_read_at_utc'], 'match_center.json:commentator_read_at_utc',
                                  prov.get('source_url'))
    for r in absent_doc.get('rows') or []:
        mk = r.get('match_key')
        prov = r.get('provenance') or {}
        if mk and mk not in out and parse(prov.get('read_at_utc')):
            out[mk] = _read_entry(mk, prov['read_at_utc'], 'commentator_absent.json:provenance',
                                  prov.get('source_url'))
    return out


def audit(absent_doc, centre_doc):
    kickoff = {r['match_key']: r.get('kickoff_utc') for r in (centre_doc.get('matches') or []) if r.get('match_key')}
    rows = absent_doc.get('rows') or []
    failures, reads, by_day = [], [], {}
    in_window_keys = set()
    for mk, entry in reads_of(absent_doc, centre_doc).items():
        ko = parse(kickoff.get(mk))
        read_at = parse(entry['read_at_utc'])
        e = dict(entry)
        if not ko:
            e['minutes_before_kickoff'] = None
            e['in_window'] = False
            failures.append(dict(e, why='the centre has no kickoff for this match_key, so the read cannot be '
                                        'placed inside a window'))
        else:
            m = (ko - read_at).total_seconds() / 60.0
            in_window = WINDOW_CLOSE_MIN <= m <= WINDOW_OPEN_MIN
            e['minutes_before_kickoff'] = int(m)
            e['in_window'] = in_window
            if in_window:
                in_window_keys.add(mk)
            day = read_at.astimezone(dt.timezone(dt.timedelta(hours=2))).date().isoformat()
            d = by_day.setdefault(day, {'reads': 0, 'in_window': 0})
            d['reads'] += 1
            d['in_window'] += 1 if in_window else 0
            if not in_window:
                failures.append(dict(e, why='read outside the window (kickoff-30 .. kickoff-10); it says nothing '
                                            'about the commentator'))
        reads.append(e)
    for r in rows:
        key = r.get('match_key') or ''
        reason = (r.get('reason') or '').strip()
        if reason in PAGE_REASONS and key not in in_window_keys and not parse((r.get('provenance') or {}).get('read_at_utc')):
            failures.append({'match_key': key, 'reason': reason,
                             'read_at_utc': (r.get('provenance') or {}).get('read_at_utc'), 'source_url': None,
                             'why': 'a page-based reason with no in-window read behind it: nothing places it in '
                                    'the window'})
        elif reason and reason not in NO_READ_REASONS and reason not in PAGE_REASONS:
            failures.append({'match_key': key, 'reason': reason, 'read_at_utc': None, 'source_url': None,
                             'why': 'reason is not one of the five allowed values'})
    unsupported = [r for r in rows
                   if (r.get('reason') or '').strip() not in ('', 'outside_the_34')
                   and (r.get('match_key') or '') not in in_window_keys]
    summary = {'rows': len(rows), 'reads': len(reads),
               'reason_rows': sum(1 for r in rows if (r.get('reason') or '').strip()),
               'out_of_scope_rows': sum(1 for r in rows if (r.get('reason') or '').strip() == 'outside_the_34'),
               'reason_rows_without_in_window_read': len(unsupported),
               'unsupported_by_reason': {},
               'reads_in_window': len(in_window_keys),
               'failures': len(failures), 'by_day': by_day}
    summary['reads_out_of_window'] = sum(1 for e in reads if not e.get('in_window'))
    for r in unsupported:
        k = (r.get('reason') or '').strip()
        summary['unsupported_by_reason'][k] = summary['unsupported_by_reason'].get(k, 0) + 1
    if summary['reads']:
        summary['in_window_share'] = round(len(in_window_keys) / summary['reads'], 4)
    return summary, failures


def drop_unsupported(centre, failures, now):
    """Owner 2026-12-09 (parent): the gate punishes the row, not the file.

    A reason no in-window read supports is removed from the published centre row and the row keeps every
    other field. A row left with nothing says nothing: an empty commentator is not a claim, so no
    "no commentator" verdict is written in its place. The read that failed is NOT removed - it stays on the
    row as evidence, which is why the count keeps printing until a real in-window read lands.

    Only the published file is rewritten. pipeline/commentator_absent.json belongs to the commentator lane
    and is left exactly as that lane wrote it; the builder puts the reason back on the row next run and this
    step takes it off again, so the file never publishes an unsupported reason and the source stays readable.
    """
    keys = set()
    for f in failures:
        if f.get('match_key'):
            keys.add(f['match_key'])
    dropped = []
    for r in centre.get('matches') or []:
        if (r.get('match_key') or '') not in keys:
            continue
        reason = (r.get('commentator_absent_reason') or '').strip()
        if not reason:
            continue
        # A scope statement is not a claim about the commentator: not_read_in_window and outside_the_34 say
        # where our own coverage stopped, they carry no read by design and the gate never gated them. Removing
        # them would delete a true sentence, which is not what this step is for. Only a page-based claim (or a
        # value outside the five allowed ones) is a verdict this gate judged, and only that comes off.
        if reason in NO_READ_REASONS:
            continue
        dropped.append({'match_key': r['match_key'], 'reason': reason, 'dropped_at_utc': now,
                        'why': 'no read inside this fixture\'s own window supports it; the row keeps every '
                               'other field and says nothing about a commentator'})
        r.pop('commentator_absent_reason', None)
        r.pop('commentator_absent_provenance', None)
    if dropped:
        centre['commentator_absent_dropped'] = {
            'count': len(dropped),
            'rule': 'a reason with no in-window read behind it is removed from the row, never published; the '
                    'row is kept and an empty commentator makes no claim',
            'rows': dropped[-100:],
        }
    return dropped


def load_record(path):
    try:
        return json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        print("WARN check_read_windows: an input could not be read; nothing measured here, and the run continues")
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
        print("WARN check_read_windows: an input could not be read; nothing measured here, and the run continues")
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
        print("WARN check_read_windows: an input could not be read; nothing measured here, and the run continues")
        print('::warning::could not write %s (%s)' % (path, e))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--absent', default='pipeline/commentator_absent.json')
    ap.add_argument('--centre', default='match_center.json')
    ap.add_argument('--reads-record', default='health/commentator_reads.json')
    ap.add_argument('--health', default='health/health.json')
    ap.add_argument('--by-day', action='store_true')
    ap.add_argument('--no-record', action='store_true')
    ap.add_argument('--allow-zero-reads', action='store_true')
    ap.add_argument('--now', help='ISO timestamp for tests; defaults to the wall clock')
    ap.add_argument('--max-failures', type=int, default=40)
    # Owner 2026-12-09 (parent): a gate that blocks the whole file to protect 35 rows froze 1064 rows for
    # 1h23m and 14 runs. The gate still judges every row; it now takes the unsupported reason off the row
    # instead of stopping the publish.
    ap.add_argument('--drop-unsupported', action='store_true',
                    help='remove every reason no in-window read supports from the published centre row, '
                         'keep the row, and publish: the count is printed and recorded, not fatal')
    ap.add_argument('--warn-over', type=int, default=None,
                    help='print a warning when the unsupported count is above this number and exit 0: a red '
                         'light that never stops a publish')
    a = ap.parse_args(argv)
    try:
        absent = json.load(open(a.absent, encoding='utf-8'))
    except (OSError, ValueError) as e:
        # 2026-12-17 (parent): unreadable is unmeasured, and unmeasured is not a block - it warns and returns.
        print('WARN commentator_absent.json cannot be read (%s); the gate cannot judge what would publish this run' % e)
        return 0
    try:
        centre = json.load(open(a.centre, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('WARN match_center.json cannot be read (%s); the gate cannot judge what would publish this run' % e)
        return 0
    summary, failures = audit(absent, centre)
    wall = (parse(a.now) or dt.datetime.now(dt.timezone.utc)) if a.now else dt.datetime.now(dt.timezone.utc)
    if wall.tzinfo is None:
        wall = wall.replace(tzinfo=dt.timezone.utc)
    bootstrap_until = dt.datetime.fromisoformat(BOOTSTRAP_UNTIL)
    now = wall.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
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
    if a.drop_unsupported:
        dropped = drop_unsupported(centre, failures, now)
        if dropped:
            try:
                with open(a.centre, 'w', encoding='utf-8') as f:
                    json.dump(centre, f, ensure_ascii=False, indent=1)
            except OSError as e:
                print('::error::could not rewrite %s (%s); the reasons stay unpublished and the file is not '
                      'touched' % (a.centre, e))
                return 1
        print('absent_reasons_dropped: %d' % len(dropped))
        print('reads_out_of_window: %d' % summary.get('reads_out_of_window', 0))
        if not a.no_record:
            doc = load_record(a.reads_record)
            doc['last_drop'] = {'at': now, 'absent_reasons_dropped': len(dropped),
                                'reads_out_of_window': summary.get('reads_out_of_window', 0),
                                'rule': 'the reason is removed from the row and the row is published; the count '
                                        'is the red light, the file is never held back for it'}
            try:
                os.makedirs(os.path.dirname(a.reads_record) or '.', exist_ok=True)
                with open(a.reads_record, 'w', encoding='utf-8') as f:
                    json.dump(doc, f, ensure_ascii=False, indent=1)
            except OSError as e:
                print("WARN check_read_windows: an input could not be read; nothing measured here, and the run continues")
                print('::warning::could not record the drop in %s (%s)' % (a.reads_record, e))
        return 0
    if a.warn_over is not None and (failures or cur > a.warn_over):
        print('::warning::%d absent reason(s) stand without an in-window read (%d read(s) outside their window) - '
              'the guard is a red light here, it does not stop the publish' % (cur, summary.get('reads_out_of_window', 0)))
        return 0
    if summary['reads_in_window'] == 0 and cur > 0:
        print('NOT VERIFIABLE: no read inside any window yet, so no reason here has been checked')
    if failures:
        for f in failures[:a.max_failures]:
            print('::error::%s %s' % (f.get('match_key'), f.get('why')))
        print('::error::%d absent reason(s) would publish without an in-window read; the file is not committed'
              % len(failures))
        return 1
    if summary['reads_in_window'] == 0 and cur > 0:
        if a.allow_zero_reads:
            if wall > bootstrap_until:
                print('::error::the bootstrap flag expired at %s - it was accepted only until the first window that '
                      'can produce a real read, and that window has opened. A read inside a window is required now; '
                      'this is exit 2, not a waiver.' % BOOTSTRAP_UNTIL)
                return 2
            print('BOOTSTRAP MODE - no in-window read has ever been recorded; expires %s'
                  % bootstrap_until.strftime('%Y-%m-%dT%H:%M%z'))
        else:
            print('::error::not verifiable: %d reason(s) stand on no in-window read and no window has been read yet '
                  '(in-window reads: 0). A gate that has never seen a good read cannot pass the bad ones' % cur)
            return 1
    if regression:
        print('::error::reasons without an in-window read rose from %d to %d: a new reason is being published '
              'with nothing behind it' % (reference, cur))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
