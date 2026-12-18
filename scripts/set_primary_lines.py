#!/usr/bin/env python3
"""Mark one satellite line per channel as the primary one, so the app's ordering has something to sort by.

Owner 2026-12-07 (parent): the app reads channels_frequencies.json, takes channels[] then satellites[], reads
frequency_tune_mhz with frequency_mhz as fallback, and puts the row whose primary_line is true first. The registry
carried no such flag, so the ordering was a no-op and a card printed whichever line the builder emitted first.

The rule, in the owner's words: satellite position first - 7.0W, then 7.3W, then 8.0W, then 26E, then anything
else - and inside one position the line with most sources, then the lowest frequency. It is an ordering flag and
nothing else: not one stored frequency, polarity or source list is touched, and the run refuses to write if any of
them would change.

The flag half is switched on with --flags and lands on its own, after the value corrections: a primary line is
only worth showing once the number on it is right.

A stored number is the value the publisher states (owner 2026-12-07, parent, dubaisports2 26.0E and 7.3W). Where the
broadcaster's own page gives an integer tune, that integer is the value and frequency_tune_kind is `stated`; a listing's
measurement of the same transponder (KingOfSat's 12131.2 V, 12417.7 H) is recorded as a measurement in frequency_note
and never replaces the value. The field exists because a receiver takes the stated integer, and the decimal is evidence
about the carrier, not a number to key in. The same paragraph is served in the registry's own `tuning_note`, so a reader
of the file sees it without reading this script.

Usage: set_primary_lines.py [--write] [--flags]
"""
import json
import os
import re
import sys
from freq_sources import measured_sources

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREQ = os.path.join(ROOT, 'channels_frequencies.json')

# 7 west is the default dish in Egypt, so it leads; the rest keep their distance order inside the two groups.
def position_rank(position):
    s = str(position or '').strip().upper().replace(' ', '')
    m = re.match(r'^(\d+(?:\.\d+)?)([EW])$', s)
    if not m:
        return (3, 0.0)
    deg, side = float(m.group(1)), m.group(2)
    if side == 'W' and 7.0 <= deg <= 8.0:
        return (0, deg)
    if side == 'E' and abs(deg - 26.0) < 0.01:
        return (1, deg)
    return (2, deg)


def order_key(line):
    return (position_rank(line.get('position')),
            -len(measured_sources(line)),
            float(line.get('frequency') or line.get('frequency_mhz') or 0))


# A line the registry has recorded but declared unfit to print: two carriers are named for the channel and neither
# is settled (contradicted_by_listing), or a listing puts the channel on a carrier no other listing carries
# (unconfirmed_alt_candidate). Owner 2026-12-07 (parent), beIN Sports 1 Turkey: a card that prints a number on the
# wrong carrier sends the viewer to a dead transponder, and a blank is the honest answer until the broadcaster or a
# third listing settles it. Such a line stays in the registry with its sources and its reason; it just does not
# reach a card, so it is not a candidate for the primary flag either.
NOT_PRINTED = ('contradicted_by_listing', 'unconfirmed_alt_candidate')


def not_printed(channel):
    return [s for s in channel.get('satellites') or [] if s.get('status') in NOT_PRINTED]


def publishable(channel):
    """The lines the layer publishes: any line that carries a source, whatever its verification stamp.

    The derive publishes a line on its sources, not on status - a single_source line reaches a card - so the flag
    has to choose among the same lines, or it would name a primary the card never shows. The one exception is a
    line whose status says it is unfit to print at all (NOT_PRINTED): the card never shows it, so it cannot be
    the primary. A channel whose every line is in that state carries no primary flag, and that is the point.
    """
    return [s for s in channel.get('satellites') or []
            if (s.get('sources') or []) and s.get('frequency') not in (None, '', 0)
            and s.get('status') not in NOT_PRINTED]


def stated_primaries(doc):
    """Channels whose current flag names a line the position rule would not pick.

    A stated primary is a decision, not a computation: the broadcaster's own page can name a transponder the
    source-count rule ranks second (beinsports5 on 26.0E 10810 H against four recorded sources on 7.3W). A tool
    that re-derived every flag would undo that silently, so it refuses to write while any such channel exists and
    prints the channel and the two lines instead. Overriding it is a human decision, made in the registry.
    """
    out = []
    for c in doc.get('channels') or []:
        live = publishable(c)
        if not live:
            continue
        rule = sorted(live, key=order_key)[0]
        current = [s for s in live if s.get('primary_line') is True]
        if len(current) != 1 or current[0] is not rule:
            out.append((c.get('channel_id'), current[0] if len(current) == 1 else None, rule))
    return out


def mark(channel):
    """Set primary_line on every line of the channel. Returns (primary, changed) where changed counts flags set."""
    lines = channel.get('satellites') or []
    live = publishable(channel)
    if not live:
        for s in lines:
            s.pop('primary_line', None)
        return None, 0
    primary = sorted(live, key=order_key)[0]
    changed = 0
    for s in lines:
        want = s is primary
        if s.get('primary_line') != want:
            changed += 1
        s['primary_line'] = want
    return primary, changed


def tune_value(line):
    """The number a viewer types into a receiver: the published integer tune where a line carries one, else the
    centre, which on every remaining line is a whole number (checked, 0 exceptions on 2026-12-07).

    It is written under the name the app reads, frequency_tune_mhz, so a card cannot fall back to a fractional
    centre and print a number nobody can key in. The derive's comment records why this cannot be computed by
    rounding: on 7 of the 21 published lines the integer is the neighbouring one.
    """
    tune = line.get('frequency_tune')
    if tune is not None:
        return tune
    f = line.get('frequency')
    if f is None:
        return None
    return int(f) if float(f) == int(float(f)) else None


def tune(channel):
    """Set frequency_tune_mhz and its kind on every line of the channel. Returns (lines with no value, values written)."""
    gaps = []
    added = 0
    for s in channel.get('satellites') or []:
        v = tune_value(s)
        if v is None:
            # Owner 2026-12-18 (parent 09:27 Cairo): «ملف مالوش طريقة يقول «مفيش رقم» غير السكوت = ملف بيكدب
            # بالسكوت.» 114 lines carried neither a value nor a reason, so a reader could not tell "no number" from
            # "the number was lost". The line says which it is now, and why.
            s.pop('frequency_tune_mhz', None)
            s['frequency_tune_kind'] = 'absent'
            s.setdefault('frequency_tune_absent_reason',
                         'no stated integer tune on this line and the centre is not a whole number: a receiver '
                         'cannot key in %r' % (s.get('frequency'),))
            gaps.append((channel.get('channel_id'), s.get('satellite'), s.get('frequency')))
        else:
            # a stated value is the value, a measurement is recorded as a measurement
            kind = 'stated' if s.get('frequency_tune') is not None else 'measured'
            if (s.get('frequency_tune_mhz'), s.get('frequency_tune_kind')) != (v, kind):
                added += 1
            s['frequency_tune_mhz'] = v
            s['frequency_tune_kind'] = kind
    return gaps, added


def values(doc):
    """Every stored number, keyed by channel and line, so a run can prove it changed none of them."""
    out = {}
    for c in doc.get('channels') or []:
        for i, s in enumerate(c.get('satellites') or []):
            out[(c.get('channel_id'), i)] = (s.get('satellite'), s.get('position'), s.get('frequency'),
                                             s.get('frequency_mhz'), s.get('polarity'), s.get('symbol_rate'),
                                             s.get('fec'), s.get('system'), s.get('encryption'),
                                             tuple(s.get('sources') or []), s.get('status'))
    return out


def main():
    write = '--write' in sys.argv
    flags = '--flags' in sys.argv
    doc = json.load(open(FREQ, encoding='utf-8'))
    if flags and write:
        stated = stated_primaries(doc)
        if stated:
            print('REFUSED: %d channel(s) carry a primary the position rule would not pick. A stated primary is a '
                  'decision and this tool does not undo one. Nothing written.' % len(stated))
            for cid, cur, rule in stated:
                print('  %-18s stated %s %s %s | rule would pick %s %s %s'
                      % (cid,
                         cur.get('position') if cur else None, cur.get('frequency') if cur else None,
                         cur.get('polarity') if cur else None,
                         rule.get('position'), rule.get('frequency'), rule.get('polarity')))
            return 1
    # Owner 2026-12-18 (parent 09:27 Cairo): the lane cannot run --flags, because --flags refuses while a channel
    # carries a primary a human stated - and it should. This mode answers the other half: a channel with publishable
    # lines and NO primary at all gets the rule's pick, and a channel that already has one is not touched. Measured
    # before it existed: 21 channels had lines on the screen and no line the card could print as the primary.
    flags_missing = '--flags-missing' in sys.argv
    before = values(doc)
    moved, changed, noprim, gaps, added = [], 0, [], [], 0
    filled = []
    for c in doc.get('channels') or []:
        g, a = tune(c)
        gaps += g
        added += a
        if flags_missing:
            live = publishable(c)
            if live and not any(s.get('primary_line') is True for s in live):
                pick = sorted(live, key=order_key)[0]
                pick['primary_line'] = True
                filled.append((c.get('channel_id'), pick.get('satellite'), pick.get('position'),
                               pick.get('frequency')))
                continue
        if not flags:
            continue
        primary, ch = mark(c)
        changed += ch
        if primary is None:
            continue
        first = (c.get('satellites') or [None])[0]
        if first is not None and first is not primary:
            moved.append((c.get('channel_id'), first, primary))
    after = values(doc)
    if before != after:
        bad = [k for k in before if before[k] != after.get(k)]
        print('REFUSED: this run would change a stored value on %d lines: %s' % (len(bad), bad[:5]))
        return 1
    for c in doc.get('channels') or []:
        if not flags:
            break
        n = sum(1 for s in c.get('satellites') or [] if s.get('primary_line') is True)
        if publishable(c) and n != 1:
            noprim.append((c.get('channel_id'), n))
    print('lines with no publishable tune value: %d %s | tune values written %d' % (len(gaps), gaps[:3], added))
    if flags_missing:
        print('channels given a primary because they had none: %d %s' % (len(filled), filled[:5]))
    print('channels %d | lines flagged %d | first row was not the primary: %d | channels with a wrong primary count: %d'
          % (len(doc.get('channels') or []), changed, len(moved), len(noprim)))
    for m in moved:
        print('  %-18s %s %s %s -> %s %s %s' % (m[0], m[1].get('satellite'), m[1].get('position'), m[1].get('frequency'),
                                                m[2].get('satellite'), m[2].get('position'), m[2].get('frequency')))
    if noprim:
        print('REFUSED: a channel does not carry exactly one primary: %s' % (noprim[:5],))
        return 1
    if write:
        # this tool wrote the file itself and moved `updated_at` alone, so a run left
        # `updated` and `built_from_sha` where the last real change put them - the same divergence the 2026-12-10
        # fix removed from the file, re-created by the first person to run the tool. A writer of a published file
        # goes through the one stamp writer: both names carry one instant, the marker moves only when the body
        # moves, and `built_from_sha` names the commit whose code wrote the bytes.
        import feed_stamp
        moved_body, stamp = feed_stamp.save_feed(FREQ, doc)
        print('%s (%s) version marker %s' % (FREQ, 'changed' if moved_body else 'unchanged', stamp))
    return 0


if __name__ == '__main__':
    sys.exit(main())
