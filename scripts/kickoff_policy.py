"""Which kickoff times a row may publish, and what it says when it may not.

Owner 2026-12-08 (parent, 06:05): two of 340 in-scope kickoffs were wrong, and both came out of the same place - a
source that fills an unannounced time with a default slot (15:00 CET for LaLiga, a time the competition never
plays). Nothing in the tree could contradict it: build_match_scorers copies the centre's kickoff, the channels lane
takes its key from the centre's canon, and the gate compares no kickoff against any outside source. So a wrong time
is inherited by every file and no file can argue with it.

The reader therefore has to refuse a time it cannot stand behind, instead of passing it on. Three answers, in order:

 1. a pinned correction - a hand-verified time with the page it came from, recorded on the row itself;
 2. a pinned not-announced - the organiser published no time (a window, or "to be confirmed"), so the row publishes
    none and says why;
 3. the competition's own slot table - a time the competition does not play is not a time it announced. Such a row
    is treated as not announced, and the time the source claimed is kept in kickoff_source_time so the reader that
    goes to settle it starts from what was claimed.

The slot table is a filter on a time a source already gave us, never a source of a time. A time the table refuses is
removed from the row - the claimed value is kept in kickoff_source_time, which is the claim that was refused and NOT a
read time - and the table's own times are never copied into kickoff_utc. So no kickoff in the served feed has a table
as its origin, and "fixing" a row by filling it from the table would invent a time nobody announced.

A not-announced row publishes no kickoff: kickoff_utc and kickoff_gmt are null, kickoff_time_unknown is true,
kickoff_state is not_announced, kickoff_reason_ar says why, and the key takes the documented `date|NA|home|away`
shape - so a reader that splits the key is told the time is unknown rather than handed a time nobody announced.
`state` is left alone: it says what the match is doing, and this says what is known about its time.
"""
import datetime as dt
import json
import os
import re
import zoneinfo
from urllib.parse import urlsplit

STATE_NOT_ANNOUNCED = 'kickoff_not_announced'

# What the competition's slot table did with this row's time, written on the row itself. Owner 2026-12-08 (parent
# 08:09): kept/unchecked lived in the build log only, so a row the table checked and a row no table covers were
# identical in the file - the same defect as a count that lives in a log and nowhere a reader can see it.
SLOT_KEPT = 'kept'                               # the table covers this date and the time is one it plays
SLOT_UNCHECKED = 'unchecked'                     # a table exists for the competition but does not cover this date/day
SLOT_NO_TABLE = 'no_table'                       # the competition has no slot table at all: nothing can judge it
# Owner 2026-12-09 (parent): the old name for this was `impossible_slot`, and the name hid the defect it caused:
# it read like "not yet", while what it means is "the time this row carried is not one the competition plays, so
# the row now publishes no time at all". A row with no time has no read window, so it is never read - the name is
# why a fixture nobody would ever ask about looked like a fixture waiting its turn.
SLOT_IMPOSSIBLE = 'time_rejected_by_schedule'    # the table refused the time; the row now publishes no time
SLOT_IMPOSSIBLE_OLD = ('impossible_slot', 'time_rejected_by_schedule')  # what a served file may still carry
SLOT_NOT_CHECKED_PLAYED = 'not_checked_played'   # already played: the table never rewrites the past
SLOT_NOT_CHECKED_DECIDED = 'not_checked_decided'  # a pin or a correction settled this row before the table ran
SLOT_NO_TIME = 'no_time'                         # nothing to judge
# The table is a record of the slots we have seen a competition play, and a record is not a rule: it is rewritten
# every season and broadcasters add slots to it. Judging a source-stated time by "is it in the table" therefore
# refuses real times the table has not caught up with, and the row goes out with no clock at all. So a time the
# table does not list is published and flagged here instead of refused: a reader can act on an unusual time, and
# nobody can act on an empty one.
SLOT_UNUSUAL = 'unusual_slot'                    # not a slot the table lists: published, and flagged on the row
SLOT_UNUSUAL_REASON_AR = ('الوقت المعلن من المصدر (%s UTC) مش من أوقات البطولة المسجّلة عندنا؛ '
                          'بننشره ومعلّم كوقت غير معتاد')

# Owner 2026-12-09 (parent): the only value in this list that describes going BACK. Every other slot value judges a
# fresh read; this one names a correction that restores the time already recorded on the row's own kickoff_sources[]
# after the published row was found to disagree with it. Not `kept`: kept means the row was left alone, this means it
# was put back.
SLOT_RESTORED = 'restored_from_source'
SLOT_IMPOSSIBLE_WHY = 'impossible_slot'  # the why _not_announced keys the keep-the-time branch on

# Owner 2026-12-09 (parent 07:45): the other direction - a re-read that names a time the row has never recorded. The
# name alone would authorise a write, so it is only allowed together with a NEW source record on the same op
# (kickoff_sources[] entry carrying url, read_at_utc and value_utc equal to the new time). The time and its evidence
# move together or neither moves: the defect this names was a time that changed while its recorded source still said
# the old one.
REASON_REPLACED_BY_NEWER_READ = 'replaced_by_newer_read'

# Where a published time came from. kickoff_source_time is NOT this: on a not-announced row it carries the time the
# source claimed and we refused. The moment the settling page was read is kickoff_source_read_at.
KIND_PINNED = 'pinned'
KIND_OWN_READ = 'own_read'
KIND_LISTING_READ = 'listing_read'
KIND_CONFLICTED = 'conflicted'
KIND_UNRECORDED = 'unrecorded'
# Owner 2026-12-09 (parent 09:37): the time came back from canon, not from a live read. Named separately so a
# reader can tell a time we recovered from the record beside the row from a time a page just stated.
KIND_CANON_FALLBACK = 'canon_fallback'
# Owner 2026-12-09 (parent, 12:27): two more origins, so the field covers every way a served kickoff can be
# established instead of leaving two of them to borrow a word that means something else.
#
# `carried_from_key` - the published time was taken from a key the row already carried: a source wrote that hour at
# some point and the row has no read of it. `corrected_from_rejected_key` sets it. Until this existed those rows fell
# into `pinned` through kickoff_source_agreement='corrected', which claims a hand-verified page the row does not have.
#
# `no_time` - the row publishes no kickoff at all, so there is no origin to record. Distinct from `unrecorded`, which
# is a published time with no record behind it. While this was null a reader counting empty cells could not tell
# "nothing to source" from "a time nobody can source", and the two need different work.
KIND_CARRIED_FROM_KEY = 'carried_from_key'
KIND_NO_TIME = 'no_time'
# The zone a kickoff read was taken in. A read that does not say which zone its clock was printed in cannot be
# judged, and a read that says the wrong one is judged wrongly, so the zone carries where it came from:
#   page_zone      the page itself printed the zone with its clock ("the page prints the kickoff in GMT", "the page
#                  states the start in +00:00"). The zone is the page's statement, not the reader's setting.
#   reader_locale  the page printed a bare clock and the reader's locale supplied the zone.
#   venue          the venue's own zone, stated as such by the source.
# Pipeline parent 2026-12-11: a block said `page_said: "the page prints the kickoff in GMT"` and was stamped
# `reader_locale`. The page printed UTC; the reader's locale had nothing to do with it. A kind that names the wrong
# source of the time is the same defect as the field name that claimed the venue's zone.
ZONE_KIND_PAGE = 'page_zone'
ZONE_KIND_READER = 'reader_locale'
ZONE_KIND_VENUE = 'venue'
ZONE_KINDS = (ZONE_KIND_PAGE, ZONE_KIND_READER, ZONE_KIND_VENUE)

# What a page says when it prints the zone itself rather than leaving the clock bare.
_ZONE_SAID_TOKENS = ('gmt', 'utc', 'greenwich', '+00:00', 'zulu')


def stamp_zone_kind(sources):
    """Write `source_display_zone_kind` on every block whose page said which zone its clock was printed in.

    A block stamped `reader_locale` while `page_said` reads "the page prints the kickoff in GMT" carries the wrong
    source for its own time, and a block with no kind at all leaves the gate unable to say where the zone came from.
    Both are corrected here, from `page_said` alone: a block whose page said nothing is left exactly as it stands, so
    the gate can still name it. Returns the number of blocks it stamped.
    """
    stamped = 0
    for src in sources or []:
        if not isinstance(src, dict) or not src.get('source_display_zone'):
            continue
        kind = zone_kind_from_page_said(src.get('page_said'))
        if not kind:
            continue
        if src.get('source_display_zone_kind') != kind and \
                src.get('source_display_zone_kind') in (None, '', ZONE_KIND_READER):
            src['source_display_zone_kind'] = kind
            stamped += 1
    return stamped


def zone_kind_from_page_said(page_said):
    """The kind of zone a read's clock was printed in, read off what the page itself said. '' when it said nothing.

    Read, never guessed: a block with no `page_said` and no kind stays without one, so the gate can name it.
    """
    said = str(page_said or '').strip().lower()
    if not said:
        return ''
    if any(token in said for token in _ZONE_SAID_TOKENS):
        return ZONE_KIND_PAGE
    if 'reader' in said or 'local' in said:
        return ZONE_KIND_READER
    return ''


ORIGIN_CONFLICTED = 'conflicted'

KINDS = (KIND_OWN_READ, KIND_LISTING_READ, KIND_PINNED, KIND_CONFLICTED, KIND_UNRECORDED,
         KIND_CANON_FALLBACK, KIND_CARRIED_FROM_KEY, KIND_NO_TIME)

# The four answers a reader asked for, rolled up from the kinds. `read` is a page this row names; `from_record` is a
# record the row or the lane beside it already carried, not a read of this value; `from_schedule` is the competition's
# slot table, which may never supply a time; `unknown` is a published time with no record behind it.
ORIGIN_READ = 'read'
ORIGIN_FROM_RECORD = 'from_previous_record'
ORIGIN_FROM_SCHEDULE = 'from_competition_schedule'
ORIGIN_UNKNOWN = 'unknown'


def _utc(s):
    s = str(s or '')
    if not s:
        return None
    try:
        v = dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return None
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def load_slots(path):
    """{competition_ar: [rule, ...]} from data/kickoff_slots.json.

    A competition carries one rule per kind of round it plays, because a league's weekend slots are not its midweek
    slots: a weekend table applied to a Wednesday round blanks real times. Each rule names the UTC times it allows,
    the dates it was built for, and the days it governs.
    """
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for comp, entry in (doc.get('slots') or {}).items():
        rules = entry if isinstance(entry, list) else [entry]
        built = []
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            applies = rule.get('applies')
            lo = _utc(applies[0]) if isinstance(applies, list) and len(applies) == 2 else None
            hi = _utc(applies[1]) if isinstance(applies, list) and len(applies) == 2 else None
            built.append({'utc': {str(t) for t in rule.get('utc') or []}, 'lo': lo, 'hi': hi,
                          'days': rule.get('days') or 'any',
                          'evidence': rule.get('evidence') or {}})
        if built:
            out[comp] = built
    return out


def load_pins(path):
    """({'corrections': [...], 'not_announced': [...]}, note) from data/kickoff_pins.json."""
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {'corrections': [], 'not_announced': []}
    return doc


def _side_ids(rec):
    """(home id, away id) as the row names them: explicit ids first, then the key's positions."""
    home, away = rec.get('home_team_id'), rec.get('away_team_id')
    if home in (None, '') or away in (None, ''):
        parts = str(rec.get('match_key') or '').split('|')
        if len(parts) == 4:
            home = home if home not in (None, '') else parts[2]
            away = away if away not in (None, '') else parts[3]
    return home, away


def _id(v):
    """A team id as both lanes spell it: the centre carries an int, a key carries 'ys:101667'."""
    s = str(v if v is not None else '').strip()
    return s[3:] if s.startswith('ys:') else s


def _pin_matches(rec, pin):
    """A pin names a fixture by its two sides and its date, or by its two sides inside a published window.

    A fixture whose own date is not announced is pinned by `date_window`, not by `date`. Matching it on a date
    would hold the row by the very thing we are saying we do not know: the moment the reader moves the date - and
    that is exactly why the window exists - a date-matched pin stops matching in silence and the row takes a source
    time back, looking fixed while it is not. The key is still allowed as a fallback for a row that has not moved.
    """
    # 2026-12-09 (parent 09:58): the pin's key was matched here as a fallback, and it is the key BEFORE the
    # correction - so the field named `match_key` held the wrong key, and two pins in the file were mirror images
    # of each other (one moving 12-13 to 12-14, one moving 12-14 to 12-13) with nothing in the record to say which
    # one was the correction except kickoff_utc. The field is `match_key_before` now and it is not an identity:
    # a pin names its fixture by its two sides and its date, or by its two sides inside a published window.
    home, away = _side_ids(rec)
    if not (_id(home) == _id(pin.get('home_team_id')) and _id(away) == _id(pin.get('away_team_id'))):
        return False
    date = str(rec.get('date') or '')[:10] or str(rec.get('match_key') or '')[:10]
    window = pin.get('date_window')
    if isinstance(window, list) and len(window) == 2:
        lo, hi = str(window[0])[:10], str(window[1])[:10]
        return lo <= date <= hi
    return date == str(pin.get('date') or '')[:10]


def _rekey(rec, new_date, new_time):
    """A kickoff correction re-keys the row: the key names the time, so leaving it would name the old one.

    Owner 2026-12-09 (parent 10:30): a missing time used to be joined straight into the key, so a correction with
    no time wrote the word `None` into the identity - `2026-12-10|None|ys:...`. That is the dangerous shape: a
    raise shows up as a red run, while a polluted key publishes and outlives the bug that wrote it. `NA` is the
    documented stand-in for a time nobody announced, so it is allowed; anything that is not `NA` or `HH:MM` is
    refused, the row keeps its own key, and the refusal is written on the row with its reason.
    """
    old = str(rec.get('match_key') or '')
    parts = old.split('|')
    if len(parts) != 4:
        return False
    time_ok = str(new_time) == 'NA' or bool(re.match(r'^\d\d:\d\d$', str(new_time or '')))
    if not new_date or not time_ok:
        rec['kickoff_rekey_refused'] = {
            'key': old, 'new_date': new_date, 'new_time': new_time,
            'why': 'no kickoff time to key the correction with: a key with anything but NA or HH:MM in its time '
                   'slot is not a key any reader can use, so the correction is refused and the row keeps its own',
        }
        return False
    new = '|'.join([new_date, new_time, parts[2], parts[3]])
    if new == old:
        return False
    legacy = list(rec.get('legacy_keys') or [])
    if old not in legacy:
        legacy.append(old)
    rec['legacy_keys'] = legacy
    rec['match_key_previous'] = old
    rec['match_key'] = new
    if rec.get('canon'):
        cparts = str(rec['canon']).split('|')
        if len(cparts) == 3:
            rec['canon'] = '|'.join([rec.get('kickoff_utc') or new_time] + cparts[1:])
    return True


def _canon_time(rec):
    """The time canon holds for this row, or None. canon is `2026-12-10T18:00:00Z|ys:home|ys:away`.

    Owner 2026-12-09 (parent 09:37): canon is the record the channels lane keeps beside the row, and it is the only
    place a refused reading can be recovered from without inventing a time. It is read, never assumed: a canon with
    `NA` in the time slot has no time and this returns None.
    """
    head = str(rec.get('canon') or '').split('|')[0].strip()
    if not head or head.upper() == 'NA':
        return None
    return _utc(head)


def _thaw_refused_slot(rec):
    """The time this row lost to the old refusal rule, from the row's own record of it, or None.

    A row refused under the old rule published no time at all, and the loop below never asks the table about a row
    already settled as not_announced - so correcting the table could never restore it. The time that was refused is
    still on the row in kickoff_source_time. Only that value is ever restored here: nothing is inferred, and a row
    with no such record stays as it is.
    """
    if rec.get('kickoff_utc'):
        return None
    if str(rec.get('kickoff_policy') or '') not in SLOT_IMPOSSIBLE_OLD \
            and str(rec.get('kickoff_slot_state') or '') not in SLOT_IMPOSSIBLE_OLD:
        return None
    return _utc(rec.get('kickoff_source_time'))


def _not_announced(rec, reason_ar, evidence=None, why='', date_window=None):
    """Publish no kickoff at all, and say why. Returns True when the row changed.

    When the organiser has published a window instead of a date, the window is published on the row too: the reader
    must see "8 to 10 January", not an empty date that reads as missing data. The row keeps the source's own date so
    the key stays a date|NA|home|away key, and `kickoff_date_unknown` says that date is not confirmed.
    """
    home, away = _side_ids(rec)
    date = str(rec.get('date') or '')[:10] or str(rec.get('match_key') or '')[:10]
    old_time = rec.get('kickoff_utc')
    # Owner 2026-12-09 (parent 09:37): a row already marked not_announced is not necessarily a row with nothing to
    # publish. If canon holds a time for it, the policy has to look before it calls the row settled.
    canon_time = _canon_time(rec) if (not old_time and why == SLOT_IMPOSSIBLE_WHY) else None
    if rec.get('kickoff_state') == 'not_announced' and not old_time and not canon_time:
        return False
    if why == SLOT_IMPOSSIBLE_WHY:
        # Owner 2026-12-09 (parent 13:25): the refusal is recorded, and the attempts are counted. Until now
        # `kickoff_conflict` held the last refusal only, so a source that kept repeating the same refused reading
        # looked exactly like one that was refused once, and "how often was this row refused" had no answer in the
        # file. `count` counts DISTINCT refused readings, not builds: a rebuild that repeats the same refusal does
        # not inflate it, because a number that grows with build frequency measures the build, not the source.
        # `recent` keeps the last three, so a repeat is visible without the row growing.
        _prev = rec.get('kickoff_refused_reads')
        _prev = _prev if isinstance(_prev, dict) else {}
        _count = int(_prev.get('count') or 0)
        _recent = [x for x in (_prev.get('recent') or []) if isinstance(x, dict)][-3:]
        _last = _recent[-1] if _recent else {}
        _kept = old_time or (canon_time.strftime('%Y-%m-%dT%H:%M:%SZ') if canon_time else None)
        _new = {'why': why, 'rejected_reading': evidence, 'reason_ar': reason_ar, 'kept_time_utc': _kept}
        if _last.get('rejected_reading') != evidence or _last.get('why') != why:
            _count += 1
            _recent = (_recent + [_new])[-3:]
        rec['kickoff_refused_reads'] = {'count': _count, 'recent': _recent}
    if old_time and why == SLOT_IMPOSSIBLE_WHY:
        # Owner 2026-12-09 (parent 08:43): a refused reading does not erase a time the row already published. The
        # row keeps the time it had, records the reading that was refused beside it, and says so; only a row that
        # never had an accepted time publishes none. A withdrawn or postponed time is a different fact and still
        # clears the time below, because there the organiser took it back rather than us refusing a reading.
        rec['kickoff_source_time'] = old_time
        rec['kickoff_conflict'] = {'rejected_reading': evidence, 'why': why,
                                   'reason_ar': reason_ar, 'kept_time_utc': old_time}
        rec['kickoff_time_unknown'] = False
        # `conflicted` said the sources disagreed, and here nothing disagreed: one page stated a time the table does
        # not know about. The row carries that fact on `kickoff_slot_unusual` and the refusal stays in
        # kickoff_conflict as the evidence it is.
        rec.pop('kickoff_state', None)
        rec['kickoff_reason_ar'] = reason_ar
        rec['kickoff_slot_unusual'] = True
        rec['kickoff_policy'] = SLOT_UNUSUAL
        return True
    if canon_time:
        # Owner 2026-12-09 (parent 09:37), decision (ب) plus recovery from canon: a refused reading never erases an
        # accepted time, and when the row has none left the policy asks canon - the record the channels lane keeps
        # beside this row - and publishes the time it holds, marked as the fallback it is. The last live reading
        # disagreed with it, so the row says `conflicted` rather than looking freshly confirmed. A live accepted
        # reading always wins: this branch only runs when the row carries no time at all, and only for a refused
        # reading. A withdrawn, postponed or cancelled time is a different fact - `why` is not the slot reason
        # there - and still clears the time below. No canon time, no time: nothing is invented to make a number green.
        rec['kickoff_utc'] = canon_time
        if 'kickoff_gmt' in rec:
            rec['kickoff_gmt'] = canon_time.strftime('%H:%M')
        rec['kickoff_source_time'] = canon_time
        rec['kickoff_source_kind'] = KIND_CANON_FALLBACK
        rec['kickoff_conflict'] = {'rejected_reading': evidence, 'why': why, 'reason_ar': reason_ar,
                                   'kept_time_utc': canon_time, 'recovered_from': 'canon'}
        rec['kickoff_time_unknown'] = False
        rec['kickoff_state'] = 'conflicted'
        rec['kickoff_reason_ar'] = reason_ar
        rec['kickoff_policy'] = why
        parts = str(rec.get('match_key') or '').split('|')
        if len(parts) == 4:
            new_key = '%s|%s|%s|%s' % (parts[0], canon_time.strftime('%H:%M'), parts[2], parts[3])
            if new_key != rec['match_key']:
                legacy = list(rec.get('legacy_keys') or [])
                if rec['match_key'] not in legacy:
                    legacy.append(rec['match_key'])
                rec['legacy_keys'] = legacy
                rec['match_key_previous'] = rec['match_key']
                rec['match_key'] = new_key
        return True
    if old_time:
        rec['kickoff_source_time'] = old_time
    rec['kickoff_utc'] = None
    if 'kickoff_gmt' in rec:
        rec['kickoff_gmt'] = None
    rec['kickoff_time_unknown'] = True
    rec['kickoff_state'] = 'not_announced'
    rec['kickoff_reason_ar'] = reason_ar
    if isinstance(date_window, list) and len(date_window) == 2:
        rec['kickoff_date_unknown'] = True
        rec['kickoff_date_window'] = [str(date_window[0])[:10], str(date_window[1])[:10]]
        if not (rec['kickoff_date_window'][0] <= date <= rec['kickoff_date_window'][1]):
            # the row sits outside the window the organiser published: that is news, not a match, so it is left
            # alone here and reported by the caller rather than pinned to a window it has left.
            return False
    if evidence:
        rec['kickoff_evidence'] = evidence
    if why:
        rec['kickoff_policy'] = why
    parts = str(rec.get('match_key') or '').split('|')
    if len(parts) == 4 and date and str(home) and str(away):
        old = rec['match_key']
        new = '%s|NA|%s|%s' % (date, parts[2], parts[3])
        if new != old:
            legacy = list(rec.get('legacy_keys') or [])
            if old not in legacy:
                legacy.append(old)
            rec['legacy_keys'] = legacy
            rec['match_key_previous'] = old
            rec['match_key'] = new
        if rec.get('canon'):
            cparts = str(rec['canon']).split('|')
            if len(cparts) == 3:
                rec['canon'] = '|'.join(['NA'] + cparts[1:])
    return True


def _rule_day_ok(days, ko):
    """A weekend rule must not judge a midweek fixture, and a midweek rule must not judge a weekend one."""
    days = str(days or 'any')
    if days == 'weekend':
        return ko.weekday() in (5, 6)
    if days == 'midweek':
        return ko.weekday() < 5
    return True


LISTING_PAGE_MARKERS = ('match_date_to', 'get_date=', '/calendrier', '/competitions/', '/calendar')


def is_listing_page(url):
    """True when the url is a day/round listing rather than one fixture's own page.

    `own_read` says the row names the page its time was read from, and that page is the fixture's. A row whose url
    is a listing is a `listing_read`, and measured 2026-12-11 seven such rows were served as `own_read` - two of
    them two rows on the same day listing, which is what a listing is. The marker is the page's shape, not a list
    of domains, so a new listing on a known site is caught without a table entry.
    """
    u = str(url or '').strip().lower()
    if not u.startswith('http'):
        return False
    return any(m in u for m in LISTING_PAGE_MARKERS)


def record_source(rec):
    """Say, on the row, what record the published kickoff rests on, and when that record was read.

    Owner 2026-12-08 (parent 08:09): kickoff_source existed on the five hand-settled rows only, so the feed could not
    say where any other kickoff time came from - which is the defect the whole kickoff question started from. Every
    row with a time now names one of three kinds, and a row carrying a time with no read behind it says `unrecorded`
    rather than looking settled. `unrecorded` is the number that has to fall; it is not a value to fill in later by
    guessing.

    `own_read` says the row carries its own recorded read of a page, and that this read is the only record it has. It
    does NOT claim the read produced the value: measured 2026-12-08, all 480 rows with a time also sit in
    match_channels.json with the same kickoff_utc, so the two agree everywhere and neither file can say which one
    wrote the time. Calling it `page_read` would have been that one inference too far.
    """
    # 2026-12-11 (parent 07:30): two reads that disagree are a disagreement before they are anything else, so this
    # check comes before every branch that names a kind - including `pinned`. A pinned row returns early, and it
    # returned before the loop that compares `kickoff_sources`, so a fixture a person settled could be read twice an
    # hour apart and keep publishing the settled minute with no mark on it. Measured on the served centre: 15 rows
    # are pinned or corrected, and `2026-12-10|18:00|ys:101752|ys:101745` publishes 18:00 while the page it names
    # states 20:00 - two facts on one row that nothing compared.
    _srcs = [x for x in (rec.get('kickoff_sources') or []) if isinstance(x, dict) and x.get('value_utc')]
    if len({str(x.get('value_utc')) for x in _srcs}) > 1:
        rec['kickoff_source_kind'] = KIND_CONFLICTED
        return KIND_CONFLICTED
    if rec.get('kickoff_source_kind') == KIND_CANON_FALLBACK:
        return KIND_CANON_FALLBACK
    # Owner 2026-12-09 (parent, 12:27): before the pin branch, because the adoption path sets
    # kickoff_source_agreement='corrected' too and used to leave here calling itself `pinned`. A time taken from a key
    # the row already carried is not a page anyone read for this value.
    if rec.get('kickoff_policy') == 'corrected_from_rejected_key':
        rec['kickoff_source_kind'] = KIND_CARRIED_FROM_KEY
        return KIND_CARRIED_FROM_KEY
    if rec.get('kickoff_policy') == 'pinned' or rec.get('kickoff_source_agreement') == 'corrected':
        rec['kickoff_source_kind'] = KIND_PINNED
        return KIND_PINNED
    if not rec.get('kickoff_utc'):
        # no time to source; kickoff_state says why there is none, and this word says the field is not unknown but
        # empty. Owner 2026-12-09 (parent, 12:27).
        rec['kickoff_source_kind'] = KIND_NO_TIME
        return KIND_NO_TIME
    # 2026-12-08 (parent 10:45): kickoff_source may not carry prose. Two served rows came in with a sentence in it
    # that described where the time had been checked ("Al Tai official site + ysscores 19378686 + 365scores
    # 4795534"), while the field is the page. The sentence is a note; the field keeps the page the row actually read.
    src = rec.get('kickoff_source')
    if src and not str(src).strip().lower().startswith('http'):
        text = str(src).strip()
        note = str(rec.get('kickoff_source_note') or '').strip()
        if note and note in text:
            rec['kickoff_source_note'] = text
        else:
            rec['kickoff_source_note'] = (text + ' | ' + note) if note else text
        rec['kickoff_source'] = None

    # Owner 2026-12-08 (parent 12:09): every source a row has now travels with it, not only the best one, so a row
    # can say "read off the day listing" (weaker, and the first to be read again), or "two pages disagree" instead
    # of picking a winner and hiding the other. The list is the record; the single fields below stay as the pointer
    # to the source the published value came from.
    sources = [x for x in (rec.get('kickoff_sources') or []) if isinstance(x, dict) and x.get('value_utc')]
    if sources:
        values = {str(x.get('value_utc')) for x in sources}
        if len(values) > 1:
            rec['kickoff_source_kind'] = KIND_CONFLICTED
            return KIND_CONFLICTED
        kinds = {x.get('kind') for x in sources}
        if KIND_OWN_READ in kinds:
            rec['kickoff_source_kind'] = KIND_OWN_READ
            first = [x for x in sources if x.get('kind') == KIND_OWN_READ][0]
        else:
            rec['kickoff_source_kind'] = KIND_LISTING_READ
            first = sources[0]
        # 2026-12-11 (parent 07:04): `setdefault` writes only when the key is absent, so a row carrying
        # `kickoff_source: null` from an earlier build kept the null and the page it had read stayed in
        # `kickoff_sources` alone. Measured on the served centre: 417 rows said `recorded`, listed a listing page
        # with a read time, and published `kickoff_source: null`; the 15 that did get the url were the ones whose
        # key was missing rather than empty. The row is the surface a reader opens, so the page goes there when the
        # field is empty, whatever the key's history.
        if not str(rec.get('kickoff_source') or '').strip():
            rec['kickoff_source'] = first.get('url')
        if not str(rec.get('kickoff_source_read_at') or '').strip():
            rec['kickoff_source_read_at'] = first.get('read_at_utc')
        # The stored read time is the moment the fetch ran, not a page read: 279 of those 417 rows share one
        # second. Writing it is right; letting it pass for a per-row read is not, so the row says which it is.
        if first.get('read_at_utc'):
            note = str(rec.get('kickoff_source_note') or '').strip()
            stamp = ('the stored read time is the batch fetch that carried this listing, not a per-row page read')
            if stamp not in note:
                rec['kickoff_source_note'] = (note + ' | ' + stamp) if note else stamp
        return rec['kickoff_source_kind']
    url = rec.get('source_url')
    read = rec.get('read_at_utc')
    if url and read:
        rec['kickoff_source_kind'] = KIND_OWN_READ if not is_listing_page(url) else KIND_LISTING_READ
        if not rec.get('kickoff_source'):
            rec['kickoff_source'] = url
        if not rec.get('kickoff_source_read_at'):
            rec['kickoff_source_read_at'] = read
        return rec['kickoff_source_kind']
    rec['kickoff_source_kind'] = KIND_UNRECORDED
    return KIND_UNRECORDED


def _read_stating_another_minute(rec):
    """The read recorded on this row that states a kickoff other than the one published."""
    published = _utc(rec.get('kickoff_utc'))
    if published is None:
        return None
    for src in rec.get('kickoff_sources') or []:
        if not isinstance(src, dict):
            continue
        value = _utc(src.get('value_utc'))
        if value is not None and value != published:
            return src
    return None


def mark_correction_disagreement(rows):
    """A row whose time a correction settled, and whose own recorded read states another minute, says so.

    The published value stays the correction: it is the time a page quoted, and the read beside it is the weaker
    record. What may not happen is the silence - a correction that outranks a read and records nothing about it
    leaves a fixed-looking time in the tree that no later reader can check. The row keeps both values and the
    counter beside the file names how many rows are in that state, so the disagreement is a number that moves
    instead of a fact nobody knows. Returns how many rows carry it.
    """
    found = 0
    for rec in rows or []:
        settled = (str(rec.get('kickoff_source_agreement') or '') == 'corrected'
                   or rec.get('kickoff_policy') == 'pinned')
        other = _read_stating_another_minute(rec) if settled else None
        if other is None:
            rec.pop('kickoff_source_disagreement', None)
            continue
        rec['kickoff_source_disagreement'] = {
            'value_utc': other.get('value_utc'),
            'source': other.get('url'),
            'read_at_utc': other.get('read_at_utc'),
            'rule': 'the correction is published and this read states another minute; both are kept so the '
                    'disagreement is counted rather than settled in silence',
        }
        found += 1
    return found


def source_kind_conflicts(rows):
    """Every row whose kickoff_source does not match its kickoff_source_kind.

    Owner 2026-12-08 (parent 10:45): a field named for a page may not carry prose, and a kind that says "this row
    was read" may not sit on a row with no page to show for it. `own_read` needs a URL, `unrecorded` must not carry
    one, and a value that is not a URL is never a source. The count is published with the file, so the rule is
    visible to a reader and not only to whoever opens the build log.

    Owner 2026-12-09 (parent 09:45): the sixth kind, canon_fallback, had no branch here, so a row carrying it passed
    by being unknown to this check. A kind that names a record is held to that record: the canon beside the row has
    to hold the minute the row publishes.
    """
    out = []
    for r in rows or []:
        kind = r.get('kickoff_source_kind')
        if not kind:
            continue
        if r.get('kickoff_source_disagreement') and _read_stating_another_minute(r) is None:
            out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': r.get('kickoff_source'),
                        'why': 'a disagreement flag with no read stating another minute'})
        src = r.get('kickoff_source')
        is_url = bool(src) and str(src).strip().lower().startswith('http')
        if _names_schedule_as_origin(r):
            out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                        'why': 'a time whose evidence names the competition schedule: the table filters a time, '
                               'it never supplies one'})
        if kind == KIND_CANON_FALLBACK:
            # Its own branch, not the catch-all below: a canon_fallback row normally carries the last live read's
            # url in kickoff_source, so nothing else here would look at it at all. `canon` is
            # `2026-12-10T18:00:00Z|ys:home|ys:away`; a canon with `NA` or nothing in the time slot means the row
            # published a time with nothing behind it, which is the state this kind exists to make visible.
            canon_time = _canon_time(r)
            published = _utc(r.get('kickoff_utc'))
            if canon_time is None:
                out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                            'why': 'canon_fallback with no time in canon'})
            elif published is None or canon_time != published:
                out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                            'why': 'canon_fallback whose canon holds %s and the row publishes %s'
                                   % (canon_time.isoformat(),
                                      published.isoformat() if published else None)})
        if kind == KIND_OWN_READ and not is_url:
            out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                        'why': 'own_read with no page in kickoff_source'})
        elif kind == KIND_LISTING_READ:
            # a listing read is a read, but a weaker one: it names the listing page and when it was read, or it is
            # not a listing read at all. It may never claim the page the numbers were written from.
            entry = [x for x in (r.get('kickoff_sources') or []) if x.get('kind') == KIND_LISTING_READ]
            if not entry or not str(entry[0].get('url') or '').lower().startswith('http') or not entry[0].get('read_at_utc'):
                out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                            'why': 'listing_read with no listing url and read time'})
        elif kind == KIND_CONFLICTED and len({str(x.get('value_utc')) for x in (r.get('kickoff_sources') or [])}) < 2:
            out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                        'why': 'conflicted without two different values named'})
        elif kind == KIND_UNRECORDED and is_url:
            out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                        'why': 'unrecorded carrying a page'})
        elif kind == KIND_CARRIED_FROM_KEY:
            # Owner 2026-12-09 (parent, 12:27): a time taken from a key must name that key. A row that says "carried
            # from a record" and cannot show which record is the same as a row that says nothing.
            ev = r.get('kickoff_evidence') or {}
            if not ev.get('key'):
                out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                            'why': 'carried_from_key with no key naming the record the hour came from'})
        elif kind == KIND_NO_TIME:
            if r.get('kickoff_utc'):
                out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                            'why': 'no_time on a row that publishes a time'})
        elif src and not is_url:
            out.append({'match_key': r.get('match_key'), 'kind': kind, 'kickoff_source': src,
                        'why': 'kickoff_source is not a page'})
    return out


def _names_schedule_as_origin(rec):
    """True when a row's own evidence says the slot table supplied its time.

    Nothing in the tree sets this: the table is a filter, never a source. It is read rather than assumed so that a path
    that ever starts taking a time from the table is counted as the defect it is, instead of hiding behind `unrecorded`
    or a zero nobody recomputed. Owner 2026-12-09 (parent, 12:27).
    """
    ev = rec.get('kickoff_evidence') or {}
    if str(ev.get('source') or '') in ('slot_table', 'competition_schedule'):
        return True
    return str(rec.get('kickoff_policy') or '').startswith('adopted_from_schedule')


def origin_counts(rows):
    """How many rows rest on each origin, published beside the file.

    Owner 2026-12-09 (parent, 12:27): "every kickoff says where its time came from, and what is unknown stays
    unknown". The count travels with the file so a reader sees the four answers without opening a build log:

      read                    - a page this row names (own_read, listing_read, pinned)
      from_previous_record    - a record already carried beside the row: the canon, or a key a source wrote
      from_competition_schedule - never. The slot table filters a time, it does not supply one. A non-zero count
                                here is a defect and also lands in source_kind_conflicts()
      unknown                 - a published time with no record behind it: the number that has to fall, never a
                                box to fill by guessing
      no_time                 - nothing published, so nothing to source

    `key_time_no_row_time` is not an origin: it counts rows whose own key names an hour while the row publishes none.
    Those are the third state with no guard - the centre's own guard only asks rows that state a time - so the count
    travels with the file until a guard that catches them exists.
    """
    rows = list(rows or [])
    by = {k: 0 for k in KINDS}
    other = 0
    pinned_with_time = 0
    without_time = 0
    key_time_no_row_time = 0
    schedule = 0
    disagreeing = 0
    for r in rows:
        if r.get('kickoff_source_disagreement'):
            disagreeing += 1
        kind = r.get('kickoff_source_kind')
        if _names_schedule_as_origin(r):
            schedule += 1
        if kind in by:
            by[kind] += 1
        else:
            other += 1
        if not r.get('kickoff_utc'):
            without_time += 1
            _kd, kt = _key_kickoff(r.get('match_key'))
            if kt:
                key_time_no_row_time += 1
        elif kind == KIND_PINNED:
            pinned_with_time += 1
    counts = {
        'rows': len(rows),
        ORIGIN_READ: by[KIND_OWN_READ] + by[KIND_LISTING_READ] + pinned_with_time,
        ORIGIN_FROM_RECORD: by[KIND_CANON_FALLBACK] + by[KIND_CARRIED_FROM_KEY],
        ORIGIN_FROM_SCHEDULE: schedule,
        ORIGIN_UNKNOWN: by[KIND_UNRECORDED],
        # 2026-12-11 (parent 07:03): a row whose two reads disagree has a time and a page and belongs to no bucket,
        # so it was the one row the four answers did not account for - 805 of 806 on the served centre, and the
        # missing row was the most sourced one on the file. `two_reads_disagree` was already published beside the
        # four; it is an origin here because it is where that row's time came from.
        ORIGIN_CONFLICTED: by[KIND_CONFLICTED],
        'no_time': without_time,
        'two_reads_disagree': by[KIND_CONFLICTED] + disagreeing,
        'correction_overruled_a_read': disagreeing,
        'by_kind': by,
        'unrecognised': other,
        'key_time_no_row_time': key_time_no_row_time,
    }
    # The sentence is generated from the counts, not written by hand: it used to read "the 18 rows that say no_time
    # plus the 5 whose no-time decision is pinned" while the value beside it was 14, and a block whose job is to
    # account for every row cannot carry prose that disagrees with its own numbers.
    total = (counts[ORIGIN_READ] + counts[ORIGIN_FROM_RECORD] + counts[ORIGIN_FROM_SCHEDULE]
             + counts[ORIGIN_UNKNOWN] + counts[ORIGIN_CONFLICTED] + counts['no_time'])
    counts['accounted'] = total
    counts['unaccounted'] = len(rows) - total
    counts['rule'] = (
        'every row lands in exactly one of read / from_previous_record / from_competition_schedule / unknown / '
        'conflicted, or in no_time when it publishes no kickoff. from_competition_schedule is 0 by rule: the slot '
        'table filters a time and never supplies one. counted here: read %d + from_previous_record %d + '
        'from_competition_schedule %d + unknown %d + conflicted %d + no_time %d = %d of %d rows'
        % (counts[ORIGIN_READ], counts[ORIGIN_FROM_RECORD], counts[ORIGIN_FROM_SCHEDULE], counts[ORIGIN_UNKNOWN],
           counts[ORIGIN_CONFLICTED], counts['no_time'], total, len(rows)))
    return counts


def _key_kickoff(key):
    """(date, 'HH:MM') from a documented `date|HH:MM|home|away` key, or (None, None)."""
    parts = str(key or '').split('|')
    if len(parts) < 2:
        return (None, None)
    d, t = parts[0].strip(), parts[1].strip()
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', d):
        return (None, None)
    m = re.match(r'^(\d{1,2}):(\d{2})$', t)
    if not m:
        return (None, None)
    return (d, '%02d:%s' % (int(m.group(1)), m.group(2)))


def _key_times(rec):
    """Every time a key on this row names, including the keys that were rejected for disagreeing with it."""
    out = []
    for item in rec.get('rejected_legacy_keys') or []:
        key = item.get('key') if isinstance(item, dict) else item
        kd, kt = _key_kickoff(key)
        if kd and kt:
            out.append((kd, kt, key))
    for key in rec.get('legacy_keys') or []:
        kd, kt = _key_kickoff(key)
        if kd and kt:
            out.append((kd, kt, key))
    return out


def _key_names_this_fixture(key, rec):
    """True when a key's own two competitor ids are the row's own two.

    Measured 2026-12-12 16:10 Cairo on the served centre. `2026-12-14|18:00|ys:101745|ys:139526` (Al Ahly Egypt x
    Petrol Asyut) took 18:00Z from `2026-12-14|18:00|ys:101605|ys:139526`, and `ys:101605` is Al Ahly **Bahraini**,
    away at عالي in the Bahraini Premier League on 2026-12-11. The loop matched the date and the hour and never
    looked at the ids, so a time from another country's match became this row's written evidence. The value was
    right by luck (365 game 4804786 starts 20:00+02:00); the provenance beside it named a different fixture, which
    is the kind of evidence that makes the next reader delete a correct time.
    """
    parts = str(key or '').split('|')
    own = str(rec.get('match_key') or '').split('|')
    if len(parts) != 4 or len(own) != 4:
        return False
    return parts[2:] == own[2:]


def _adopt_accepted_candidate(rec, rules, ko, taken):
    """Take the time a source already gave, when the schedule refuses the row's own time and accepts that one.

    Owner 2026-12-09 (parent): «الوقت اللي جدول البطولة بيقبله يكسب على الوقت اللي بيرفضه، ومرشّح وقت يقدر يملا
    صف مالوش وقت». The case that produced this: a kickoff read in Cairo was stored as UTC (20:00 Cairo written as
    20:00Z), the Egyptian table refused 20:00Z, and the same kickoff was already sitting in a rejected key as
    18:00Z - the hour the league actually plays. The row published no time, so no read window ever opened on it.

    The table is still only a filter, never a source: every time adopted here comes from a key a source wrote, and
    the table is asked one question - does this competition play at that hour on that date.
    """
    allowed = set()
    for r in rules:
        allowed.update(r.get('utc') or [])
    if not allowed:
        return False
    own_date = str(rec.get('date') or '')[:10]
    parts = str(rec.get('match_key') or '').split('|')
    if len(parts) != 4:
        return False
    for kd, kt, key in _key_times(rec):
        if kd != own_date or kt not in allowed:
            continue
        # 2026-12-12 16:10 Cairo: a key is a time only for the fixture its ids name. A key that plays at the same
        # hour on the same day for another club is not a candidate for this row - it is another match.
        if not _key_names_this_fixture(key, rec):
            continue
        if ko is not None and kt == ko.strftime('%H:%M'):
            continue
        new_key = '|'.join([kd, kt, parts[2], parts[3]])
        if new_key != rec.get('match_key') and new_key in taken:
            continue
        rec['kickoff_utc'] = '%sT%s:00Z' % (kd, kt)
        rec['date'] = kd
        rec['kickoff_time_unknown'] = False
        rec.pop('kickoff_state', None)
        rec['kickoff_source_agreement'] = 'corrected'
        rec['kickoff_reason_ar'] = (
            'الوقت اللي كان على الصف (%s) مش من أوقات البطولة، والوقت %s جاي من مفتاح المصدر نفسه وهو من أوقات '
            'البطولة' % (ko.strftime('%H:%M') + 'Z' if ko else 'مفيش', kt + 'Z'))
        rec['kickoff_evidence'] = {'source': 'rejected_legacy_key', 'key': key,
                                   'slot_table_evidence': (rules[0].get('evidence') if rules else None)}
        rec['kickoff_policy'] = 'corrected_from_rejected_key'
        rec['rejected_legacy_keys'] = [x for x in (rec.get('rejected_legacy_keys') or [])
                                       if (x.get('key') if isinstance(x, dict) else x) != key]
        taken.add(new_key)
        _rekey(rec, kd, kt)
        return True
    return False


POLICY_UNRECORDED = KIND_UNRECORDED


CONTRACT_BLOCK = ('kickoff_policy', 'kickoff_state', 'kickoff_evidence', 'kickoff_reason_ar',
                  'kickoff_time_unknown', 'kickoff_source_kind', 'kickoff_slot_state')
STATE_UNRECORDED = 'unrecorded'
# 2026-12-10 (owner): `kickoff_state` was filled with STATE_UNRECORDED whenever a path left it blank, so the field
# said "no read state was recorded for this row's time" on 694 of 699 served rows - while 371 of them carried a
# kickoff_sources reading whose value_utc IS the time they publish. A reader that trusts the word (`if
# kickoff_state == 'unrecorded': drop the time`) throws away the time on 371 rows that prove it. The row's own
# record decides it now, and this is the value it gets when the record states the published time.
STATE_RECORDED = 'recorded'


DECIDED_SLOT_STATES = (SLOT_NOT_CHECKED_DECIDED, SLOT_NOT_CHECKED_PLAYED)


def records_a_decision(rec):
    """Whether this row carries evidence that somebody decided something about its time.

    Three markers, each one a branch of kickoff_policy.apply() that had a reason to write: a policy kind other than
    `unrecorded`, a corrected source agreement, or a slot state that says the table was settled another way.
    """
    pol = str(rec.get('kickoff_policy') or '').strip()
    if pol and pol != POLICY_UNRECORDED:
        return True
    if str(rec.get('kickoff_source_agreement') or '').strip() == 'corrected':
        return True
    return str(rec.get('kickoff_slot_state') or '').strip() in DECIDED_SLOT_STATES


_CLOCK = re.compile(r'(\d{1,2}):(\d\d)')
_CLOCK_THEN_UTC = re.compile(r'(\d{1,2}):(\d\d)\s*\(?\s*(?:UTC|GMT)\b')
_CLOCK_THEN_IANA = re.compile(r'(\d{1,2}):(\d\d)\s*\(([A-Za-z]+/[A-Za-z_]+)\)')
_ZONE_IANA = re.compile(r'\(([A-Za-z]+/[A-Za-z_]+)\)')
_ZONE_PLAIN = re.compile(r'\b(UTC|GMT)\b')
_DAY = re.compile(r'(\d{4}-\d\d-\d\d)')


def pin_reading_value(evidence):
    """The time the pin's own page states, as UTC, or None when the page's text does not state one.

    The value is read off the page's sentence - `says` or `quote`, the pin author's record of what the page said -
    and never off the kickoff the pin decided. A field filled from our own decision would be a row citing itself, and
    the whole point of the state is that the row can name a page that says the time it publishes.

    The read is strict on purpose: a clock and a zone and a date, or nothing. A page whose text names no zone cannot
    be turned into a UTC value by guessing one, so it yields None and its row keeps saying `unrecorded`, which is the
    truth about that row rather than a gap to be filled.
    """
    if not isinstance(evidence, dict):
        return None, 'the pin carries no evidence object'
    text = str(evidence.get('says') or evidence.get('quote') or '')
    if not text:
        return None, 'the pin records no sentence from the page'
    day = _DAY.search(text)
    if not day:
        return None, 'the page text names no date'
    # The clock and the zone have to be the pair the page wrote together. A sentence that states the same moment
    # twice - "17:00 بتوقيت القاهرة (15:00 UTC)" - names two clocks and one zone token, and reading the first clock
    # with the second clock's zone invents a third time. So a clock next to its own zone wins, and a sentence whose
    # clocks and zones cannot be paired yields nothing.
    clock, zone = None, None
    paired = _CLOCK_THEN_UTC.search(text)
    if paired:
        clock = (int(paired.group(1)), int(paired.group(2)))
        zone = dt.timezone.utc
    else:
        paired = _CLOCK_THEN_IANA.search(text)
        if paired:
            clock = (int(paired.group(1)), int(paired.group(2)))
            try:
                zone = zoneinfo.ZoneInfo(paired.group(3))
            except Exception:
                return None, 'the zone the page names is not one this build can read'
    if clock is None:
        clocks = [(int(h), int(m)) for h, m in _CLOCK.findall(text) if int(h) < 24 and int(m) < 60]
        zones = list(_ZONE_IANA.findall(text)) + list(_ZONE_PLAIN.findall(text))
        if len(clocks) == 1 and len(zones) == 1:
            clock = clocks[0]
            if zones[0] in ('UTC', 'GMT'):
                zone = dt.timezone.utc
            else:
                try:
                    zone = zoneinfo.ZoneInfo(zones[0])
                except Exception:
                    return None, 'the zone the page names is not one this build can read'
        elif clocks and not zones:
            return None, 'the page text names a clock but no zone to read it in'
        elif clocks:
            return None, 'the page text names more than one clock and does not pair them with a zone'
    if clock is None:
        return None, 'the page text names no clock'
    if zone is None:
        return None, 'the page text names a clock but no zone to read it in'
    try:
        local = dt.datetime.strptime(day.group(1), '%Y-%m-%d').replace(
            hour=clock[0], minute=clock[1], tzinfo=zone)
    except ValueError:
        return None, 'the date and clock the page names are not a moment'
    return local.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), None


def record_pin_date_disagreements(rows, pins):
    """A pin whose own `date` disagrees with its own `kickoff_utc` is written on the row it pins.

    Measured 2026-12-11: two of the nineteen pinned rows carry a pin whose `date` is the date before the correction
    and whose `kickoff_utc` is the corrected one. The count already existed (`date_moved_without_window`), but a count
    is not a record: the row itself looked settled. Which of the two is right needs a fresh read of the page, so
    nothing is decided here - the disagreement is written and the time is left where it is.
    """
    found = 0
    by_ids = {}
    for pin in pins.get('corrections') or []:
        ko = _utc(pin.get('kickoff_utc'))
        pin_date = str(pin.get('date') or '')[:10]
        if ko is None or not pin_date or ko.strftime('%Y-%m-%d') == pin_date:
            continue
        # A pin that carries a `date_window` is one that documents the move it makes, and the window is how it keeps
        # matching the row it fixed. The disagreement between its own `date` and its own `kickoff_utc` is still a
        # fact about the pin, so it is written either way; the window is named with it rather than used to hide it.
        by_ids.setdefault((_id(pin.get('home_team_id')), _id(pin.get('away_team_id'))), []).append(
            (pin_date, ko.strftime('%Y-%m-%dT%H:%M:%SZ'), pin.get('date_window')))
    if not by_ids:
        return 0
    for rec in rows:
        home, away = _side_ids(rec)
        for pin_date, ko, window in by_ids.get((_id(home), _id(away))) or []:
            if str(rec.get('kickoff_utc') or '') != ko:
                continue
            rec['pin_date_disagrees'] = {
                'pin_date': pin_date, 'pin_kickoff_utc': ko, 'row_date': str(rec.get('date') or '')[:10],
                'pin_date_window': window,
                'rule': 'the pin\'s own date disagrees with its own kickoff_utc; which one is right needs a fresh '
                        'read of the page, so the time is left as it stands and the disagreement is written'}
            found += 1
            break
    return found


# Pipeline parent 2026-12-11: a listing read states a clock the page printed and the zone it printed that clock in.
# With no zone the conversion is an assumption wearing a number's clothes. `2026-12-17|18:00|ys:494050|ys:9867`
# published 18:00Z on a fixture six days out, resting on a listing read whose raw clock was 12:00 م, which named no
# zone and whose own value_utc was 2026-12-16T20:00Z - a UTC invented from an offset nobody supplied. So a listing
# read with no region may not produce a kickoff time: it is still the page the row's time was read from, and it is
# still named on the row, but it is not a reading that states the time, and a row resting only on such reads is
# `unrecorded` with the reason on the row.
LISTING_ZONE_FIELDS = ('source_display_zone', 'clock_zone')


def source_zone(src):
    """The zone a read says it converted its clock in, or None when it says nothing."""
    for f in LISTING_ZONE_FIELDS:
        v = str((src or {}).get(f) or '').strip()
        if v:
            return v
    return None


def zone_absent_reason_for(src):
    """Why a read that printed a clock states no time: the page it read never said which zone the clock was in.

    The field is `zone_absent_reason` on the read itself, the one `repair_kickoff_records.ZONE_ABSENT` already writes
    and `feed_gate.validate_feeds.check_clock_zone_coverage` already reads, so a row that cannot state its zone is
    counted as a row that said why instead of a row that said nothing.
    """
    return ('the page this clock was printed on states no zone (%s, raw clock %s), so the clock was never '
            'converted and this read states no time'
            % (str((src or {}).get('url') or 'no url recorded'),
               str((src or {}).get('raw_clock') or 'not recorded')))


def mark_zone_absent(src):
    """Say on the read why it carries no zone. Never overwrites a reason already recorded there."""
    if isinstance(src, dict) and not source_zone(src) and not str(src.get('zone_absent_reason') or '').strip():
        src['zone_absent_reason'] = zone_absent_reason_for(src)
    return src


MIN_AGREEING_SOURCES = 2
WHY_TWO_SOURCES_AGREE = 'two_independent_sources_agree'
WHY_ONE_LISTING_READ_DISAGREED = 'one_listing_read_disagreed'


def _source_host(url):
    """The host a read came from. One host is one source, however many rows it fills."""
    try:
        return urlsplit(str(url or '')).netloc.lower().replace('www.', '', 1)
    except ValueError:
        return ''


def times_by_independent_source(rec):
    """{value_utc: [hosts]} over the row's own reads. Two rows on one site are still one source."""
    out = {}
    for s in rec.get('kickoff_sources') or []:
        if not isinstance(s, dict):
            continue
        v = str(s.get('value_utc') or '')
        h = _source_host(s.get('url'))
        if v and h:
            out.setdefault(v, set()).add(h)
    return {v: sorted(h) for v, h in out.items()}


def rests_on_one_listing_read(rec):
    """True when the published time rests on a single read of a listing page and nothing else.

    Owner 2026-12-13 (parent): 450 of 806 published rows take their time from a `listing_read`, and the ones the
    review caught had exactly this shape - one entry in `kickoff_sources`, one read, `read_count: 1`, the clock
    repeated down the page. A row with a second read, or with a read of its own page, is not this case and this
    returns False for it: a batch of fixtures that really do kick off together is a real round, and turning those
    into "not announced" would break the app.
    """
    ko = str(rec.get('kickoff_utc') or '')
    if not ko:
        return False
    srcs = [s for s in (rec.get('kickoff_sources') or []) if isinstance(s, dict)]
    stating = [s for s in srcs if str(s.get('value_utc') or '') == ko]
    if len(stating) != 1 or str(stating[0].get('kind') or '') != KIND_LISTING_READ:
        return False
    ev = rec.get('kickoff_evidence') if isinstance(rec.get('kickoff_evidence'), dict) else {}
    count = ev.get('read_count')
    return count in (None, 0, 1)


def prefer_two_sources_over_one_listing(rows):
    """A time two independent sources agree on beats a time one listing read printed.

    Owner 2026-12-13 (parent): "الترتيب بالأدلة" - a time two independent sources state outranks a time one listing
    read printed. That is not choosing between two sources; it is counting how many independent pages state the
    time. Three FA Cup third-round ties were published at 15:00Z from a single read of one day listing while two
    other sources agreed on different times for them.

    Three outcomes, and the third is the one that matters most - it is the case that does nothing:
      * two or more independent sources state the same time and it is not the published one -> the row publishes
        their time, and the time it published before stays in `kickoff_replaced_from` with the read behind it.
      * one other source states a different time and nothing agrees with either -> the row publishes no time
        (`kickoff_time_unknown`, `kickoff_reason_ar`): one listing read against one page is not a decision, and a
        time nobody can point two pages at is not a fact the card may state.
      * nothing else on the row states a time -> the row is left exactly as it is. A repeated clock is not by
        itself evidence of anything; a batch that really plays at one hour is a real batch.

    Returns {'adopted': n, 'unknown': n, 'left': n}.
    """
    out = {'adopted': 0, 'unknown': 0, 'left': 0}
    for rec in rows or ():
        if not isinstance(rec, dict) or not rests_on_one_listing_read(rec):
            out['left'] += 1
            continue
        published = str(rec.get('kickoff_utc') or '')
        by = times_by_independent_source(rec)
        agreeing = {v: h for v, h in by.items() if v != published and len(h) >= MIN_AGREEING_SOURCES}
        others = {v: h for v, h in by.items() if v != published}
        src = rec['kickoff_sources'][0]
        if agreeing:
            # most independent hosts wins; a tie goes to the earliest instant so two builds agree on the answer
            value = sorted(agreeing.items(), key=lambda kv: (-len(kv[1]), kv[0]))[0][0]
            hosts = agreeing[value]
            winner = next((s for s in rec.get('kickoff_sources') or []
                           if isinstance(s, dict) and str(s.get('value_utc') or '') == value
                           and _source_host(s.get('url')) in hosts), None) or {}
            rec['kickoff_replaced_from'] = {
                'value_utc': published,
                'kind': KIND_LISTING_READ,
                'url': src.get('url'),
                'read_at_utc': src.get('read_at_utc'),
                'raw_clock': src.get('raw_clock'),
                'why': 'two independent sources state another time for this fixture',
                'sources': [{'url': s.get('url'), 'read_at_utc': s.get('read_at_utc'),
                             'value_utc': s.get('value_utc')}
                            for s in (rec.get('kickoff_sources') or [])
                            if isinstance(s, dict) and str(s.get('value_utc') or '') == value],
            }
            rec['kickoff_utc'] = value
            rec['kickoff_source'] = winner.get('url')
            rec['kickoff_source_read_at'] = winner.get('read_at_utc')
            rec['kickoff_source_time'] = value
            rec['kickoff_source_count'] = len(hosts)
            rec['kickoff_source_agreement'] = 'two_independent_sources'
            rec['kickoff_source_kind'] = KIND_OWN_READ if not is_listing_page(winner.get('url')) else KIND_LISTING_READ
            rec['kickoff_time_unknown'] = False
            rec.pop('kickoff_state', None)
            rec.pop('kickoff_reason_ar', None)
            _rekey(rec, value[:10], value[11:16])
            out['adopted'] += 1
            continue
        if len(others) == 1:
            value, hosts = list(others.items())[0]
            # a second reading of the SAME site is not a second source: two day listings of one site that disagree
            # are a moved fixture, and that is a different fact (and a different pass) from two sites disagreeing.
            if set(hosts) <= {_source_host(src.get('url'))}:
                out['left'] += 1
                continue
            evidence = next((s for s in rec.get('kickoff_sources') or []
                             if isinstance(s, dict) and str(s.get('value_utc') or '') == value), None)
            reason = ('الوقت مش معلن: عندنا قراية قائمة واحدة بتقول %s، ومصدر تاني بيقول وقت مختلف (%s) - '
                      'مفيش مصدرين متفقين على أي وقت، فالوقت مش مؤكد'
                      % (src.get('raw_clock') or published[11:16], (value or '')[11:16] or value))
            if _not_announced(rec, reason, evidence=evidence, why=WHY_ONE_LISTING_READ_DISAGREED):
                out['unknown'] += 1
            else:
                out['left'] += 1
            continue
        out['left'] += 1
    print('kickoff evidence order: %d row(s) walked, %d took the time two sources agree on, %d lost a time only one '
          'listing read stated, %d left alone'
          % (len(rows or ()), out['adopted'], out['unknown'], out['left']))
    return out


def states_a_zone(src):
    """Whether this read may state a kickoff time: a listing read has to name the zone it converted in.

    This is about the TIME, not about where the row's time came from. `record_source` still names a regionless
    listing read as the page the row was read from, because that is what happened and a row that hides it is worse.
    What it may not do is count as a reading that states the published time.
    """
    return not (str((src or {}).get('kind') or '') == KIND_LISTING_READ and not source_zone(src))


def reading_states_the_time(rec):
    """True when the row lists a read whose value is the time it publishes.

    The proof is on the row: a kickoff_sources entry with a url, the time it was read, and that time's value equal to
    the published kickoff_utc. A reading of another time is not a reading of this one, and a source with no url is
    not a reading anybody can follow.
    """
    ko = str(rec.get('kickoff_utc') or '')
    if not ko:
        return False
    for s in rec.get('kickoff_sources') or []:
        if isinstance(s, dict) and s.get('value_utc') == ko and s.get('url') and s.get('read_at_utc') \
                and states_a_zone(s):
            return True
    # A pin's record is a reading too: a page, when it was read, and the time the page's own sentence states. It is
    # kept in kickoff_evidence rather than kickoff_sources because it is the record of a decision, but a row that
    # carries one does not have to publish `unrecorded` for it - 19 pinned rows did, with the page and the read time
    # on the row and the page's own sentence naming the time.
    ev = rec.get('kickoff_evidence')
    if isinstance(ev, dict) and ev.get('value_utc') == ko and (ev.get('source_url') or ev.get('url')) \
            and ev.get('read_at_utc'):
        return True
    # 2026-12-11 (parent 07:04): a row can name the page it came from on the row itself, with the time that page was
    # read, and list no `kickoff_sources` at all. Measured on the served centre: 275 rows said `unrecorded` while
    # carrying a fixture page in `kickoff_source` and a read time in `kickoff_source_read_at` (264 of them), so the
    # state denied a record the row was holding. This is the weaker of the two records - it names a page and a read,
    # and it does not store the time the page stated - so it counts, and `kickoff_evidence` says which basis it used.
    url = str(rec.get('kickoff_source') or '').strip()
    read = str(rec.get('kickoff_source_read_at') or '').strip()
    # Pipeline parent 2026-12-11: this third basis was added on main at 07:04 today, and a listing page cannot use
    # it. The pointer names a page and when it was read; it does not store the zone the clock on that page was in.
    # On a fixture's own page the time is the page's own statement, so the pointer is a record of it. On a day
    # listing the page printed a bare clock and the row's only zone came from the session that read it, which is
    # what `is_listing_page` already separates - so a listing pointer says where the row was read, not what the
    # time is, and without this a regionless listing read walks back in through the path added this morning.
    if url.lower().startswith('http') and read and not is_listing_page(url):
        return True
    return False


def finalise_row(rec):
    """The kickoff block, complete on every row, whichever path built it.

    2026-12-10: the block was written by four conditional branches of apply() and by one other writer
    (kickoff_reread_worker.correction_patch), so of 699 served rows 338 carried no kickoff_policy key at all and
    338 carried an explicit None. Of the seven fields here, kickoff_source_kind and kickoff_slot_state were already
    on all 699 and the other five were null on 675 to 694 rows: one field set, three shapes, two writers.

    Neither shape is an answer. The screen prints kickoff_reason_ar, so a row without a sentence says nothing to
    the viewer; and a null in a field whose contract says it is present means the contract was not applied, which
    reads the same as a build that never ran. Every value written here is one the row can stand behind:

      kickoff_policy      the row's own slot state when that state says a decision settled it, else `unrecorded` -
                          the time is published and nothing on the row says where it came from.
      kickoff_state       `recorded` when the row lists a read that states the time it publishes, else
                          `unrecorded` - no read state was recorded for this row's time.
      kickoff_evidence    {'state': 'recorded', ...} from the row's own kickoff_sources, else {'state': 'unrecorded'}.
      kickoff_reason_ar   empty unless the row records a decision (a policy kind, a correction, a decided slot).
                          An empty display field is the answer "nothing to say"; a sentence on a row that knows
                          nothing is text the viewer reads and nobody can act on.
      kickoff_time_unknown  derived from the row: no kickoff_utc means the time is unknown. Not a guess.
      kickoff_source_kind is `own_read` when the row lists the read it came from and `unrecorded` when it lists none;
      both it and kickoff_slot_state are only filled when a path left them blank, so a recorded value always wins.
    """
    if not str(rec.get('kickoff_policy') or '').strip():
        # A row whose slot state says the table was settled another way has a policy, even when no branch wrote one:
        # that state is the record of the decision, so it is the value rather than a default that denies it.
        # Only `not_checked_decided` names a decision about where the time came from. `not_checked_played` says the
        # table never rewrites the past - it is a slot state, not a policy, and 293 played rows carry it.
        _slot = str(rec.get('kickoff_slot_state') or '').strip()
        rec['kickoff_policy'] = _slot if _slot == SLOT_NOT_CHECKED_DECIDED else POLICY_UNRECORDED
    # The state is a claim about the row's own record, so the record sets it - including on a row that already
    # carries `unrecorded` from an earlier build, because that is exactly the row the word is wrong about. Measured
    # 2026-12-10: 371 of the 694 rows carrying `unrecorded` listed a reading that states the very time they publish.
    # A state that names a decision (`not_announced`, `conflicted`) is somebody's answer and is left alone.
    _state = str(rec.get('kickoff_state') or '').strip()
    if not _state or _state == STATE_UNRECORDED:
        rec['kickoff_state'] = STATE_RECORDED if reading_states_the_time(rec) else STATE_UNRECORDED
    elif _state == STATE_RECORDED \
            and [x for x in (rec.get('kickoff_sources') or []) if isinstance(x, dict)] \
            and not any(states_a_zone(x) for x in (rec.get('kickoff_sources') or []) if isinstance(x, dict)) \
            and not reading_states_the_time(rec):
        # Pipeline parent 2026-12-11: `recorded` is a claim about the row's own record, and a record made of listing
        # reads that name no zone cannot carry it. Without this, a row that was `recorded` once keeps the word
        # through every rebuild - the state is only re-derived where it is empty or already `unrecorded`.
        rec['kickoff_state'] = STATE_UNRECORDED
    srcs = rec.get('kickoff_sources')
    srcs = srcs if isinstance(srcs, list) else []
    # Pipeline parent 2026-12-11: a row that publishes a time resting only on listing reads that name no zone says
    # why it is `unrecorded`. Silence there is the state that reads as "nobody checked" when the truth is "checked,
    # and the read could not produce a time".
    if srcs and not any(states_a_zone(x) for x in srcs if isinstance(x, dict)):
        for _x in srcs:
            mark_zone_absent(_x)
        _ev = rec.get('kickoff_evidence')
        _ev = _ev if isinstance(_ev, dict) else {}
        _ev['state'] = STATE_UNRECORDED
        _ev['why'] = 'the_listing_names_no_zone'
        rec['kickoff_evidence'] = _ev
    ev = rec.get('kickoff_evidence')
    if ev is None or (isinstance(ev, (dict, list, str)) and not ev):
        # a row that lists its reads says so; a row that lists none says that instead. Neither is a blank object.
        if srcs:
            rec['kickoff_evidence'] = {'state': 'recorded', 'read_count': len(srcs),
                                       'first_read_at_utc': (srcs[0] or {}).get('read_at_utc')}
        else:
            rec['kickoff_evidence'] = {'state': STATE_UNRECORDED}
    ev = rec.get('kickoff_evidence')
    # Pipeline parent 2026-12-11: a non-empty evidence dict with no `state` matched neither branch above - it is not
    # empty, and it is not a row whose reads name no zone - so it passed through every rebuild untouched. Measured:
    # 18 of 806 rows carried a citation and no state, in four different shapes, and no rebuild would ever have fixed
    # them. The state is derived from the row's own kickoff_state, which the lines above already settled from
    # reading_states_the_time, and the citation is KEPT: replacing the dict with {'state': ...} would throw away the
    # only record of where the time came from. A kickoff_state that names a decision (not_announced, conflicted)
    # derives nothing here - a decision is not a statement about what the record holds - so such a row keeps its
    # stateless evidence and still fails check_row_provenance.py.
    if isinstance(ev, dict) and not str(ev.get('state') or '').strip():
        _derived = str(rec.get('kickoff_state') or '').strip()
        if _derived in (STATE_RECORDED, STATE_UNRECORDED):
            ev['state'] = _derived
    # 2026-12-10: the reason is a display field, so it is only filled where the row records a decision. It is
    # written by the branch that made the decision, never invented here; a row that knows nothing says nothing.
    _reason = str(rec.get('kickoff_reason_ar') or '').strip()
    rec['kickoff_reason_ar'] = _reason if (_reason and records_a_decision(rec)) else ''
    if rec.get('kickoff_time_unknown') is None:
        rec['kickoff_time_unknown'] = not bool(str(rec.get('kickoff_utc') or '').strip())
    if not str(rec.get('kickoff_source_kind') or '').strip():
        rec['kickoff_source_kind'] = KIND_OWN_READ if srcs else KIND_UNRECORDED
    if not str(rec.get('kickoff_slot_state') or '').strip():
        rec['kickoff_slot_state'] = SLOT_NOT_CHECKED_PLAYED if rec.get('kickoff_passed_s') else SLOT_UNCHECKED
    return rec


def _drop_refusal(rec):
    """A row the table keeps does not carry the sentence from the pass that refused its time.

    Pipeline parent 2026-12-10: the Premier League's 20:15 was added to the table with its evidence on 2026-12-09, and
    five rows went on carrying kickoff_conflict {why: impossible_slot} and the Arabic note that says the announced
    time is not one the competition plays. The verdict moved and the sentence stayed - a state that describes a moment
    and outlives it, in the same family as score_is_current and compared_against: stale. A kept row has nothing to
    explain, so the record of the refusal goes with the verdict.
    """
    rec.pop('kickoff_conflict', None)
    if str(rec.get('kickoff_policy') or '') in SLOT_IMPOSSIBLE_OLD:
        rec.pop('kickoff_policy', None)
        rec.pop('kickoff_reason_ar', None)
    return rec


def stamp_key_ids_match(rows):
    """Write `key_ids_match` beside every `rejected_legacy_key` evidence already on a row, and say how many changed.

    2026-12-12 16:12 Cairo (owner): the rows written before the rule existed keep publishing a key that names
    another fixture, and nothing on the row says so. Measured on the served centre at 14:06:44Z: 8 rows carry
    `kickoff_evidence.source = rejected_legacy_key`, 7 name their own two competitor ids and 1 does not -
    `2026-12-14|18:00|ys:101745|ys:139526` (Al Ahly Egypt x Petrol Asyut) cites `ys:101605`, which is Al Ahly
    **Bahraini**. Preventing new ones does not clean the published ones: this stamps the difference on the row so
    a reader sees it without comparing ids by hand.
    """
    changed = 0
    for rec in rows or []:
        if not isinstance(rec, dict):
            continue
        ev = rec.get('kickoff_evidence')
        if not isinstance(ev, dict) or ev.get('source') != 'rejected_legacy_key' or not ev.get('key'):
            continue
        match = _key_names_this_fixture(ev.get('key'), rec)
        if ev.get('key_ids_match') is not match:
            ev['key_ids_match'] = match
            changed += 1
    return changed


def apply(rows, slots=None, pins=None, now=None):
    """Apply corrections, then the not-announced pins, then the slot table. Mutates rows; returns the counts."""
    slots = slots or {}
    pins = pins or {}
    now = now or dt.datetime.now(dt.timezone.utc)
    # A caller that already holds the moment as the ISO stamp every writer prints must not reach `now.strftime`
    # as a string: the pin branch below is the only place that needs a moment, and it is reached by a correction
    # that moves a kickoff - so the crash waited for the first row that moved instead of failing at import.
    if isinstance(now, str):
        now = _utc(now) or dt.datetime.now(dt.timezone.utc)
    counts = {'rows': 0, 'corrected': 0, 'corrected_from_rejected_key': 0, 'pinned_not_announced': 0,
              'impossible_slot': 0, 'unusual_slot': 0,
              'kept': 0, 'unchecked': 0, 'unmatched_pins': 0, 'date_moved_without_window': 0}

    # before anything moves a time: the evidence already on the row gets the flag that says whether its key names
    # this fixture, so the rows written before the rule are readable too
    counts['key_ids_match_stamped'] = stamp_key_ids_match(rows)
    matched = set()
    for pin in pins.get('corrections') or []:
        ko = _utc(pin.get('kickoff_utc'))
        if ko is None:
            counts['unmatched_pins'] += 1
            continue
        pin_date = str(pin.get('date') or '')[:10]
        if pin_date and ko.strftime('%Y-%m-%d') != pin_date and not pin.get('date_window'):
            # A correction that moves the date unmakes its own key: the row leaves `date` behind, so a pin matched
            # on `date` stops matching the row on the next build and the correction survives only because it was
            # already written into the file. Owner 2026-12-09 (parent, 02:32): every pin that moves a date records
            # both dates and carries a window covering exactly those two, so the pin keeps matching what it fixed.
            counts['date_moved_without_window'] += 1
        for rec in rows:
            if not _pin_matches(rec, pin):
                continue
            matched.add(id(pin))
            _previous = rec.get('kickoff_utc')
            rec['kickoff_utc'] = ko.strftime('%Y-%m-%dT%H:%M:%SZ')
            # A correction that moves a time keeps the minute it overruled and when it overruled it. Without that,
            # the served row states a time whose only witness is the pin file: nothing on the row says the value
            # moved, so a read that comes back stating the old minute cannot be seen to disagree with anything.
            if _previous and str(_previous) != rec['kickoff_utc']:
                rec['kickoff_previous_utc'] = str(_previous)
                rec['kickoff_changed_at'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
            else:
                rec.pop('kickoff_previous_utc', None)
                rec.pop('kickoff_changed_at', None)
            rec['date'] = ko.strftime('%Y-%m-%d')
            if 'kickoff_gmt' in rec:
                rec['kickoff_gmt'] = ko.strftime('%H:%M')
            rec['kickoff_time_unknown'] = False
            # Owner 2026-12-08 (parent, 07:38): 'corrected' says how the time was established, not whether one
            # exists, so it belongs to the agreement vocabulary. kickoff_state is cleared here: the row has a
            # time again, and a certainty word would be the wrong thing to leave behind.
            rec.pop('kickoff_state', None)
            rec['kickoff_source_agreement'] = 'corrected'
            rec['kickoff_source'] = (pin.get('evidence') or {}).get('source_url')
            # The evidence is copied, not aliased: the pin file is one object shared by every row it matched, and a
            # value written onto it here would follow the pin into the next build.
            _ev = dict(pin.get('evidence') or {})
            if _ev and not _ev.get('value_utc'):
                # The page's own sentence sets the value, never the kickoff we decided: a field filled from our own
                # answer would be the row citing itself. `value_from` keeps the sentence the value was read off.
                _val, _why = pin_reading_value(_ev)
                if _val:
                    _ev['value_utc'] = _val
                    _ev['value_from'] = str(_ev.get('says') or _ev.get('quote') or '')[:200]
                else:
                    _ev['value_unread'] = _why
            rec['kickoff_evidence'] = _ev
            rec['kickoff_reason_ar'] = pin.get('note_ar')
            rec.pop('kickoff_policy', None)
            # Owner 2026-12-09 (parent, 12:27): a correction whose own note says no page states the minute - the hour
            # was the record the row already carried, and the slot table only judged it - may not publish `pinned`,
            # which reads as a page having settled it. The pin says which record it recovered from; the label follows
            # the pin and the time does not move. record_source() keeps this word (its first branch).
            if str(pin.get('recovered_from') or (pin.get('evidence') or {}).get('recovered_from') or '') == 'canon':
                rec['kickoff_source_kind'] = KIND_CANON_FALLBACK
            _rekey(rec, rec['date'], ko.strftime('%H:%M'))
            counts['corrected'] += 1
    counts['unmatched_pins'] += len([p for p in pins.get('corrections') or [] if id(p) not in matched])

    for pin in pins.get('not_announced') or []:
        hit = False
        for rec in rows:
            if not _pin_matches(rec, pin):
                continue
            hit = True
            if _not_announced(rec, pin.get('reason_ar') or '', pin.get('evidence'), 'pinned',
                              pin.get('date_window')):
                counts['pinned_not_announced'] += 1
        if not hit:
            counts['unmatched_pins'] += 1

    counts['pin_date_disagrees'] = record_pin_date_disagreements(rows, pins)
    taken = {str(r.get('match_key') or '') for r in rows}
    for rec in rows:
        counts['rows'] += 1
        rec['kickoff_slot_state'] = SLOT_NO_TIME if not rec.get('kickoff_utc') else SLOT_UNCHECKED
        if rec.get('kickoff_state') == 'not_announced' and not rec.get('kickoff_utc'):
            _lost = _thaw_refused_slot(rec)
            if _lost is not None:
                rec['kickoff_utc'] = _lost.strftime('%Y-%m-%dT%H:%M:%SZ')
                _not_announced(rec, SLOT_UNUSUAL_REASON_AR % _lost.strftime('%H:%M'), None, SLOT_IMPOSSIBLE_WHY)
                _rekey(rec, str(rec.get('date') or '')[:10] or _lost.strftime('%Y-%m-%d'),
                       _lost.strftime('%H:%M'))
                rec['kickoff_slot_state'] = SLOT_UNUSUAL
                counts['unusual_slot'] += 1
                continue
        if rec.get('kickoff_source_agreement') == 'corrected' or rec.get('kickoff_state') == 'not_announced':
            # A row the table refused says so on every pass: kickoff_policy keeps the reason across builds, so the
            # verdict must survive a rebuild instead of decaying into "already decided" the second time round.
            if rec.get('kickoff_policy') in SLOT_IMPOSSIBLE_OLD or rec.get('kickoff_slot_state') in SLOT_IMPOSSIBLE_OLD:
                rec['kickoff_slot_state'] = SLOT_IMPOSSIBLE
            else:
                rec['kickoff_slot_state'] = SLOT_NOT_CHECKED_DECIDED
            continue
        # A time already played is a record, not a promise: the slot table governs what we tell him about a
        # fixture that has not happened yet, and it must never rewrite the past.
        if str(rec.get('status') or '') in ('finished', 'live', 'postponed') \
                or str(rec.get('match_state') or '') in ('finished', 'live', 'postponed'):
            rec['kickoff_slot_state'] = SLOT_NOT_CHECKED_PLAYED
            counts['unchecked'] += 1
            continue
        ko = _utc(rec.get('kickoff_utc'))
        rules = slots.get(str(rec.get('competition_ar') or rec.get('competition') or ''))
        if isinstance(rules, dict):
            rules = [rules]
        if ko is None and rules:
            # Owner 2026-12-09 (parent): a row with no time was skipped right here, so a time a source had already
            # given - and that the table accepts - was never adopted and the fixture stayed unreadable for good.
            if _adopt_accepted_candidate(rec, rules, None, taken):
                rec['kickoff_slot_state'] = SLOT_KEPT
                _drop_refusal(rec)
                counts['kept'] += 1
                counts['corrected_from_rejected_key'] = counts.get('corrected_from_rejected_key', 0) + 1
                continue
        if ko is None or not rules:
            # Owner 2026-12-08 (parent 08:13): "no table for this competition" is a fact about the competition, and
            # "a table exists but not for this date" is a fact about the row. Folding both into `unchecked` lets a
            # reader count the second as "nobody bothered" when the first can never be checked this way at all.
            if not rules:
                rec['kickoff_slot_state'] = SLOT_NO_TABLE
                counts['no_table'] = counts.get('no_table', 0) + 1
            else:
                rec['kickoff_slot_state'] = SLOT_NO_TIME if ko is None else SLOT_UNCHECKED
            counts['unchecked'] += 1
            continue
        # Only the rules built for this date and this day of the week judge this row.
        live = [r for r in rules
                if (not r.get('lo') or not r.get('hi') or r['lo'] <= ko <= r['hi'])
                and _rule_day_ok(r.get('days'), ko)]
        if not live:
            rec['kickoff_slot_state'] = SLOT_UNCHECKED   # no slot table covers this date or this day
            counts['unchecked'] += 1
            continue
        if any(ko.strftime('%H:%M') in r['utc'] for r in live):
            rec['kickoff_slot_state'] = SLOT_KEPT
            _drop_refusal(rec)
            counts['kept'] += 1
            continue
        if _adopt_accepted_candidate(rec, live, ko, taken):
            rec['kickoff_slot_state'] = SLOT_KEPT
            _drop_refusal(rec)
            counts['kept'] += 1
            counts['corrected_from_rejected_key'] = counts.get('corrected_from_rejected_key', 0) + 1
            continue
        _not_announced(
            rec,
            SLOT_UNUSUAL_REASON_AR % ko.strftime('%H:%M'),
            live[0].get('evidence'),
            SLOT_IMPOSSIBLE_WHY)
        rec['kickoff_slot_state'] = SLOT_UNUSUAL
        counts['unusual_slot'] += 1
    counts['correction_overruled_a_read'] = mark_correction_disagreement(rows)
    for rec in rows:
        if record_source(rec) == KIND_UNRECORDED:
            counts['unrecorded'] = counts.get('unrecorded', 0) + 1
    counts.setdefault('unrecorded', 0)
    counts.setdefault('no_table', 0)
    return counts


def patch_ops(before_rows, after_rows):
    """The ops apply_match_channels_patch.py already understands, one per row the policy changed.

    A correction and a not-announced row move the same way - the retired key names a time we will not publish - so
    both go out as a correction: retired_key -> new_key, with the kickoff fields the applier is allowed to write.
    The applier also moves match_center and match_stats onto the new key, which is why this is the only place a
    kickoff moves: one patch, three files, one key.
    """
    fields = ('date', 'kickoff_utc', 'kickoff_gmt', 'match_key', 'canon', 'key_basis', 'kickoff_source',
              'kickoff_sources', 'kickoff_source_count', 'kickoff_agreement', 'kickoff_state',
              'kickoff_source_agreement',
              'kickoff_conflict', 'kickoff_conflict_source', 'kickoff_time_unknown', 'kickoff_reason_ar',
              'kickoff_evidence', 'kickoff_source_time', 'kickoff_policy', 'kickoff_date_unknown',
              'kickoff_date_window', 'kickoff_slot_unusual')
    ops = []
    for old, new in zip(before_rows, after_rows):
        if old.get('match_key') == new.get('match_key') and old.get('kickoff_utc') == new.get('kickoff_utc'):
            continue
        row = {f: new[f] for f in fields if f in new}
        op = {'retired_key': old.get('match_key'), 'new_key': new.get('match_key'), 'row': row,
              'why': new.get('kickoff_reason_ar') or 'kickoff corrected from a page that states it'}
        if new.get('kickoff_state') == 'not_announced':
            op['clear'] = ['kickoff_utc', 'kickoff_gmt']
        ops.append(op)
    return ops


def main(argv=None):
    import argparse
    import copy
    import hashlib
    import sys as _sys
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--feed', default='match_channels.json')
    ap.add_argument('--write-patch', default=None, help='write the ops file the applier reads')
    ap.add_argument('--print-summary', action='store_true')
    a = ap.parse_args(argv)
    path = os.path.join(a.root, a.feed)
    feed = json.load(open(path, encoding='utf-8'))
    rows = feed.get('matches') or []
    before = copy.deepcopy(rows)
    counts = apply(rows, load_slots(os.path.join(a.root, 'data', 'kickoff_slots.json')),
                   load_pins(os.path.join(a.root, 'data', 'kickoff_pins.json')))
    ops = patch_ops(before, rows)
    counts['ops'] = len(ops)
    print(json.dumps(counts, ensure_ascii=False))
    if counts.get('unmatched_pins'):
        # A pin that found no row is a warning, never silence: a fixture that left its published window means the
        # organiser moved it, and that is exactly the change worth being told about.
        _sys.stderr.write('WARNING: %d kickoff pin(s) matched no row - a fixture may have moved out of its window\n'
                          % counts['unmatched_pins'])
    if counts.get('date_moved_without_window'):
        # The same silence in a different shape: a pin whose own correction moved the row's date can never match
        # that row again, so nothing checks it on the next build.
        _sys.stderr.write('WARNING: %d kickoff pin(s) move a date without a date_window - the pin cannot match the '
                          'row it corrected on the next build\n' % counts['date_moved_without_window'])
    for op in ops:
        print('  %-40s -> %-40s %s' % (op['retired_key'], op['new_key'],
                                       'no time published' if op.get('clear') else 'corrected'))
    if a.write_patch and ops:
        doc = {
            'schema': 1,
            'generated_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'target': 'match_channels',
            'channel_sha256': hashlib.sha256(open(path, 'rb').read()).hexdigest(),
            'rule': ('a kickoff the competition never plays, or one the organiser has not announced, is not '
                     'published: the row keeps its date, publishes no time, states why, and the key takes the '
                     'documented date|NA|home|away shape'),
            'summary': {'ops': len(ops)},
            'corrections': ops,
        }
        json.dump(doc, open(a.write_patch, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('patch written:', a.write_patch)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
