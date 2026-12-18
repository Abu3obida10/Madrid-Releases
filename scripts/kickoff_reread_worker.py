#!/usr/bin/env python3
"""Work the kickoff re-read queue: read the page for the fixtures whose time nobody has re-read.

Owner 2026-12-09 03:14 (parent). scripts/kickoff_reread_queue.py writes WHICH fixtures are overdue for a re-read
and by when, "so the lane that does the reading has a queue instead of a memory". Nothing read that file: 459 rows,
458 of them `no source recorded for the time`, 67 already past their deadline. A written list nobody works is not a
result. This is the worker.

Rules it runs under, all of them the owner's:

  * the rows due now, oldest deadline first, at most --limit (12) per run - a hard cap, not a time budget;
  * one read per calendar day, not one per fixture: the day listing states every clock on that date, and the site
    rate-limits hard, so --gap seconds sit between day reads;
  * a fixture the listing no longer carries is refused with the reason and the moment it was refused, and is not
    tried again once its day has passed;
  * the read lands in two places, because one is not enough: the published row in match_channels.json (in place when
    the time agrees, a re-keying correction when it does not) and the layer row's own `source` for the same match -
    without the second, the old row stays `unrecorded` forever;
  * nothing is guessed: a fixture that is not on the listing has no time to read, and no value is written.

The queue is built by refresh-channels-live.yml. This worker runs in its own workflow so that the reader and the
writer of the queue are never the same run.

usage: kickoff_reread_worker.py [--root DIR] [--limit 12] [--gap 60] [--now ISO] [--dry-run]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
sys.path.insert(0, HERE)

import ys_day_fixtures as ydf                      # noqa: E402  the day listing's own reader
import kickoff_policy as kp                        # noqa: E402  the one owner of a kickoff reason
from apply_match_channels_patch import apply_centre, apply_patch, apply_stats  # noqa: E402  a correction
# re-keys in place, and the centre and the stats join the app on the same key: a correction that stops at
# match_channels leaves the detail screen pointing at a key nothing else carries.
from feed_stamp import save_feed                    # noqa: E402  the one place a feed's marker moves

QUEUE = 'data/kickoff_reread_queue.json'
STATE = 'data/kickoff_reread_worker.json'
CHANNELS = 'match_channels.json'
LAYER = 'fixture_layer.json'
GAP = 60.0
LIMIT = 12
# Pipeline parent 2026-12-10 (0227): the rows inside the 48h window get their own cap. Without it they sort first
# (due_in_days 0) and the 2..18 day queue stands still for as many cycles as it takes to read them all.
WINDOW_LIMIT = 4
KEY = re.compile(r'^(\d{4}-\d{2}-\d{2})\|(\d{2}:\d{2})\|ys:(\d+)\|ys:(\d+)$')
# Owner 2026-12-09 (parent): the same second shape scripts/apply_match_channels_patch.py carries (its NA_KEY).
NA_KEY = re.compile(r'^(\d{4}-\d{2}-\d{2})\|NA\|ys:(\d+)\|ys:(\d+)$')


def now_z(now=None):
    return (now or dt.datetime.utcnow()).strftime('%Y-%m-%dT%H:%M:%SZ')


def due_in(row):
    v = row.get('due_in_days')
    return 0 if v is None else int(v)


def pair_of(match_key):
    """The two team ids in the key, for either honest shape: with a time, or with NA and no time.

    Owner 2026-12-09 (parent): `date|NA|ys:H|ys:A` returned (None, None) here, and find_listed() reads that as "this
    row is not in today's listing" - so a fixture whose kickoff was never announced was never matched to its listing
    row, was never re-read, and could never learn its time. The ids are in the key whatever the time field says.
    """
    k = str(match_key or '')
    m = KEY.match(k)
    if m:
        return (m.group(3), m.group(4))
    n = NA_KEY.match(k)
    if n:
        return (n.group(2), n.group(3))
    return (None, None)


def key_of(kickoff_utc, home, away):
    return '%s|%s|ys:%s|ys:%s' % (kickoff_utc[:10], kickoff_utc[11:16], home, away)


def due_rows(queue, state, limit=LIMIT, today=None, window_limit=WINDOW_LIMIT):
    """The rows to read now: due, oldest deadline first, minus the refusals that stand.

    Pipeline parent 2026-12-10 (0227): the rows inside the publish window (`window: published`) are capped
    separately at `window_limit`, so today's fixtures are read every cycle without taking the whole budget and
    leaving the 2..18 day queue untouched. A refusal stands once the fixture's day has passed - there is no page
    left to read - and is retried while the match is still to come, because a listing that did not carry the
    fixture yet may carry it later.
    """
    today = today or dt.datetime.utcnow().strftime('%Y-%m-%d')
    refused = (state or {}).get('refused') or {}
    rows = [r for r in (queue.get('rows') or []) if due_in(r) <= 0]
    rows.sort(key=lambda r: (due_in(r), r.get('kickoff_utc') or '', r.get('match_key') or ''))

    def pick(subset, cap):
        out = []
        for r in subset:
            ref = refused.get(r.get('match_key'))
            if ref and str(ref.get('date') or '') < today:
                continue
            out.append(r)
            if len(out) >= cap:
                break
        return out

    published = [r for r in rows if r.get('window') == 'published']
    ahead = [r for r in rows if r.get('window') != 'published']
    return pick(published, window_limit) + pick(ahead, limit)


def listing_day(row):
    """The day listing that carries this fixture: the site prints Pacific wall clock, the key is UTC.

    A 20:00 kickoff in Pacific is the next UTC day, so reading the listing for the key's own date would look for a
    fixture on a page that cannot carry it. No kickoff, no day: the row is left for the queue's next build.

    Pipeline parent 2026-12-11, for whoever widens the queue to played rows: this day is derived from the PUBLISHED
    kickoff, and on a row whose time came from a listing that named no zone the published time is the one thing in
    doubt - so the day is right by luck, not by construction. Measured that morning: on the 460 rows carrying a
    recorded `listing_day`, the derived day matched it every time, which is why routing is correct today and will
    stop being correct the moment an invented time crosses midnight. Route on the day the read itself recorded
    (`kickoff_sources[].listing_day`) and fall back to this only when the read carries none. Do not widen the queue
    by loosening this function: a re-read pointed at the wrong day comes back unchanged, and an unchanged re-read
    reads exactly like a confirmed time.
    """
    ko = str(row.get('kickoff_utc') or '')
    if len(ko) < 19:
        return None
    try:
        inst = dt.datetime.strptime(ko[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    return inst.astimezone(ydf.LISTING_ZONE_FALLBACK).date().isoformat()


def find_listed(day_rows, match_key):
    """The listing's row for this fixture, by the id pair it prints. The sides may be listed either way round."""
    home, away = pair_of(match_key)
    if not home or not away:
        return None
    want = {home, away}
    for r in day_rows:
        if set(r.get('ids') or []) == want:
            return r
    return None


def read_entry(url, read_at, value_utc, zone=None, clock=None, day=None, match_id=None, zone_offsets=None):
    """The record a listing read leaves behind: the page, the moment, the value, and the two things that make the
    value checkable - the zone it was converted in and the clock the page printed.

    Pipeline parent 2026-12-10 (0226): this wrote five fields and dropped the zone, so `value_utc` was the reader's
    arithmetic and nothing else. Twelve entries on match_channels came from one read at 2026-12-09T05:06:09Z, every
    one of them exactly two hours from the row it sat on, and nobody could say which side was wrong because the record
    did not say which zone the conversion used. A number stored without the zone it was converted in is a number with
    no origin: it cannot be reviewed, only believed. The shape is ys_day_fixtures.fixture_source's, which has carried
    source_display_zone and raw_clock since 2026-12-08 for exactly this reason.

    2026-12-11: the field is named for what it is. The zone here is the zone the listing printed its clocks in - the
    zone that session was served in, not the zone the match is played in - so it is written as
    `source_display_zone` with `source_display_zone_kind: reader_locale`. Called `clock_zone`, 460 of the 799 rows on
    the centre carried an American zone for matches played in Doha, Riyadh and Cairo, and every one of them looked
    like the venue's zone to a reader who did not already know better.
    """
    out = {'kind': 'listing_read', 'feed': 'ys_day', 'url': url, 'read_at_utc': read_at, 'value_utc': value_utc}
    # Pipeline parent 2026-12-11: the listing prints the match page id beside the fixture and this record dropped it,
    # so a fixture whose kickoff came from a day listing could never be pointed at its own page - the page reader
    # maps a fixture to a page by that id, and eight rows inside 48 hours had no id anywhere on disk. The read that
    # produced the time is the read that knows which page the time came from.
    if match_id:
        out['match_id'] = str(match_id)
    if zone:
        out['source_display_zone'] = zone
        out['source_display_zone_kind'] = 'reader_locale'
    if clock:
        out['raw_clock'] = '%s:%s %s' % tuple(clock) if isinstance(clock, (tuple, list)) else str(clock)
    if day:
        out['listing_day'] = day if isinstance(day, str) else day.isoformat()
    # Owner 2026-12-13 (parent): the offset a read was converted in, and how many rows it rested on, travel with the
    # read. A zone nobody can re-check is the thing that hid eight hours of drift for five days.
    if zone_offsets:
        out['zone_offsets'] = dict(zone_offsets)
    return out


def is_a_zone_shift(gap_hours):
    """True when two reads of one fixture sit exactly a whole number of hours apart: a zone, not a time.

    Pipeline parent 2026-12-10: `ydf.ZONE_TRAP_HOURS = (3, 11)` named two sizes of the display-zone trap and the trap
    came back at 9. One read at 2026-12-10T10:50:27Z printed `01:30 م` for هامبورغ × شالكة under a label of
    Asia/Riyadh while the same page had printed `11:30 ص` (America/Los_Angeles) to another session eight days
    earlier, and twelve rows moved 2026-12-11 19:30Z -> 10:30Z in that one read (commit f0c9fc52). A list of sizes
    cannot keep up with a page whose clock follows the session, so the test is the shape of the gap, not its size:
    every pair of zones differs by a whole or a half hour.

    A real reschedule that lands on exactly a whole hour cannot be told from a conversion by this rule, and it is
    refused out loud with both readings named instead of being written. That is the intended direction: a wrong clock
    on the card is worse than a stale one, and the refusal is visible in `data/kickoff_reread_worker.json`.
    """
    if gap_hours is None:
        return False
    whole = round(gap_hours)
    return whole != 0 and abs(gap_hours - whole) < 1 / 60.0


def previous_read(row, url=None):
    """The row's own last recorded read of a listing: the reading a new read has to be compared with.

    Pipeline parent 2026-12-10: `plan()` compared the new read with the row's published `kickoff_utc`, which is the
    value a seed put there and may never have been read at all - so a read that agreed with the seed and a read that
    agreed with an earlier read of the same page were the same evidence. The row carries the read it was built from
    (`fixture_layer_source`, on 654 of the 1064 published rows) and every read it has recorded since
    (`kickoff_sources[]`). The newest of those is the previous reading, and the trap is two readings of one url that
    disagree by a zone: only the pair shows it.
    """
    cands = []
    fl = row.get('fixture_layer_source')
    if isinstance(fl, dict) and fl.get('value_utc'):
        cands.append(fl)
    for s in row.get('kickoff_sources') or []:
        if isinstance(s, dict) and s.get('value_utc'):
            cands.append(s)
    best = None
    for c in cands:
        if url is not None and c.get('url') != url:
            continue
        if best is None or str(c.get('read_at_utc') or '') > str(best.get('read_at_utc') or ''):
            best = c
    return best


def attach_source_history(rows, channels):
    """Attach evidence only from a unique exact key and the same published kickoff, never a team-pair guess."""
    keyed = {}
    for published in channels.get('matches') or []:
        key = published.get('match_key')
        if key and (KEY.match(key) or NA_KEY.match(key)):
            keyed[key] = published if key not in keyed else None
    hydrated = []
    for row in rows:
        result = dict(row)
        published = keyed.get(row.get('match_key'))
        if published and published.get('kickoff_utc') == row.get('kickoff_utc'):
            for field in ('fixture_layer_source', 'kickoff_sources', 'kickoff_source'):
                if published.get(field):
                    result[field] = published[field]
        hydrated.append(result)
    return hydrated


def plan(rows, listings, competition_hours=None, pins=None, published=None):
    """What this run would do with each row, decided before anything is written.

    `listings` maps a date to {'rows', 'url', 'read_at_utc', 'zone'} for the day listing that was read. `zone` is
    the zone the page itself printed for that session; a listing whose page named none carries None and every
    correction from it is refused, because a clock with no zone is a number, not a time.
    """
    out = {'recorded': [], 'conflicts': [], 'corrections': [], 'refused': [], 'unread': [], 'zone_unknown': []}
    # Owner 2026-12-13 (parent): one measurement per read, not one per row. A read is the page as one session saw it,
    # so its clocks share one zone; the rows whose time another source already fixes are the anchors that measure it.
    measured = {}
    anchor_rows = published if published is not None else rows
    for day in sorted({d for d in (listing_day(r) for r in rows) if d}):
        got_day = listings.get(day)
        if not got_day:
            continue
        measured[day] = read_zone_of(got_day['rows'], [r for r in anchor_rows if listing_day(r) == day],
                                     dt.date.fromisoformat(day))
    for r in rows:
        day = listing_day(r)
        got = listings.get(day) if day else None
        if not got:
            out['unread'].append({'match_key': r.get('match_key'), 'date': day,
                                  'why': 'the day listing for %s was not read' % day})
            continue
        hit = find_listed(got['rows'], r.get('match_key'))
        if hit is None:
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got['read_at_utc'], 'listing': got.get('url'),
                                   'why': 'not on the day listing for %s' % day})
            continue
        zone = got.get('zone')
        # Owner 2026-12-13 (parent): the zone is measured, not declared. The page's own label said Asia/Riyadh while
        # its clocks were printed eight hours away from it, so a declared zone is only used when the measurement
        # agrees with it; otherwise the measurement is the zone and the entry says which one it was.
        declared_utc = str(zone or '').strip().upper() in ('UTC', 'GMT')
        offsets = ({'offset_hours': 0, 'anchors': 0, 'agree': 0, 'rule': 'page_declared_utc'} if declared_utc
                   else dict(measured[day]) if measured.get(day) else None)
        if offsets is None:
            # Owner 2026-12-13 (parent): a zone nobody measured cannot move a published time. Measured on this very
            # rule: a read with no anchors, converted in the zone the page declared, put an 8-hour correction on a
            # row - the exact drift the measurement exists to stop. So a read with no measured zone is recorded and
            # nothing is taken from it, and the zone it would have used is on the entry for the record.
            why = ('this read carries no zone that can be measured: %d row(s) of the day carry a time another source '
                   'fixes, and no single offset holds for more than half of them, so the read is recorded as '
                   'zone_unknown and no time is taken from it'
                   % len([x for x in anchor_rows if listing_day(x) == day and x.get('kickoff_utc')
                          and has_a_source(x)]))
            entry = read_entry(got['url'], got['read_at_utc'], None, zone=zone, clock=hit.get('clock'), day=day,
                               match_id=hit.get('match_id'),
                               zone_offsets={'rule': 'declared_zone_no_measurement', 'anchors': 0, 'agree': 0})
            entry['source_display_zone_kind'] = 'zone_unknown'
            entry['zone_unknown_why'] = why
            out['zone_unknown'].append({'match_key': r.get('match_key'), 'date': day, 'at': got['read_at_utc'],
                                        'listing': got.get('url'), 'entry': entry, 'why': why})
            continue
        try:
            if declared_utc:
                ko = ydf.kickoff_utc(dt.date.fromisoformat(day), hit['clock'], 'UTC').strftime('%Y-%m-%dT%H:%M:%SZ')
            else:
                ko = clock_to_utc(dt.date.fromisoformat(day), hit['clock'],
                                  offsets['offset_hours']).strftime('%Y-%m-%dT%H:%M:%SZ')
        except Exception as e:                       # noqa: BLE001 - a page that will not parse is a refusal
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got['read_at_utc'], 'listing': got.get('url'),
                                   'why': 'the listing clock could not be read: %s' % e})
            continue
        entry = read_entry(got['url'], got['read_at_utc'], ko, zone=zone, clock=hit.get('clock'), day=day,
                           match_id=hit.get('match_id'), zone_offsets=offsets)
        if not declared_utc and not zone_matches_offset(dt.date.fromisoformat(day), zone, offsets['offset_hours']):
            # The page's label and its clocks disagree: the clocks are the reading, the label was the guess.
            entry['source_display_zone'] = offset_label(offsets['offset_hours'])
            entry['source_display_zone_kind'] = 'measured_offset'
            if zone:
                entry['declared_zone_disagreed'] = str(zone)
        if ko == r.get('kickoff_utc'):
            out['recorded'].append({'match_key': r.get('match_key'), 'entry': entry})
            continue
        # The guard runs only where the time would move: a read that agrees with the published time
        # is a record of a confirming read and converts nothing onto the row.
        #
        # Owner 2026-12-09 (parent 05:23): the listing prints one instant in two display zones - the same fixture
        # read 09:45 Pacific on 2026-12-08 and 12:45 Eastern on 2026-12-09, both 2026-12-10T17:45:00Z. Reading the
        # second clock with the first read's zone put 20:45Z on twelve rows.
        #
        # Pipeline parent 2026-12-10: the guard above named two sizes of that trap and the trap came back at nine.
        # The comparison that shows it is the new read against the row's own previous reading of the same page, and
        # the rule is the shape of the gap: a whole number of hours between two reads of one url is a zone.
        pin = next((p for p in (pins or {}).get('corrections', []) if kp._pin_matches(r, p)), None)
        if pin and ko != pin.get('kickoff_utc'):
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got['read_at_utc'], 'listing': got.get('url'),
                                   'why': 'a single listing cannot replace the independently verified kickoff pin',
                                   'entry': entry})
            continue
        _gap = ydf.hours_apart(ko, r.get('kickoff_utc'))
        _prev = previous_read(r, url=entry['url'])
        _read_gap = ydf.hours_apart(ko, _prev.get('value_utc')) if _prev else None
        # Owner 2026-12-12 (parent): the newest read wins, always. This branch used to refuse the new read
        # whenever it was a whole number of hours from the row's previous reading of the same page, which made the
        # OLDEST read the one that decided and locked 33 rows for good: a first read that recorded the wrong display
        # zone (America/Los_Angeles, America/Chicago) refused every read after it. The direction was inverted. A
        # whole number of hours between two reads of one url still says one of them is a display zone - but it is
        # the older one, and it is discarded and recorded here, not allowed to block the newer one.
        discarded = None
        if is_a_zone_shift(_read_gap):
            discarded = {
                'value_utc': _prev.get('value_utc'),
                'raw_clock': _prev.get('raw_clock'),
                'read_at_utc': _prev.get('read_at_utc'),
                'source_display_zone': _prev.get('source_display_zone'),
                'zone_offset_hours': round(_read_gap),
                'why': ('this reading is %.0f whole hours from the newer one for the same url, so it was taken in a '
                        'display zone rather than at the kickoff; it is dropped from consideration and the newer read '
                        'is written' % abs(_read_gap)),
            }
        # A row with no earlier reading has no pair to compare, so the older net stays for it: a gap of exactly the
        # zone-trap sizes is that trap, not a moved kickoff.
        if _prev is None and _gap is not None and round(_gap) in ydf.ZONE_TRAP_HOURS \
                and abs(_gap - round(_gap)) < 1 / 60.0:
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got['read_at_utc'], 'listing': got.get('url'),
                                   'why': 'this listing says %s and the row says %s, %.0f hours apart - the '
                                          'display-zone trap, not a moved kickoff; the row is kept'
                                          % (ko, r.get('kickoff_utc'), _gap)})
            continue
        # Pipeline parent 2026-12-10 (0227): inside the publish window, a row whose published time has a source
        # behind it keeps that time. Two readings, neither above the other: the read is recorded, the time does not
        # move, and the disagreement is written as kickoff_conflict with the gap beside it. A row whose time has no
        # source at all is not that case - the other side is a seed nobody read - so it falls through to the
        # correction path below and is corrected, at any gap, with the value it left and the gap recorded.
        if r.get('window') == 'published' and has_a_source(r):
            out['conflicts'].append({'match_key': r.get('match_key'), 'entry': entry,
                                     'rejected_reading': {'value_utc': ko},
                                     'kept_time_utc': r.get('kickoff_utc'),
                                     'gap_minutes': gap_minutes(r.get('kickoff_utc'), ko),
                                     'why': 'the_listing_states_another_minute_inside_the_publish_window'})
            continue
        home, away = pair_of(r.get('match_key'))
        # Owner 2026-12-09 (parent 07:41): this built the correction with no reason at all, so once the applier asks
        # for one every correction from this lane stops. The reason is not invented here: a move back to a value the
        # row's own kickoff_sources[] already records is `restored_from_source`, and a move to a value nothing on the
        # row records has no name yet - it is refused out loud instead of being written without one.
        backed = any(isinstance(x, dict) and x.get('value_utc') == ko for x in (r.get('kickoff_sources') or []))
        # Owner 2026-12-09 (parent 07:45): a name is not enough to move a time. `replaced_by_newer_read` is allowed
        # only when this op also carries a complete NEW source record - url, the moment it was read, and the value it
        # gave, equal to the new time. The defect it names was a time that moved while the recorded source still said
        # the old one, so the time and its evidence move together or neither moves.
        reason = ydf.implausible_reason(r.get('competition_ar') or r.get('competition'),
                                         dt.datetime.fromisoformat(ko[:-1]), competition_hours)
        if not backed and reason:
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got['read_at_utc'], 'listing': got.get('url'),
                                   'why': reason, 'entry': entry})
            continue
        # Owner 2026-12-12 (parent 19:48): one fixture keeps one display zone. The 2026-12-12 regression was a
        # zone, not a clock: `raw_clock` stayed "10:00 ص" through both reads while source_display_zone went
        # America/Los_Angeles to Asia/Riyadh and value_utc went 18:00Z to 07:00Z, then seven fixtures moved nine
        # hours each off a single read. A zone that changes between two reads of the same fixture is the reader's
        # locale drifting, not the venue moving country, so the read is recorded here and the time does not move.
        _prev = previous_read(r) or {}
        _prev_zone = str(_prev.get('source_display_zone') or '').strip()
        _new_zone = str(entry.get('source_display_zone') or '').strip()
        _prev_clock = ' '.join(str(_prev.get('raw_clock') or '').split())
        _new_clock = ' '.join(str(entry.get('raw_clock') or '').split())
        # the same printed clock converted in another zone is not a new reading of the page: the page said exactly
        # what it said last time and only the conversion moved. A read whose clock is different is left to the rules
        # below, because a listing that corrected its own printed time may also have corrected the zone with it.
        if _prev_zone and _new_zone and _prev_zone != _new_zone and _prev_clock and _prev_clock == _new_clock:
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got.get('read_at_utc'),
                                   'listing': got.get('url'), 'entry': entry,
                                   'why': ('this read converted the listing clock in %s and the last read of this '
                                           'fixture converted it in %s: one fixture keeps one display zone, and a '
                                           'zone that changed between two reads of the same fixture is the reader, '
                                           'not the venue' % (_new_zone, _prev_zone))})
            continue
        # Owner 2026-12-12 (parent 17:44): one source does not replace a time that more than one source recorded.
        # Measured today on three fixtures: Pyramids v National Bank 18:00Z -> 07:00Z, Al Hazem v Al Qadsiah
        # 14:50Z -> 03:50Z, El Gouna v Abu Qir 15:00Z -> 04:00Z - each moved by one read with
        # kickoff_state single_source, source_count 1, and no conflict raised. An eleven-hour move is not a
        # correction; it is a zone read as another zone, so a gap that large is refused with its reason whether or
        # not the counts would allow it.
        _old_n = int(r.get('kickoff_source_count') or len(r.get('kickoff_sources') or []) or 0)
        _new_n = 1 if str(entry.get('url') or '').strip() else 0
        _gap = gap_minutes(r.get('kickoff_utc'), ko)
        if not backed and _new_n < _old_n:
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got.get('read_at_utc'),
                                   'listing': got.get('url'), 'entry': entry,
                                   'why': ('this listing says %s and the row says %s, and the row\'s time is backed '
                                           'by %d source(s) against this read\'s %d: one source does not replace a '
                                           'time that more than one recorded' % (ko, r.get('kickoff_utc'), _old_n, _new_n))})
            continue
        # A row whose time no source backs is a seed nobody read: the comment above keeps that case correctable at
        # any gap, because the other side is not a second source disagreeing. The gap rule is for a recorded
        # time, which is the case that moved eleven hours today.
        # Owner 2026-12-12 (parent 17:44, rule 1): if the page printed the same clock as last time and only the zone
        # the reader converted it in changed, the time must not move. Measured today on three fixtures: `raw_clock`
        # stayed "10:00 ص" through both reads while source_display_zone went America/Los_Angeles to Asia/Riyadh and
        # value_utc went 18:00Z to 07:00Z. That is not a read; it is the same stored clock re-interpreted, and the
        # zone came from the reader's locale rather than the page.
        _old_clock = next((x.get('raw_clock') for x in (r.get('kickoff_sources') or [])
                           if isinstance(x, dict) and x.get('value_utc') == r.get('kickoff_utc')), None)
        if (not backed and _old_clock and str(entry.get('raw_clock') or '').strip() == str(_old_clock).strip()
                and _gap is not None and _gap != 0):
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got.get('read_at_utc'),
                                   'listing': got.get('url'), 'entry': entry,
                                   'why': ('the page printed the same clock as the read that set this time (%s) and '
                                           'only the zone it was converted in changed, so the time stays at %s: '
                                           're-interpreting a stored clock in another zone is not a new reading'
                                           % (_old_clock, r.get('kickoff_utc')))})
            continue
        if not backed and _old_n and _gap is not None and abs(_gap) > KICKOFF_GAP_ZONE_MINUTES:
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got.get('read_at_utc'),
                                   'listing': got.get('url'), 'entry': entry,
                                   'why': ('this listing says %s and the row says %s, a move of %d minutes: a gap '
                                           'that large is a zone read as another zone, not a correction, so the time '
                                           'stays and the reading is recorded here' % (ko, r.get('kickoff_utc'), _gap))})
            continue
        complete = all(str(entry.get(f) or '').strip() for f in ('url', 'read_at_utc', 'value_utc'))
        if not backed and not complete:
            out['refused'].append({'match_key': r.get('match_key'), 'date': day, 'at': got['read_at_utc'], 'listing': got.get('url'),
                                   'why': ('this listing says %s and the row says %s, %s is on no source the row '
                                           'records, and this read does not carry a complete source record (url, '
                                           'read_at_utc, value_utc): the time and its evidence move together or '
                                           'neither moves' % (ko, r.get('kickoff_utc'), ko))})
            continue
        _corr = {'retired_key': r.get('match_key'), 'new_key': key_of(ko, home, away),
                                   'kickoff_utc': ko, 'entry': entry, 'date': ko[:10],
                                   'gap_minutes': gap_minutes(r.get('kickoff_utc'), ko),
                                   'window': r.get('window') or 'ahead',
                                   # Pipeline parent 2026-12-10 (0224): the reads the row already carries travel
                                   # with the correction, so a source that states another time is recorded as
                                   # the refusal it is instead of being overwritten by the new entry.
                                   'row_sources': [s for s in (r.get('kickoff_sources') or [])
                                                   if isinstance(s, dict)],
                                   'reason': kp.SLOT_RESTORED if backed else kp.REASON_REPLACED_BY_NEWER_READ}
        if discarded:
            _corr['discarded_readings'] = [discarded]
        out['corrections'].append(_corr)
    return out


# Owner 2026-12-12: past this, a move is a timezone read as another timezone. The three fixtures that
# moved eleven hours today were 660 minutes each, all with source_count 1 against a recorded time.
# Owner 2026-12-13 (parent): the display zone is a property of the READ, not of the site. Measured on 462 published
# entries: the same listing printed its clocks in UTC-8 on 2026-12-08, UTC-6 on 2026-12-10 and UTC-5 on 2026-12-13,
# and all 21 entries converted in the declared Asia/Riyadh sat 4-8 hours from the time the centre holds for the same
# fixture. So the zone is measured per read, on the rows whose time another source already fixes: the median offset,
# kept only when more than half the anchors agree within half an hour. No majority -> the read is recorded as
# zone_unknown and nothing is applied. A zone the page itself declares as GMT/UTC is taken as it stands.
ZONE_AGREEMENT_MINUTES = 30
ZONE_MIN_ANCHORS = 2


def clock_offset_hours(published_utc, day, clock):
    """The hours between a listing's printed clock and the time another source already fixes for that fixture.

    Positive means the printed clock is that many hours behind UTC, which is the zone the page wrote it in.
    """
    try:
        published = dt.datetime.strptime(str(published_utc)[:19], '%Y-%m-%dT%H:%M:%S')
        hh, mm, meridiem = clock
        hour = int(hh) % 12
        if meridiem == '\u0645':
            hour += 12
        printed = dt.datetime.combine(day, dt.time(hour, int(mm)))
    except Exception:                              # noqa: BLE001 - a clock that will not parse is not an anchor
        return None
    off = (published - printed).total_seconds() / 3600.0
    while off > 12:
        off -= 24
    while off < -12:
        off += 24
    return off


def majority_offset(offsets):
    """The one offset more than half the anchors agree on, or None.

    The median, not the mean: a handful of rows whose published time is itself wrong must not pull the zone. Half
    hours are allowed because two of the zones this page has printed sit on a half-hour boundary.
    """
    if len(offsets) < ZONE_MIN_ANCHORS:
        return None
    ordered = sorted(offsets)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2.0
    median = round(median * 4) / 4.0
    agree = len([x for x in ordered if abs(x - median) * 60 <= ZONE_AGREEMENT_MINUTES])
    if agree * 2 <= len(ordered):
        return None
    return {'offset_hours': median, 'anchors': len(ordered), 'agree': agree,
            'rule': 'median_of_rows_whose_time_another_source_fixes'}


def offset_label(offset_hours):
    """A measured offset written the way a zone is written, for a page whose own label does not fit the clocks."""
    sign = '-' if offset_hours > 0 else '+'
    size = abs(offset_hours)
    whole = int(size)
    minutes = int(round((size - whole) * 60))
    return 'UTC%s%02d:%02d' % (sign, whole, minutes)


def zone_matches_offset(day, zone, offset_hours):
    """True when the zone the page declares is the offset the anchors measured on that day."""
    try:
        from zoneinfo import ZoneInfo
        local = dt.datetime.combine(day, dt.time(12), tzinfo=ZoneInfo(zone))
        return local.utcoffset() == dt.timedelta(hours=-offset_hours)
    except Exception:                              # noqa: BLE001 - a zone that will not load confirms nothing
        return False


def clock_to_utc(day, clock, offset_hours):
    """The printed clock read in a measured offset -> the UTC instant."""
    hh, mm, meridiem = clock
    hour = int(hh) % 12
    if meridiem == '\u0645':
        hour += 12
    local = dt.datetime.combine(day, dt.time(hour, int(mm)),
                                tzinfo=dt.timezone(dt.timedelta(hours=-offset_hours)))
    return local.astimezone(dt.timezone.utc)


def read_zone_of(listed, day_rows, day):
    """The offset one read's clocks were printed in, measured on the rows whose time another source fixes.

    Only a row whose published time has a source behind it is an anchor: a time nothing was ever read for is the
    very thing this lane exists to correct, and letting it measure the zone would make the read agree with itself.
    """
    offsets = []
    for r in day_rows:
        published = r.get('kickoff_utc')
        if not published or not has_a_source(r):
            continue
        hit = find_listed(listed, r.get('match_key'))
        if hit is None or not hit.get('clock'):
            continue
        off = clock_offset_hours(published, day, hit['clock'])
        if off is not None:
            offsets.append(off)
    return majority_offset(offsets)

KICKOFF_GAP_ZONE_MINUTES = 360

READS_KEPT = 5


def gap_minutes(a, b):
    """Minutes from `a` to `b`, or None when either is not a moment. A record, never a threshold.

    Called as gap_minutes(published, read): the number is how far the read would move the time, so a positive gap
    means the page says later than the row. The sign is the direction, and it is the same field on a correction and
    on a conflict.
    """
    try:
        fa = dt.datetime.strptime(str(a)[:19], '%Y-%m-%dT%H:%M:%S')
        fb = dt.datetime.strptime(str(b)[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    return int(round((fb - fa).total_seconds() / 60.0))


def corrected_into_the_past(row, ko, now):
    """A read that moves an unfinished fixture to a time that has already passed.

    Pipeline parent 2026-12-10 (0227): this is not a refusal - the read is the only evidence there is, and the row
    it replaces had none. It is a marker, because a page that hands back a kickoff in the past for a match that has
    not finished is usually wrong about which fixture or which day it is showing, and that has to be visible in the
    run instead of being applied in silence. `now` is the run's clock; a row whose match_state is `finished` has a
    result and its time is history, not a mistake.
    """
    if str(row.get('match_state') or '') == 'finished':
        return False
    try:
        when = dt.datetime.strptime(str(ko)[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return False
    return when < (now or dt.datetime.utcnow())


def has_a_source(row):
    """Whether the published time has anything behind it at all.

    Pipeline parent 2026-12-10 (0227): a name or a map of who said what is not a source behind the time (0226 split
    those out), and a count with no read beside it is an assertion. A read - a dict in kickoff_sources carrying the
    value it gave - or the page the row names is a source. It decides which of the two answers a disagreement gets:
    against a source it is a conflict, because nobody is above the other; against a seed nobody read it is a
    correction, at any gap.
    """
    for x in row.get('kickoff_sources') or []:
        if isinstance(x, dict) and str(x.get('value_utc') or '').strip():
            return True
    return bool(str(row.get('kickoff_source') or '').strip())


# The doubt reasons a fresh read with a zone settles. `the_read_states_a_time_and_names_no_zone` is the 0226 record;
# the window conflict is this lane's own. A read that states the published time, and says which zone it read the
# clock in, is the read both of them were waiting for - so it clears them, and nothing else does.
READ_DOUBT_WHY = ('the_read_states_a_time_and_names_no_zone',
                  'the_listing_states_another_minute_inside_the_publish_window')


def clear_read_conflict(row, entry):
    """A fresh zoned read that agrees with the published time settles a doubt about that time."""
    c = row.get('kickoff_conflict')
    if not isinstance(c, dict) or c.get('why') not in READ_DOUBT_WHY:
        return False
    if not entry.get('source_display_zone'):
        return False
    if str(entry.get('value_utc')) != str(row.get('kickoff_utc')):
        return False
    row.pop('kickoff_conflict', None)
    return True


def record_on_row(row, entry):
    """Put the read on a published row without touching its time. Returns True when the row changed.

    The newest read goes first, and `kickoff_source_read_at` moves to it: the field says when the source of the
    published time was read, and a re-read that found the same value is the freshest statement of that. The page the
    row names is kept as it was - replacing a page read with a listing read would weaken the record, not freshen it.
    A re-read at a different moment is a second entry, not a duplicate of the first; the list keeps the newest five.
    """
    before = (row.get('kickoff_source'), row.get('kickoff_source_read_at'), json.dumps(row.get('kickoff_sources'),
                                                                                       sort_keys=True))
    listed = [x for x in (row.get('kickoff_sources') or []) if isinstance(x, dict)]
    same = [x for x in listed if x.get('url') == entry['url'] and x.get('value_utc') == entry['value_utc']
            and x.get('read_at_utc') == entry['read_at_utc']]
    if not same:
        listed.insert(0, dict(entry))
    row['kickoff_sources'] = listed[:READS_KEPT]
    if not row.get('kickoff_source'):
        row['kickoff_source'] = entry['url']
    row['kickoff_source_read_at'] = entry['read_at_utc']
    after = (row.get('kickoff_source'), row.get('kickoff_source_read_at'), json.dumps(row.get('kickoff_sources'),
                                                                                      sort_keys=True))
    return before != after


def retired_time(key):
    """The time a retired key carries: `date|HH:MM|ys:home|ys:away` is the kickoff the row is leaving."""
    parts = str(key or '').split('|')
    if len(parts) == 4 and re.match(r'^\d{2}:\d{2}$', parts[1]):
        return '%sT%s:00Z' % (parts[0], parts[1])
    return None


def correction_patch(c):
    """A correction in the shape apply_match_channels_patch.py reads: the time moves and the record moves with it."""
    ko = c['kickoff_utc']
    row = {'match_key': c['new_key'], 'date': ko[:10], 'kickoff_utc': ko, 'kickoff_gmt': ko[11:16],
           'kickoff_source': c['entry']['url'], 'kickoff_sources': [dict(c['entry'])],
           # 2026-12-10: a corrected row whose source was just read left this empty, so the one field that says when
           # the source of the published time was read said nothing on exactly the rows that had just been read.
           'kickoff_source_read_at': c['entry']['read_at_utc'],
           'kickoff_source_count': 1, 'kickoff_state': 'single_source',
           # the applier refuses a moved time with no reason (scripts/apply_match_channels_patch.py), and the reason
           # names come from scripts/kickoff_policy.py - this lane carries the one it decided, never its own word
           'kickoff_policy': c.get('reason') or ''}
    # Pipeline parent 2026-12-10 (0224): the row is moving off a time, and that time is on the key it retires. The
    # value it left is written in the shape the contract lane already uses, so a reader a month later can see that
    # the time changed and what it was, instead of finding a row whose published time no source on it agrees with.
    old = retired_time(c['retired_key'])
    if old and old != ko:
        row['kickoff_corrected_from'] = old
        # Pipeline parent 2026-12-10 (0227): how far the time moved is part of the record, not something a reader
        # has to work out from two timestamps - a four-hour correction and a fifteen-minute one are different news.
        row['kickoff_corrected_gap_minutes'] = c.get('gap_minutes')
        row['kickoff_corrected_source'] = c['entry']['url']
        row['kickoff_corrected_note'] = ('the row published %s under %s; the read of %s at %s states %s'
                                         % (old, c['retired_key'], c['entry']['url'],
                                            c['entry']['read_at_utc'], ko))
    # A read the row already carries that states a different time is a refusal, not a silent replacement: the new
    # entry replaces the list on the row, and without this the only record of the other reading would be gone.
    other = [s for s in (c.get('row_sources') or [])
             if str(s.get('value_utc') or '') and s.get('value_utc') != ko]
    if other:
        row['kickoff_conflict'] = {'rejected_reading': dict(other[0]),
                                   'why': 'source_states_another_time',
                                   'kept_time_utc': ko}
    # 2026-12-10: this used to write an explicit None when it had no reason, which is the second of the three
    # shapes the centre carried for one field. A row leaves here through the same function the builder uses, so
    # "no reason" is the value `unrecorded` and never a blank.
    kp.finalise_row(row)
    return {'corrections': [{'retired_key': c['retired_key'], 'new_key': c['new_key'], 'row': row}]}


def apply_plan(plan_out, channels, layer, now=None):
    """Land the plan in both places. Returns the counts and every refusal that a write itself produced."""
    counts = {'recorded': 0, 'conflicted': 0, 'doubt_cleared': 0, 'corrected': 0, 'corrected_into_the_past': 0,
              'refused': len(plan_out['refused']), 'layer_updated': 0, 'layer_missing': 0, 'write_refused': 0}
    landed = []
    refusals = list(plan_out['refused'])
    by_key = {m.get('match_key'): m for m in channels.get('matches') or []}
    layer_by_key = {r.get('match_key'): r for r in layer.get('rows') or []}

    for rec in plan_out['recorded']:
        row = by_key.get(rec['match_key'])
        if row is not None and record_on_row(row, rec['entry']):
            counts['recorded'] += 1
            # Pipeline parent 2026-12-10 (0227): a zoned read that states the published time is the read a doubt
            # about that time was waiting for, so it clears the doubt. Nothing else does.
            if clear_read_conflict(row, rec['entry']):
                counts['doubt_cleared'] += 1
        lrow = layer_by_key.get(rec['match_key'])
        if lrow is None:
            counts['layer_missing'] += 1
        else:
            lrow['source'] = dict(rec['entry'])
            counts['layer_updated'] += 1

    for c in plan_out.get('conflicts') or []:
        row = by_key.get(c['match_key'])
        if row is None:
            counts['write_refused'] += 1
            refusals.append({'match_key': c['match_key'], 'date': c['date'] if 'date' in c else None,
                             'at': now_z(now),
                             'why': 'the conflict could not be recorded: the row is not in the published file'})
            continue
        record_on_row(row, c['entry'])
        row['kickoff_conflict'] = {'rejected_reading': dict(c['rejected_reading']), 'why': c['why'],
                                   'kept_time_utc': c['kept_time_utc'], 'gap_minutes': c['gap_minutes']}
        counts['conflicted'] += 1
        lrow = layer_by_key.get(c['match_key'])
        if lrow is not None:
            lrow['source'] = dict(c['entry'])
            counts['layer_updated'] += 1

    for c in plan_out['corrections']:
        patch = correction_patch(c)
        res = apply_patch(channels, patch)
        if res.get('problems'):
            counts['write_refused'] += 1
            refusals.append({'match_key': c['retired_key'], 'date': c['date'], 'at': now_z(now),
                             'why': 'the correction was refused: %s' % '; '.join(res['problems'][:2])})
            continue
        counts['corrected'] += 1
        landed.append(patch)
        by_key = {m.get('match_key'): m for m in channels.get('matches') or []}
        if corrected_into_the_past(by_key.get(c['new_key']) or {}, c['kickoff_utc'], now):
            counts['corrected_into_the_past'] += 1
            refusals.append({'match_key': c['new_key'], 'date': c['date'], 'at': now_z(now),
                             'why': ('the read states %s, which has already passed, and this fixture has not '
                                     'finished: the row was corrected, and the read is the thing to look at'
                                     % c['kickoff_utc'])})
        # the layer row for the same match moves with the correction: a layer row left at the old time is the
        # stale copy that made this queue necessary in the first place.
        lrow = layer_by_key.pop(c['retired_key'], None) or layer_by_key.pop(c['new_key'], None)
        if lrow is None:
            counts['layer_missing'] += 1
        else:
            history = list(lrow.get('key_history') or [])
            if c['retired_key'] not in history:
                history.append(c['retired_key'])
            lrow['key_history'] = history[-6:]
            lrow['match_key'] = c['new_key']
            lrow['kickoff_utc'] = c['kickoff_utc']
            lrow['date'] = c['kickoff_utc'][:10]
            lrow['source'] = dict(c['entry'])
            layer_by_key[c['new_key']] = lrow
            counts['layer_updated'] += 1
    return counts, refusals, landed


def move_downstream(root, patches, now=None):
    """The same corrections in match_center.json and match_stats.json, on the key the app clicks through."""
    moved = {}
    for patch in patches:
        for name, fn in (('match_center.json', apply_centre), ('match_stats.json', apply_stats)):
            q = os.path.join(root, name)
            if not os.path.exists(q):
                continue
            doc = json.load(open(q, encoding='utf-8'))
            side = fn(doc, patch)
            if side.get('moved'):
                save_feed(q, doc, now=now)
                moved[name] = moved.get(name, 0) + side['moved']
    return moved


MOVED_HOURS = 6.0
MOVED_WINDOW_HOURS = 24


def moved_over_six_hours(channels, now=None):
    """Rows whose published time moved more than six hours on a read made in the last 24 hours.

    Pipeline parent 2026-12-10: this is the number that says whether the display-zone trap is closed, and it is read
    off the rows as they are published rather than kept in a history file, so it cannot go stale and needs no second
    writer. A corrected row carries the time it replaced (`kickoff_corrected_from`) and the moment of the read that
    replaced it (`kickoff_sources[].read_at_utc`), so the pair is on the row.
    """
    now = now or dt.datetime.utcnow()
    since = now - dt.timedelta(hours=MOVED_WINDOW_HOURS)
    n = 0
    sample = []
    for row in channels.get('matches') or []:
        was = row.get('kickoff_corrected_from')
        if not was:
            continue
        read_at = None
        for src in row.get('kickoff_sources') or []:
            if not isinstance(src, dict):
                continue
            try:
                t = dt.datetime.strptime(str(src.get('read_at_utc') or '')[:19], '%Y-%m-%dT%H:%M:%S')
            except ValueError:
                continue
            if read_at is None or t > read_at:
                read_at = t
        if read_at is None or read_at < since:
            continue
        g = ydf.hours_apart(row.get('kickoff_utc'), was)
        if g is not None and abs(g) > MOVED_HOURS:
            n += 1
            sample.append('%s %+0.1fh' % (row.get('match_key'), g))
    return n, sample


ZONE_TRAP_WHY = 'the_display_zone_shifted_the_clock'


def repair_zone_shifted(channels, now=None, pins=None):
    """Put back the time the trap replaced, out of the record the row already carries.

    Pipeline parent 2026-12-10 (0231): the twelve rows a Riyadh session wrote each carry three facts - the time they
    replaced (`kickoff_corrected_from`), the read that replaced it, and the layer's earlier reading of the same
    fixture in the zone its listing was served in (`fixture_layer_source`). The move is a whole number of hours, the
    two readings name different zones, and the value restored is the one the row itself recorded as the time it
    replaced, so this decides nothing that is not already written on the row. The reading that replaced it stays on
    the row as a refused reading with its clock and its zone: the next reader sees what happened instead of a row
    that quietly changed back.

    A move that is not a whole number of hours, or one whose two readings are in the same zone, is a reschedule and
    is left alone - only a conversion has this signature.
    """
    now = now or dt.datetime.utcnow()
    by_key = {m.get('match_key'): m for m in channels.get('matches') or []}
    patches = []
    for row in channels.get('matches') or []:
        was = row.get('kickoff_corrected_from')
        ko = row.get('kickoff_utc')
        if not was or not ko or was == ko:
            continue
        if any(kp._pin_matches(row, p) and p.get('kickoff_utc') == ko
               for p in (pins or {}).get('corrections', [])):
            continue
        gap = ydf.hours_apart(ko, was)
        if not is_a_zone_shift(gap):
            continue
        served = row.get('fixture_layer_source')
        if not isinstance(served, dict) or served.get('value_utc') != was or not served.get('url'):
            continue
        newest = previous_read(row, url=served['url'])
        if not newest or newest.get('value_utc') != ko or not newest.get('source_display_zone'):
            continue
        if not served.get('source_display_zone') or served.get('source_display_zone') == newest.get('source_display_zone'):
            continue
        home, away = pair_of(row.get('match_key'))
        if not home or not away:
            continue
        retired = row.get('match_key')
        new_key = key_of(was, home, away)
        if new_key == retired:
            continue
        entry = dict(served)
        p = correction_patch({'kickoff_utc': was, 'new_key': new_key, 'retired_key': retired, 'entry': entry,
                              'reason': kp.SLOT_RESTORED, 'gap_minutes': int(round(abs(gap) * 60)),
                              'row_sources': [dict(newest)]})
        rec = p['corrections'][0]['row']
        prev = row.get('kickoff_refused_reads')
        prev = prev if isinstance(prev, dict) else {}
        recent = [x for x in (prev.get('recent') or []) if isinstance(x, dict)][-3:]
        if not recent or recent[-1].get('why') != ZONE_TRAP_WHY:
            recent = (recent + [{'why': ZONE_TRAP_WHY, 'rejected_reading': dict(newest),
                                 'kept_time_utc': was, 'restored_at_utc': now_z(now)}])[-3:]
        rec['kickoff_refused_reads'] = {'count': int(prev.get('count') or 0) + 1, 'recent': recent}
        legacy = [k for k in (row.get('legacy_keys') or []) if k]
        if retired not in legacy:
            legacy.append(retired)
        rec['legacy_keys'] = legacy[-6:]
        row.update(rec)               # the row keeps every field the patch does not name
        row.pop('kickoff_conflict', None)
        kp.finalise_row(row)
        by_key.pop(retired, None)
        by_key[new_key] = row
        patches.append(p)
    return patches


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--limit', type=int, default=LIMIT, help='hard cap on rows read in one run')
    ap.add_argument('--window-limit', type=int, default=WINDOW_LIMIT,
                    help='cap on rows inside the 48h publish window, which are recorded but never applied')
    ap.add_argument('--gap', type=float, default=GAP, help='seconds between day-listing reads')
    ap.add_argument('--now', default=None, help='ISO instant to treat as now (tests)')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args(argv)

    now = dt.datetime.strptime(a.now, '%Y-%m-%dT%H:%M:%SZ') if a.now else dt.datetime.utcnow()
    qpath = os.path.join(a.root, QUEUE)
    if not os.path.exists(qpath):
        print(json.dumps({'skipped': 'no queue file at %s' % qpath}))
        return 0
    queue = json.load(open(qpath, encoding='utf-8'))
    spath = os.path.join(a.root, STATE)
    state = json.load(open(spath, encoding='utf-8')) if os.path.exists(spath) else {'schema': 1, 'refused': {}}

    rows = due_rows(queue, state, a.limit, today=now.strftime('%Y-%m-%d'), window_limit=a.window_limit)
    due_total = len([r for r in (queue.get('rows') or []) if due_in(r) <= 0])

    listings = {}
    read_at = now_z(now)
    # Pipeline parent 2026-12-10 (0226): this lane asked the POST fragment which zone its clocks are in, and the
    # fragment carries no settings block, so the answer was None on every page and every correction was refused - 33
    # of them in data/kickoff_reread_worker.json, all for that one reason. The refusal was right and the reader was
    # blind: a guard that refuses everything is not protecting anything, it is recording that it cannot see. The zone
    # is the SESSION's, printed by the page that hands out the cookie, and this is the layer's own two steps.
    import http.cookiejar
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    opener.addheaders = [('User-Agent', ydf.UA)]
    try:
        session_page = ydf.fetch(ydf.FIXTURES_URL, None, opener=opener)
    except Exception as e:                        # noqa: BLE001 - no session page, no zone, and the plan says so
        session_page = ''
        print('the fixtures page did not answer (%s): the listing zone cannot be read, so nothing is converted'
              % e, file=sys.stderr)
    for n, day in enumerate(sorted({d for d in (listing_day(r) for r in rows) if d})):
        if n and a.gap:
            time.sleep(a.gap)                     # the site rate-limits hard; one read per day, spaced
        d = dt.date.fromisoformat(day)
        url = ydf.DATE_URL + '?' + ydf.locale_date(d)
        try:
            html = ydf.fetch(ydf.DATE_URL, {'get_date': ydf.locale_date(d)}, opener=opener)
        except Exception as e:                    # noqa: BLE001 - a page that would not load is not a read
            print('day listing %s failed: %s' % (day, e), file=sys.stderr)
            continue
        listings[day] = {'rows': ydf.parse_day(html), 'url': url, 'read_at_utc': read_at,
                         'zone': ydf.session_zone(html, session_page)}

    channels = json.load(open(os.path.join(a.root, CHANNELS), encoding='utf-8'))
    pins = kp.load_pins(os.path.join(a.root, 'data', 'kickoff_pins.json'))
    centre_path = os.path.join(a.root, 'match_center.json')
    hours = ydf.centre_hours(centre_path)
    # Owner 2026-12-13 (parent): the anchors are the rows whose time has a source behind it, and those sources live on
    # match_center.json - the channel file carries the same keys with no kickoff_sources at all, so measuring the zone
    # from it found 0 anchors on every read and the lane fell back to the declared zone it was meant to replace.
    try:
        published = json.load(open(centre_path, encoding='utf-8')).get('matches') or []
    except Exception as e:                        # noqa: BLE001 - no centre, no anchors, and the plan says so
        published = []
        print('the centre could not be read (%s): the read zone cannot be measured, so nothing is measured' % e,
              file=sys.stderr)
    repaired = repair_zone_shifted(channels, now=now, pins=pins)
    plan_out = plan(attach_source_history(rows, channels), listings, competition_hours=hours, pins=pins,
                    published=published)
    if a.dry_run:
        print(json.dumps({'rows': len(rows), 'due_total': due_total, 'days_read': len(listings),
                          'planned': {k: len(v) for k, v in plan_out.items()},
                          'refused': plan_out['refused'][:5]}, ensure_ascii=False, indent=1))
        return 0

    layer = json.load(open(os.path.join(a.root, LAYER), encoding='utf-8'))
    counts, refusals, landed = apply_plan(plan_out, channels, layer, now=now)
    counts['repaired_zone_shifted'] = len(repaired)
    # Owner 2026-12-13 (parent): a read whose zone could not be measured is still a read that happened. It is
    # recorded on the queue and in the state, and no time is taken from it.
    counts['zone_unknown'] = len(plan_out.get('zone_unknown') or [])
    if repaired:
        print('restored %d rows a display zone had moved (%s)'
              % (len(repaired), ', '.join(p['corrections'][0]['new_key'] for p in repaired[:5])), file=sys.stderr)
    counts['moved_downstream'] = move_downstream(a.root, repaired + landed, now=now)
    # Pipeline parent 2026-12-10: the number that says the trap is closed, printed every run. A row that moved more
    # than six hours on a read from the last day is a conversion that got through, not a reschedule.
    _moved, _moved_sample = moved_over_six_hours(channels, now)
    counts['moved_over_six_hours_24h'] = _moved
    if _moved:
        print('moved over six hours on a read in the last 24h: %d (%s)'
              % (_moved, ', '.join(_moved_sample[:5])), file=sys.stderr)

    for r in refusals:
        state.setdefault('refused', {})[r['match_key']] = {'why': r['why'], 'at': r['at'], 'date': r['date']}
    # Owner 2026-12-12 (parent): the queue recorded the deadline a row had to be read by and never whether it was
    # read, so "no read was recorded" and "no read happened" looked the same - and they did, for two days, while 29
    # rows sat past their deadline. One entry per row this run touched, with the moment, the feed that was read, what
    # came of it and why. A row nothing was read for gets no entry at all, and the queue writes null for it.
    def _reading(entry, outcome, why):
        e = entry or {}
        reading = {'at': e.get('read_at_utc') or now_z(now), 'by': e.get('feed') or e.get('source') or 'ys_day',
                   'outcome': outcome, 'why': why}
        # Owner 2026-12-13 (parent): the offset the read was converted in, and the rows it rested on, are written here
        # too. A recorded read lands on match_channels, which this lane puts back on purpose, so without this the
        # measurement that decided the conversion would leave no trace in any file that is published.
        if e.get('zone_offsets'):
            reading['zone_offsets'] = dict(e['zone_offsets'])
        if e.get('source_display_zone'):
            reading['source_display_zone'] = e.get('source_display_zone')
        return reading
    for r in plan_out['recorded']:
        state.setdefault('reads', {})[r['match_key']] = _reading(
            r.get('entry'), 'read', 'the listing states the time the row already carries')
    for r in plan_out.get('zone_unknown') or []:
        state.setdefault('reads', {})[r['match_key']] = _reading(
            r.get('entry'), 'zone_unknown', r.get('why'))
    for c in plan_out['corrections']:
        state.setdefault('reads', {})[c.get('retired_key')] = _reading(
            c.get('entry'), 'corrected', c.get('reason') or 'the listing states another time')
    for r in refusals:
        state.setdefault('reads', {})[r['match_key']] = {
            'at': r.get('at') or now_z(now),
            'by': ((r.get('entry') or {}).get('feed') or (r.get('entry') or {}).get('source') or 'ys_day'),
            'outcome': 'refused', 'why': r.get('why')}
    # 2026-12-18 (parent 08:39 EET): the centre lane is the only writer of match_center.json from now on, so the
    # corrections this worker applies to it are recorded here and applied by that lane's build. Without this the
    # move would live only in this lane's checkout: `refresh-kickoff-reread` stops staging the centre, and a
    # correction that nobody else can read is a correction that gets reverted by the next rebuild.
    # The same patches are recorded for `match_stats.json` under `stats_moves`, because that file's owner
    # (`refresh-stats`) replays them the same way - a correction moves a key in both files and neither of them is
    # this lane's to publish. Idempotent: `apply_centre`/`apply_stats` answer `absent` once the file already carries
    # the new key, so replaying the record is a no-op, and each list is bounded at the 500 most recent moves.
    moved_patches = []
    for c in (repaired + landed):
        for corr in (c.get('corrections') or []):
            if corr.get('retired_key') and corr.get('new_key'):
                moved_patches.append({'retired_key': corr.get('retired_key'), 'new_key': corr.get('new_key'),
                                      'row': corr.get('row') or {}, 'applied_at': now_z(now)})
    if moved_patches:
        for field in ('centre_moves', 'stats_moves'):
            kept = [m for m in (state.get(field) or [])
                    if m.get('new_key') not in {p.get('new_key') for p in moved_patches}]
            state[field] = (kept + moved_patches)[-500:]
    state['schema'] = 1
    state['last_run'] = now_z(now)
    state['counts'] = counts
    state['remaining_due'] = max(0, due_total - len(rows))
    state['limit'] = a.limit

    # 2026-12-10 (parent): match_channels.json carries a scope record, and save_feed refuses a write that does not
    # declare one. This worker does not run the scope filter - it reads one row's kickoff and writes it back - so it
    # says so: merged False is a statement about this writer, not a way past the guard. Without it every run raised
    # ValueError before writing, and the lane has been dead since the guard landed.
    # Parent 2026-12-12: kickoff-reread.yml puts match_channels.json back after this call - the channels lane
    # publishes the served file and this lane only records a read on a row - so the merge-log entry save_feed would
    # write describes a write that is thrown away. note_move=False is this lane saying so, and it is why the
    # workflow no longer carries `--allow channel_merge_log.json`.
    changed, stamp = save_feed(os.path.join(a.root, CHANNELS), channels, now=now,
                               scope={'merged': False, 'by': 'kickoff_reread_worker'}, note_move=False)
    # Pipeline parent 2026-12-10 (0227): a recorded read changes which rows fail the provenance guard's zone rule
    # (a read that carries its zone settles a zone-less one), and the guard refuses a baseline that still names a
    # row which has stopped failing. So the number moves in the same commit as the rows, from here.
    if changed or counts['doubt_cleared'] or counts['conflicted']:
        try:
            import repair_row_provenance as _repair
            _repair.write_baseline(a.root)
            print('baseline measured on the tree this run wrote')
        except Exception as e:                    # noqa: BLE001 - the guard, not this lane, owns the baseline
            print('the baseline was not measured: %s' % e, file=sys.stderr)
    if counts['layer_updated']:
        layer['generated_at'] = now_z(now)
        with open(os.path.join(a.root, LAYER), 'w', encoding='utf-8') as f:
            json.dump(layer, f, ensure_ascii=False, indent=1)
    with open(spath, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)

    # Pipeline parent 2026-12-10 (0227): a correction into the past is counted and printed, never swallowed.
    for r in refusals:
        if 'has already passed' in str(r.get('why') or ''):
            print('corrected into the past: %s | %s' % (r.get('match_key'), r.get('why')), file=sys.stderr)
    print(json.dumps({'rows': len(rows), 'due_total': due_total, 'days_read': len(listings),
                      'counts': counts, 'channels_changed': changed, 'marker': stamp,
                      'remaining_due': state['remaining_due'],
                      'refused': refusals[:5]}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
