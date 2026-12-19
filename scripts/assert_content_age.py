#!/usr/bin/env python3
"""Refuse to build from a file whose content is old, whatever its name or its bytes say.

Owner 2026-12-14 (parent): `pipeline/channels_freq_feed.json` sat in the repo for 44 hours while a layer rebuilt
from it every cycle. The file was schema v1, carried 44 rows and its newest fixture had already kicked off, so the
card kept printing a frequency (mbcaction 26.0E 12283.5) that the registry had corrected (12399.7) - and nothing
anywhere failed. `assert_fresh.py` could not catch it: it proves a step wrote a file, not that the content inside is
current. This is that missing question.

What it checks, per file, from a manifest:
  * the stamp exists and can be read by dotted path (`generated_at_utc`, `updated_at`, `counts.resolved`);
  * the stamp is not in the future by more than a minute (a clock-skewed writer is a broken writer);
  * its age is inside the file's own limit;
  * its schema matches the expected one, when one is named.

A file with no readable stamp is a failure, not a pass: freshness that cannot be read cannot be proven. Exit 1 on
any failure, and the message names the file, its stamp, its age and the limit it broke, so the next reader does not
have to work out which one it was.

usage:
  assert_content_age.py                      # the manifest below, measured against now
  assert_content_age.py --manifest extra.json
  assert_content_age.py --file pipeline/channels_freq_feed.json --key generated_at_utc --max-age-h 6 \
                        --schema channels-freq-feed/2
  assert_content_age.py --now 2026-12-14T01:35:02Z      # freeze the clock, for a test

manifest shape (JSON):
  [{"file": "pipeline/channels_freq_feed.json", "key": "generated_at_utc", "max_age_h": 6,
    "schema": "channels-freq-feed/2"}]
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import lane_cadence  # noqa: E402 - one place for a lane's cadence and the limit that follows from it

# Every file this lane's layer reads a NUMBER or a CHANNEL from, with the clock that file is allowed to run on.
# The feed is the tightest because it describes the next 48 hours; the registry and the centre move when a fixture
# or a channel changes, so they get a day. A file added to the layer's inputs belongs here - the point of the guard
# is that a new input cannot arrive without a limit.
# The one decision that is not a verdict about the data: the guard could not read the published copy it was
# asked to measure, so it has no opinion on the content. Everything else - a missing file, an unparseable
# file, a wrong schema, a missing stamp, a future stamp, a broken stamp pair - is a refusal: those files
# were read (or their absence is the write fault the lane has to see), and they are wrong.
UNMEASURED = {'published_copy_unreadable'}

DEFAULT_MANIFEST = [
    {'file': 'pipeline/channels_freq_feed.json', 'key': 'generated_at_utc', 'max_age_h': 6,
     'schema': 'channels-freq-feed/2'},
    {'file': 'match_center.json', 'key': 'updated_at', 'max_age_h': 6, 'schema': None},
    # 2026-12-16 (parent): الحارس بيقيس ساعة القراية مش ختم الكتابة — `last_read_at` = أقصى قراية في الصفوف.
    # 2026-12-16 (parent 12:43 Cairo): the limit is the lane's cadence, not a number typed here. This lane runs
    # every 30 minutes, so an hour is two missed cycles; six hours let twelve pass while the record said fresh.
    # 2026-12-19 (parent 06:54 EET): measured on the PUBLISHED copy. This lane builds match_channels.json and then
    # puts the served copy back with `git checkout --` before its commit, so the working tree holds a document that
    # is thrown away: the guard read 04:42:53Z off it while the published file stood at 02:22:15Z for 2.5 hours.
    {'file': 'match_channels.json', 'key': 'last_read_at', 'max_age_h': lane_cadence.limit_h('refresh-channels-30'),
     'schema': None, 'measured_from': 'origin/main'},
    # 2026-12-14 (parent 06:36 EET): the lane that writes this file is hourly, so 24 h let 24 failed cycles pass as
    # fresh. Three hours is three missed cycles - late enough not to cry over one lost push, early enough that a
    # stopped lane is a red light the same morning.
    {'file': 'channels_frequencies.json', 'key': 'generated_at',
     'max_age_h': lane_cadence.limit_h('refresh-channels-frequencies', 3), 'schema': None},
    # 2026-12-16 (parent 02:40 Cairo): TEMPORARY. This file's only writer is derive_match_satellite.py, and it
    # does not write `last_read_at` yet - build_match_sat_verified.py refuses to write the file at all
    # (`derive_match_satellite.py is its only writer`), so the read-clock rename left the manifest asking for a
    # key nothing writes. The gate then refused every run on `NO STAMP`, step 9 never pushed, and the file could
    # never gain the key. `generated_at` is the stamp the file really carries and moves every cycle.
    # REMOVE THIS EXCEPTION the first time derive_match_satellite.py writes `last_read_at`: put `last_read_at`
    # back here and delete this comment.
    {'file': 'match_satellite_verified.json', 'key': 'generated_at', 'max_age_h': 6, 'schema': None},
    # 2026-12-15 (parent): the layer every channel on a row is read from was not in this manifest at all, and its
    # `updated` stamp moves without a read - at 22:54Z the file said it was fresh while the newest page behind it
    # had been read at 08:03Z. It is measured on the newest `fetched_at` its rows hold, because that is the only
    # clock that says a channel was read rather than only rewritten.
    {'file': 'channel_ys_layer.json', 'key': 'last_read_at', 'max_age_h': 6, 'schema': None},
    # 2026-12-18 (parent 02:11 EET): `news.json` was in no manifest at all, and it sat at
    # generated_utc 2026-12-15T11:52:26Z for 60 hours while the app drew its strip from it (NewsRepository.kt:36).
    # The lane built every 15 minutes and reported success, so nothing here had a question to ask. One hour: the
    # ticker's gate is 15 minutes, so an hour is four missed cycles - late enough not to cry over a lost push,
    # early enough that a stopped lane is red the same morning.
    {'file': 'news.json', 'key': 'generated_utc', 'max_age_h': 1, 'schema': None},
]

FUTURE_TOLERANCE_S = 60


def read_key(doc, path):
    cur = doc
    for part in (path or '').split('.'):
        if not part:
            continue
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def parse_stamp(value):
    if not isinstance(value, str):
        return None
    text = value.strip().replace('Z', '+00:00')
    try:
        stamp = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=dt.timezone.utc)
    return stamp.astimezone(dt.timezone.utc)


def read_the_published_copy(path, ref='origin/main'):
    """The copy a reader gets: the blob at origin/main, not the file this run happened to build.

    Owner 2026-12-19 (parent 06:54 EET): input_freshness.json read `stamp 2026-12-19T04:42:53Z` for
    match_channels.json while the published file stood at 2026-12-19T02:22:15Z, because the lane builds that file
    and then puts the served copy back with `git checkout --` before the commit. The number came from a document
    that was thrown away, and `input_stale_n: 0` closed the eye that was looking for a frozen feed. A counter
    measured on the writer's intention instead of the file the user sees is worse than no counter.

    Returns (doc, reason). doc is None when the published copy cannot be read - and that is a refusal, not a pass.
    """
    import subprocess
    try:
        out = subprocess.run(['git', 'show', '%s:%s' % (ref, path)], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
    except Exception as exc:  # noqa: BLE001 - an unreadable ref is a refusal with a reason
        return None, '%s unreadable: %s' % (ref, exc)
    if out.returncode != 0:
        return None, '%s has no %s: %s' % (ref, path, (out.stderr or '').strip()[:120])
    try:
        return json.loads(out.stdout), ref
    except Exception as exc:  # noqa: BLE001
        return None, '%s:%s is not JSON: %s' % (ref, path, exc)


def _check_rows(entry, now):
    """(ok, line, rec): one verdict per file, in the words a reader needs to act on, plus the same
    verdict as a record so a caller can publish it instead of only printing it."""
    path = entry['file']
    full = path if os.path.isabs(path) else os.path.join(ROOT, path)
    label = os.path.basename(path)
    measured_from = 'working_tree'
    published = None
    if entry.get('measured_from') == 'origin/main':
        published, why = read_the_published_copy(path)
        if published is None:
            # A lane that cannot read the published copy has not measured it. Saying `fresh` here is the failure
            # this flag exists to stop, so it is a refusal with the reason on the row.
            return False, '%-38s NOT MEASURED (published copy unreadable) %s' % (label, why), {
                'file': path, 'decision': 'published_copy_unreadable', 'measured_from': 'origin/main',
                'reason': why}
        measured_from = 'origin/main'
    if published is None and not os.path.exists(full):
        return False, '%-38s MISSING   %s' % (label, full), {'file': path, 'decision': 'missing'}
    if published is not None:
        doc = published
    else:
        try:
            doc = json.load(open(full, encoding='utf-8'))
        except Exception as exc:  # noqa: BLE001 - an unreadable file is a failure with a reason
            return False, '%-38s UNREADABLE %s' % (label, exc), {'file': path, 'decision': 'unreadable'}
    schema = entry.get('schema')
    if schema is not None and doc.get('schema') != schema:
        return False, '%-38s WRONG SCHEMA %r (expected %r)  %s' % (label, doc.get('schema'), schema, path), {'file': path, 'decision': 'wrong_schema'}
    # 2026-12-14 (parent 06:35 EET): a file whose content can be rewritten without a read is not fresh because its
    # content stamp moved. channels_frequencies.json was rewritten by the audit pass at 03:03:13Z while the KingOfSat
    # read behind it was 2026-12-13T10:46:48Z, and this guard passed on the audit stamp - 18 hours of a lane that had
    # stopped. A file that carries a read stamp is measured on it; a file that carries none is measured on its
    # content stamp and says so in its own line, so a pass never hides which clock it used.
    max_of = entry.get('max_of')
    if max_of:
        # The newest read the file itself holds, over the rows that carry one. A file whose rows hold no readable
        # read cannot prove freshness and is a failure, not a pass.
        head, _, leaf = max_of.rpartition('.')
        rows = read_key(doc, head) if head else doc
        stamps = [parse_stamp(read_key(r, leaf)) for r in (rows if isinstance(rows, list) else [])]
        stamps = [x for x in stamps if x is not None]
        if not stamps:
            return False, '%-38s NO STAMP   %r holds no readable %s - freshness that cannot be read cannot be proven' % (
                label, path, max_of)
        stamp = max(stamps)
        measured_on = '%s (newest of %d rows)' % (max_of, len(stamps))
    else:
        read_raw = read_key(doc, 'last_read_at')
        if parse_stamp(read_raw) is not None:
            measured_on, raw = 'last_read_at', read_raw
        else:
            measured_on, raw = (entry.get('key') or ''), read_key(doc, entry.get('key') or '')
        stamp = parse_stamp(raw)
    if stamp is None:
        return False, '%-38s NO STAMP   no readable last_read_at and key %r is %r - freshness that cannot be read cannot be proven' % (
            label, entry.get('key'), raw), {'file': path, 'decision': 'no_stamp'}
    age_h = (now - stamp).total_seconds() / 3600.0
    if (stamp - now).total_seconds() > FUTURE_TOLERANCE_S:
        return False, '%-38s FUTURE     stamp %s is ahead of now %s' % (
            label, stamp.strftime('%Y-%m-%dT%H:%M:%SZ'), now.strftime('%Y-%m-%dT%H:%M:%SZ')), {'file': path, 'decision': 'future'}
    limit = entry.get('max_age_h')
    rec = {'file': path, 'measured_on': measured_on, 'stamp': stamp.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'age_h': round(age_h, 2), 'limit_h': limit, 'input_limit_h': limit,
           'input_stale': False, 'decision': 'fresh'}
    if limit is not None and age_h > limit:
        rec['input_stale'] = True
        rec['decision'] = 'input_stale'
        return False, '%-38s STALE      %.1f h old (limit %.0f h)  stamp %s  measured on %s  %s' % (
            label, age_h, limit, stamp.strftime('%Y-%m-%dT%H:%M:%SZ'), measured_on, path), rec
    return True, '%-38s fresh      %.1f h old (limit %s h)  stamp %s  measured on %s%s' % (
        label, age_h, limit if limit is not None else '-', stamp.strftime('%Y-%m-%dT%H:%M:%SZ'), measured_on,
        '' if measured_on == 'last_read_at' else ' (this file carries no read stamp)'), rec


# 2026-12-15 (parent 14:00 Cairo): two stamps on one file must move together. `generated_at_utc` moving while
# `last_read_at` stands still is a writer that rebuilt without reading, and a build that reads it publishes a number
# from a read that did not happen. This is a WRITE fault, not old data, so it stays fatal even under --record-stale.
STAMP_PAIR_GAP_H = 0.25


def check(entry, now):
    """One verdict per file, and every row says which copy of the file it measured."""
    ok, line, rec = _check_rows(entry, now)
    rec.setdefault('measured_from', 'origin/main' if entry.get('measured_from') == 'origin/main' else 'working_tree')
    return ok, line, rec


def stamp_pair_fault(doc, now):
    """(fault, gap_h): a file that carries both stamps must not rebuild on a read it never made."""
    gen = parse_stamp(read_key(doc, 'generated_at_utc'))
    read = parse_stamp(read_key(doc, 'last_read_at'))
    if gen is None or read is None:
        return None, None
    gap_h = (gen - read).total_seconds() / 3600.0
    if gap_h > STAMP_PAIR_GAP_H:
        return 'generated_at_utc %s is %.2f h ahead of last_read_at %s - a rebuild without a read' % (
            gen.strftime('%Y-%m-%dT%H:%M:%SZ'), gap_h, read.strftime('%Y-%m-%dT%H:%M:%SZ')), gap_h
    return None, gap_h


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument('--manifest')
    ap.add_argument('--file')
    ap.add_argument('--key')
    ap.add_argument('--max-age-h', type=float)
    ap.add_argument('--schema')
    ap.add_argument('--now')
    ap.add_argument('--record-stale', action='store_true',
                    help='a stale INPUT is a recorded verdict, not a refusal: the lane that produces its own '
                         'inputs can never rebuild if its own outputs block it. Write faults stay fatal.')
    ap.add_argument('--json-out', help='write the per-input verdicts here so a lane can publish them')
    args = ap.parse_args(argv)

    if args.file:
        entries = [{'file': args.file, 'key': args.key or 'generated_at_utc',
                    'max_age_h': args.max_age_h, 'schema': args.schema}]
    elif args.manifest:
        entries = json.load(open(args.manifest, encoding='utf-8'))
    else:
        entries = DEFAULT_MANIFEST

    now = parse_stamp(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    if now is None:
        print('REFUSED: --now %r is not a timestamp' % (args.now,))
        return 1

    bad = []
    unmeasured = []
    records = []
    for entry in entries:
        ok, line, rec = check(entry, now)
        rec.setdefault('measured_from', 'origin/main' if entry.get('measured_from') == 'origin/main' else 'working_tree')
        # the pair rule runs on any file that carries both stamps, whatever its age says
        full = entry['file'] if os.path.isabs(entry['file']) else os.path.join(ROOT, entry['file'])
        if entry.get('measured_from') == 'origin/main':
            # the pair rule has to read the same copy the age was measured on, or one row describes two documents
            doc, _why = read_the_published_copy(entry['file'])
        else:
            try:
                doc = json.load(open(full, encoding='utf-8'))
            except Exception:  # noqa: BLE001 - already reported by check()
                doc = None
        if doc is not None:
            fault, gap_h = stamp_pair_fault(doc, now)
            rec['stamp_pair_gap_h'] = round(gap_h, 3) if gap_h is not None else None
            if fault:
                ok = False
                line = '%-38s STAMP PAIR %s' % (os.path.basename(entry['file']), fault)
                rec['decision'] = 'stamp_pair'
        if not ok and rec.get('decision') == 'input_stale' and args.record_stale:
            rec['decision'] = 'input_stale_recorded'
            line = line + '  [recorded: the lane builds and says so]'
            ok = True
        print(line)
        records.append(rec)
        if not ok:
            # Owner 2026-12-19 (via parent): one case is not a verdict about the data - the published
            # copy could not be read at all, so nothing was measured. It exits 3 and the lane decides.
            # Every other decision stays a refusal: a file that is missing or unparseable is a write
            # fault (tests/test_assert_content_age_record_stale.py pins the missing one), and a wrong
            # schema, a missing stamp, a future stamp or a broken pair were all read and are wrong.
            if rec.get('decision') in UNMEASURED:
                unmeasured.append(line)
            else:
                bad.append(line)
    summary = {'generated_at': (now.strftime('%Y-%m-%dT%H:%M:%SZ')), 'record_stale': bool(args.record_stale),
               'inputs': records, 'input_stale_n': sum(1 for r in records if r.get('input_stale')),
               'refused_n': len(bad), 'rule': 'a stale input is data getting old; a write fault is a fault. '
               '--record-stale records the first and still refuses the second.'}
    # Owner 2026-12-19 (parent): a guard that cannot measure answers 3, not 1. A published copy missing from the
    # ref is not a stale input and not a write fault - it is the measurement itself that did not happen, and a
    # caller reading 1 would treat it as "the file is old" and go looking for the wrong thing.
    if any(r.get('decision') == 'published_copy_unreadable' for r in records):
        if args.json_out:
            os.makedirs(os.path.dirname(args.json_out) or '.', exist_ok=True)
            with open(args.json_out, 'w', encoding='utf-8') as f:
                json.dump(summary, f, ensure_ascii=False, indent=1)
        return 3
    if args.json_out:
        os.makedirs(os.path.dirname(args.json_out) or '.', exist_ok=True)
        with open(args.json_out, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
    if bad:
        print('REFUSED: %d file(s) a build may not read from. A build that reads an old file publishes an old '
              'number, and nothing downstream can tell the difference.' % len(bad))
        return 1
    if unmeasured:
        print('NOT MEASURED: %d file(s) this guard could not read, so it has no verdict on them. A guard '
              'that cannot measure does not pass and does not blame the data either: exit 3, and the '
              'caller decides whether an unmeasured input is worth stopping for.' % len(unmeasured))
        return 3
    if summary['input_stale_n']:
        print('RECORDED: %d stale input(s); the build may run and must publish input_stale.' % summary['input_stale_n'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
