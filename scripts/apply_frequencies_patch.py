#!/usr/bin/env python3
"""Apply a frequencies patch to channels_frequencies.json, and make verified_in_round mean one thing.

Owner 2026-12-07 (parent): the frequency lane owns the numbers; this repo owns the file. A patch is applied here, by
the one writer, so the file never has two authors. Two keys are accepted, and they mean different things:

  satellites       the authoritative line list for that channel: the row's lines become exactly these, so a line the
                   patch drops is dropped (Thmanyah's 12016 V tracker row, for instance).
  satellite_patch  a line patch: the line matching the same satellite, position and polarity is replaced and the
                   channel's other lines are kept, which is what the ON Sport 12015 V lower/SD row needs.

verified_in_round is derived here, never copied: it is true only when the same verdict that decides `status` met the
evidence bar - a verified status, two or more independent sources, and no unresolved conflict. A single-source row
must never read as verified on a card, and a row can be checked this round yet fail verification: that belongs in the
line's note, not in this boolean.

Usage: apply_frequencies_patch.py --patch <patch.json> [--file channels_frequencies.json] [--write] [--json]
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sys

import feed_stamp

VERIFIED_STATUSES = ('confirmed', 'broadcaster_confirmed')

FIELD_NOTE = (
    'verified_in_round is derived in the same pass as status: true only when status is confirmed or '
    'broadcaster_confirmed, the line carries two or more independent sources and it has no unresolved conflict. '
    'A line can be checked in a round and still fail that bar; the check is written in its sources, never into this '
    'boolean. recent_changes is ledger-supplied text carried from the frequencies lane ledger - it is not computed '
    'here and nothing in this repo reads it.'
)


def line_sources(line):
    return line.get('sources') or []


def source_count(line):
    n = line.get('source_count')
    if isinstance(n, int):
        return n
    return len(line_sources(line))


def verified_in_round(line):
    """The one rule. Derived from the same facts as status, never carried from the patch."""
    if line.get('conflict_id'):
        return False
    if str(line.get('status') or '').strip() not in VERIFIED_STATUSES:
        return False
    return source_count(line) >= 2


def line_key(line):
    return (str(line.get('satellite') or '').strip(), str(line.get('position') or '').strip(),
            str(line.get('polarity') or '').strip().upper())


def describe(line):
    return '%s %s %s%s %s %s' % (line.get('satellite'), line.get('position'), line.get('frequency'),
                                 line.get('polarity'), line.get('symbol_rate'), line.get('fec'))


def apply_entry(row, entry, stamp=None):
    """(changed, notes, dropped) for one channel row and one patch entry."""
    notes, dropped = [], []
    key = 'satellites' if 'satellites' in entry else ('satellite_patch' if 'satellite_patch' in entry else None)
    if key is None:
        return False, ['%s: no satellites or satellite_patch key, skipped' % entry.get('channel_id')], dropped
    incoming = [dict(x) for x in (entry.get(key) or [])]
    for line in incoming:
        # The number a viewer types, in the shape this file already uses: the whole MHz the receiver is set to, with
        # the kind that says where it came from. A patch states the transponder, so the tune is that same number and
        # never a second, different one.
        if line.get('frequency_tune_mhz') is None and line.get('frequency') is not None:
            line['frequency_tune_mhz'] = int(float(line['frequency']))
            line.setdefault('frequency_tune_source',
                            'the line itself: the centre is a whole MHz' if float(line['frequency']) == int(float(line['frequency']))
                            else 'frequencies lane patch, registry stamp %s' % (stamp or 'unstated'))
        if line.get('frequency_tune') is None and line.get('frequency_tune_mhz') is not None:
            line['frequency_tune'] = line['frequency_tune_mhz']
            # a tune is recorded, never computed: this one came with the patch, so the patch is where it came from
            line.setdefault('frequency_tune_source', 'frequencies lane patch, registry stamp %s' % (stamp or 'unstated'))
        if line.get('frequency_tune_kind') is None:
            line['frequency_tune_kind'] = 'stated'
        line['verified_in_round'] = verified_in_round(line)
    if key == 'satellites':
        before = row.get('satellites') or []
        before_keys = {line_key(x) for x in before}
        dropped = [describe(x) for x in before if line_key(x) not in {line_key(y) for y in incoming}]
        row['satellites'] = incoming
        notes.append('%s: lines replaced (%d -> %d)' % (entry.get('channel_id'), len(before), len(incoming)))
    else:
        lines = row.setdefault('satellites', [])
        for line in incoming:
            hit = None
            for cand in lines:
                if line_key(cand) == line_key(line) and bool(cand.get('primary_line')) == bool(line.get('primary_line')):
                    hit = cand
                    break
            if hit is None:
                for cand in lines:
                    if line_key(cand) == line_key(line):
                        hit = cand
                        break
            if hit is None:
                lines.append(line)
                notes.append('%s: line added %s' % (entry.get('channel_id'), describe(line)))
            else:
                was = describe(hit)
                hit.clear()
                hit.update(line)
                notes.append('%s: line patched %s -> %s' % (entry.get('channel_id'), was, describe(line)))
    if entry.get('channel_ar'):
        row['channel_ar'] = entry['channel_ar']
    return True, notes, dropped


def recount(doc, dropped_total=0, dropped_names=()):
    """The counters the file states about itself, recomputed from the lines it now holds."""
    channels = doc.get('channels') or []
    lines = [s for c in channels for s in (c.get('satellites') or [])]
    counts = doc.setdefault('counts', {})
    counts['channels'] = len(channels)
    counts['lines'] = len(lines)
    counts['with_frequency'] = sum(1 for c in channels
                                   if any(s.get('frequency') is not None for s in (c.get('satellites') or [])))
    # with_frequency and with_two_sources are the feed lane's own channel-level counters: this script does not
    # redefine what they count, it only keeps them true for the rows it touched. The line-level flag gets its own
    # counter, because that is the number a reader wants beside the rule.
    counts['verified_in_round'] = sum(1 for s in lines if s.get('verified_in_round'))
    counts['verified_in_round_rule'] = ('true only for status confirmed/broadcaster_confirmed with two or more '
                                        'independent sources and no unresolved conflict')
    if dropped_total:
        counts['lines_note'] = (str(counts.get('lines_note') or '').strip().rstrip('.') + '. %d line(s) removed by '
                                'the 2026-12-07 patch: %s.' % (dropped_total, ', '.join(dropped_names))).strip()
    return counts


def fingerprint(doc):
    """The instant a document names for its own write, and a hash of the body that write produced.

    Two processes write channels_frequencies.json and neither locks: the hourly lane
    (build_kingofsat_channels.py, cron 23 * * * *) and this patch. The stamp alone cannot say whether the bytes
    moved - a lane that re-annotates the same rows rewrites the file with a new instant and an identical body -
    so the read records both and the write compares both. A stamp compared on its own answers a question about
    the clock; this answers the question the write needs answered.
    """
    body = json.dumps(feed_stamp.body(doc), sort_keys=True, ensure_ascii=False).encode('utf-8')
    return doc.get('updated_at'), hashlib.sha256(body).hexdigest()


def moved_since(path, read_body):
    """None when the file on disk is still the one this run read; otherwise the instant it now carries.

    2026-12-10: the patch is a read-modify-write over the whole document, so a lane write landing
    between the read and the write is lost in full - every source_count the lane derived reverts to the value in
    this run's snapshot, and nothing anywhere reports it. The check is here, at the last moment before the write,
    because that is the only place the answer is still true.
    """
    try:
        with open(path, encoding='utf-8') as fh:
            now = json.load(fh)
    except (OSError, ValueError):
        return {'updated_at': None, 'unreadable': True}
    stamp, body = fingerprint(now)
    if body == read_body:
        return None
    return {'updated_at': stamp, 'unreadable': False}


def apply_registry_ops(by_id, ops_entries):
    """Set-only corrections on named registry lines: `registry_ops` from a match-channels-patch/1 file.

    2026-12-14 (parent 13:41 Cairo): the audit labelled every non-primary line «تردد إضافي على قمر تاني», which is
    false on a line that sits on the SAME position as the primary (`mbcaction` 11553.9 V at 7.3W beside 11559 V).
    The correction is a label and a role on two named lines, so it is applied here, by the one writer of this file,
    instead of by hand or by a second writer. A line the patch names but the file does not carry is reported and
    nothing is invented: the frequency and the position together identify one line, and a miss is a miss.
    """
    notes, missing, changed, problems = [], [], 0, []
    for entry in ops_entries or []:
        cid = entry.get('channel_id')
        row = by_id.get(cid)
        if row is None:
            missing.append(cid)
            continue
        for op in entry.get('ops') or []:
            if str(op.get('list') or '') != 'satellites':
                problems.append('%s: unknown list %r' % (cid, op.get('list')))
                continue
            freq, pos = op.get('frequency'), op.get('position')
            hits = [s for s in row.get('satellites') or []
                    if s.get('frequency') == freq and str(s.get('position') or '') == str(pos)]
            if len(hits) != 1:
                problems.append('%s: %s %s matches %d line(s), not 1' % (cid, freq, pos, len(hits)))
                continue
            line = hits[0]
            for k, v in (op.get('set') or {}).items():
                if line.get(k) != v:
                    line[k] = v
                    changed += 1
                    notes.append('%s %s %s: %s set' % (cid, freq, pos, k))
    return {'changed': changed, 'missing_channels': missing, 'problems': problems, 'notes': notes}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--patch', required=True)
    ap.add_argument('--file', default='channels_frequencies.json')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)

    doc = json.load(open(a.file, encoding='utf-8'))
    # read before anything below mutates doc: this is the file as it stands when the patch is decided
    read_stamp, read_body = fingerprint(doc)
    patch = json.load(open(a.patch, encoding='utf-8'))
    by_id = {c.get('channel_id'): c for c in doc.get('channels') or []}
    notes, dropped_all, missing = [], [], []
    touched = 0
    registry = apply_registry_ops(by_id, patch.get('registry_ops'))
    notes.extend(registry['notes'])
    missing.extend(registry['missing_channels'])
    touched += 1 if registry['changed'] else 0
    for entry in patch.get('entries') or []:
        row = by_id.get(entry.get('channel_id'))
        if row is None:
            missing.append(entry.get('channel_id'))
            continue
        changed, n, dropped = apply_entry(row, entry, patch.get('source_registry_stamp'))
        touched += 1 if changed else 0
        notes.extend(n)
        for d in dropped:
            dropped_all.append({'channel_id': entry.get('channel_id'), 'line': d})

    # every line in the file, patched or not, carries the derived flag
    reflag = 0
    for c in doc.get('channels') or []:
        for line in c.get('satellites') or []:
            want = verified_in_round(line)
            if line.get('verified_in_round') != want:
                line['verified_in_round'] = want
                reflag += 1
    counts = recount(doc, len(dropped_all), ['%s %s' % (d['channel_id'], d['line']) for d in dropped_all])
    doc['field_notes'] = dict(doc.get('field_notes') or {}, verified_in_round=FIELD_NOTE)
    doc['patch_applied'] = {
        'patch_scope': patch.get('patch_scope'),
        'source_registry_stamp': patch.get('source_registry_stamp'),
        'applied_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'channels': [e.get('channel_id') for e in patch.get('entries') or []],
    }
    out = {'touched': touched, 'missing_channels': missing, 'dropped_lines': dropped_all,
           'verified_in_round_flipped': reflag, 'counts': counts, 'notes': notes,
           'registry_ops': {'lines_changed': registry['changed'], 'problems': registry['problems']}}
    if a.write:
        # Owner 2026-12-09 (parent): this path wrote the file itself and moved `updated_at` only, so `generated_at`
        # stood still while the content moved. The XTRA 1 patch on 2026-12-07 did exactly that and the file has
        # carried a generated_at older than its own content ever since - the gate found it on 2026-12-09 as a frozen
        # stamp. save_feed moves every write stamp the file carries and moves them only when the body changed, which
        # is the rule every other writer in this repo already follows.
        # The instant the patch was applied is not the patch's content: two runs of the same patch are the same
        # content, and a body that carries a clock says the file moved when nothing did. Measured 2026-12-10 on
        # `test_a_patch_that_changes_nothing_keeps_the_stamps_where_they_were`: it passed when both runs landed in
        # the same second and failed when the clock ticked between them, because `patch_applied.applied_at` is
        # inside the body `save_feed` compares. It is excluded here, and the block the last real change wrote is
        # put back below when nothing changed.
        def _content(d):
            d = dict(d)
            d.pop('patch_applied', None)
            return feed_stamp.body(d)
        # the marker and its mirror move in one call, from one clock read. They used to
        # take two calls - the marker here, the mirror written back from the stamp the first call returned - and the
        # file then named two instants for one write: `generated_at` came from the first call and `updated_at` from
        # the second, which rewrote the body and moved the marker again. That is why the test comparing them passed
        # when the two calls landed inside the same second and failed when the clock ticked between them.
        # the block the last real change wrote, read BEFORE the write below. `save_feed` writes the file on every
        # call, not only when the content it compares moved, so a clock inside the body lands on disk on every run
        # and then reads back as the file's own previous value - which is why this restore never fired: by the time
        # it looked, the file already carried the new instant. Read the previous block first, put it back after.
        prev = {}
        if os.path.exists(a.file):
            with open(a.file, encoding='utf-8') as fh:
                prev = json.load(fh)
        raced = moved_since(a.file, read_body)
        if raced is not None:
            out['refused'] = {
                'file': a.file,
                'read_at': read_stamp,
                'now_at': raced.get('updated_at'),
                'winner': 'another writer',
                'written': False,
                'why': ('the file changed between this run reading it and writing it, so writing now would put '
                        'this patch on top of a snapshot that no longer exists and silently revert whatever the '
                        'other writer derived. The hourly lane (build_kingofsat_channels.py, cron 23 * * * *) is '
                        'the other writer of this file. Nothing was written; re-run the patch.'),
            }
            if a.json:
                print(json.dumps(out, ensure_ascii=False, indent=1))
            else:
                print('REFUSED: %s' % out['refused']['why'])
                print('read at %s, the file now carries %s - nothing written' % (read_stamp, raced.get('updated_at')))
            return 2
        changed, stamp = feed_stamp.save_feed(
            a.file, doc, content=_content,
            fields=feed_stamp.STAMP_FIELDS + feed_stamp.MIRROR_FIELDS)
        if not changed and prev.get('patch_applied') and doc.get('patch_applied') != prev.get('patch_applied'):
            # nothing moved, so the record of when the content last moved stays where it was
            doc['patch_applied'] = prev['patch_applied']
            feed_stamp.save_feed(a.file, doc, content=_content)
        out['written'] = {'changed': changed, 'stamp': stamp, 'winner': 'apply_frequencies_patch.py',
                          'read_at': read_stamp}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for n in notes:
            print(n)
        for d in dropped_all:
            print('dropped %s: %s' % (d['channel_id'], d['line']))
        if missing:
            print('missing channels: %s' % ', '.join(missing))
        print('verified_in_round flipped on %d line(s); counts %s' % (reflag, json.dumps(counts, ensure_ascii=False)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
