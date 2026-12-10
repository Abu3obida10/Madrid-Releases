"""Row-level guard for every writer of the live tick map.

Owner 2026-12-09 (parent 05:25Z). Two writers publish live_ticks.json and nothing arbitrates between them: the
mirror replaces the whole file with the worker's payload, and live_job merges its own read over the published
map. Commit b876363de (00:01:16Z) replaced 31 rows the lane had written - 30 of them FT -> FT where only the
provenance moved (live_job -> 365scores), and one FT -> LIVE that stayed on the screen for 176 minutes because the
worker's status had been generated from the fixture time, not read from a live source.

Two rules, both about a row rather than a file:

  3. a terminal status (FT / POSTPONED / CANCELLED) is never reopened as LIVE by a status whose source is
     derived from the schedule - only a live source may reopen a finished match;
  4. a row whose content is identical is not touched, so a change of provenance alone is not a change.

Every row a rule holds is reported back to the caller, never dropped in silence: a row that disappears without a
trace is worse than a row that is wrong, because nobody can go looking for it.

Not in this module yet (parent's order: these two first): a per-row row_rank / row_written_utc so the arbitration
stops depending on which job committed last, and keeping rows the incoming payload no longer carries.
"""

# A status that ends a match. Nothing in this file reopens one except a live source saying it is playing.
TERMINAL = frozenset(('FT', 'POSTPONED', 'CANCELLED', 'CANCELED'))

# Statuses a writer inferred from the fixture time rather than read from a live feed. The worker marks these
# status_source='schedule' (and its own past-window guard writes 'schedule_window_guard').
SCHEDULE_DERIVED = frozenset(('schedule', 'schedule_window_guard', 'schedule_window'))

# The field a held row carries so the hold can be counted where the row is read. The document-level `guard` list in
# live_ticks.json is capped at fifty and rewritten every cycle; a mark on the row survives and travels with it.
LANE_GUARD = 'lane_guard'

# Fields that say who wrote a row, not what the row says. Two rows that differ only here are the same row.
# `lane_guard` is the mark this module puts on a row it held: it says what happened to the row, not what the row
# says, so it must not make a held row look different from the incoming row on the next cycle - a mark that churns
# the file every five minutes would be a worse defect than the silence it replaced.
PROVENANCE = ('status_source', 'served_from', LANE_GUARD)

# Kept beside the held status so the row cannot claim a minute for a match that is over.
MINUTE_FIELDS = ('minute', 'minute_text', 'minute_at')


def _status(value):
    return str(value or '').strip().upper()


def _source(value):
    return str(value or '').strip().lower()


def is_terminal(status):
    return _status(status) in TERMINAL


def is_schedule_derived(source):
    """Unknown counts as schedule-derived.

    Owner 2026-12-09 (parent 05:26Z): the row that stayed LIVE for 176 minutes carried status_source 'schedule',
    and the case just as bad is a row whose source says nothing at all - "nobody said why" is not a live source.
    The two mistakes are not equal: a finished row held wrongly loses a secondary update, a finished row shown
    LIVE tells the user something false.
    """
    return _source(source) in SCHEDULE_DERIVED or _source(source) == ''


def mark(held, prev, new):
    """What a held row says about itself: which rule held it, and which read its values still rest on.

    Owner 2026-12-09 (parent 09:00): a guard with no mark on the row cannot be measured. The run's log names the keys
    it held and then the next cycle starts from scratch, so "how many rows on the screen were held rather than read"
    had no answer anywhere. The mark names the read the published values came from (`values_read_at` - the lane's own
    read stamp, never a time of this module's invention) and the source of the row that was refused, so a reader can
    tell a held row from a freshly read one. It carries no timestamp of its own: a time that moves every cycle would
    rewrite the file to say that nothing changed.
    """
    return {
        LANE_GUARD: {
            'held': held,
            'values_read_at': prev.get('read_at_utc') or prev.get('changed_at_utc'),
            'kept_source': prev.get('status_source'),
            'incoming_source': new.get('status_source'),
        }
    }


def content(row, drop=PROVENANCE):
    """The row without its provenance: what the row says, not who said it."""
    if not isinstance(row, dict):
        return row
    return {k: v for k, v in row.items() if k not in drop}


def guard_row(prev, new, drop=PROVENANCE):
    """Return (row, note). `note` is None when the incoming row stands as it is.

    Rule 4 is checked first: a row that says the same thing is the same row, and the published one wins so the
    file does not churn its provenance on every run.
    """
    if not isinstance(prev, dict) or not isinstance(new, dict):
        return new, None

    if content(prev, drop) == content(new, drop):
        held = dict(prev)
        # A mark says the payload came back with the values already published, and which read they rest on. A row
        # with no read stamp at all - a stale restamp writes back the file it read, and some lanes never stamp a
        # row - has no read to name, and marking it would rewrite every row in the file to say that nothing was
        # read. The gate is on the published row because the contents are identical by the test above.
        if prev.get('read_at_utc') or prev.get('changed_at_utc'):
            held.update(mark('identical_content', prev, new))
        return held, {'held': 'identical_content',
                      'kept_status': prev.get('status'), 'new_status': new.get('status'),
                      'kept_source': prev.get('status_source'), 'new_source': new.get('status_source')}

    if is_terminal(prev.get('status')) and _status(new.get('status')) == 'LIVE' \
            and is_schedule_derived(new.get('status_source')):
        held = dict(new)
        held['status'] = prev.get('status')
        for f in MINUTE_FIELDS:
            if f in prev:
                held[f] = prev[f]
            else:
                held.pop(f, None)
        held['status_guard'] = ('held %s: %s would reopen a terminal status, and its source (%s) is derived from '
                                'the schedule' % (prev.get('status'), _status(new.get('status')),
                                                  _source(new.get('status_source'))))
        held.update(mark('terminal_reopened', prev, new))
        return held, {'held': 'terminal_reopened', 'kept_status': prev.get('status'),
                      'new_status': new.get('status'), 'new_source': new.get('status_source')}

    return new, None


def guard_map(prev, new, drop=PROVENANCE):
    """Apply the guard key by key. Returns (rows to publish, notes with the key added)."""
    out = dict(new or {})
    notes = []
    for key, row in (new or {}).items():
        before = (prev or {}).get(key)
        if before is None:
            continue
        kept, note = guard_row(before, row, drop)
        if note is not None:
            note['key'] = key
            notes.append(note)
            out[key] = kept
    return out, notes


# Stamps that say when a row was looked at, not what it says. Owner 2026-12-09 (parent 05:26Z): the mirror re-reads
# every row the lane carries on every cycle, so these move whether or not the value did; a file whose newest read
# never advances is a file build_match_center refuses to build from ("the newest read in this build is older than
# the published file"), which is what held the centre from 02:52Z.
# Source read times, not write stamps: they move when the source answers, so a row that carries a new one has been
# read again, not rewritten. Stripped per row before a row is compared, and named in the one definition so the two
# kinds of instant cannot be mixed.
from stamp_fields import SOURCE_READ_FIELDS as READ_STAMPS


def strip_reads(doc, keys=('rows', 'matches')):
    """A document body with the rows' read stamps removed - what the marker should be comparing."""
    if not isinstance(doc, dict):
        return doc
    out = dict(doc)

    def clean(row):
        if not isinstance(row, dict):
            return row
        row = {k: v for k, v in row.items() if k not in READ_STAMPS}
        s = row.get('score')
        if isinstance(s, dict) and 'as_of' in s:
            row['score'] = {k: v for k, v in s.items() if k != 'as_of'}
        return row

    for key in keys:
        v = out.get(key)
        if isinstance(v, list):
            out[key] = [clean(r) for r in v]
        elif isinstance(v, dict):
            out[key] = {k: clean(r) for k, r in v.items()}
    return out
