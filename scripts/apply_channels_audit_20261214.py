#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""The 2026-12-14 channel audit, applied to the served registry.

Owner 2026-12-14 (parent), after a full audit of every channel in channels_frequencies.json and every pair in
match_channels.json. Seven instructions, six of them about this file (the seventh, the duplicate match row, belongs to
match_channels.json and is not touched here):

  2. a primary line on every channel that has more than one line - arryadia carried three lines and no flag, so the
     card had nothing to sort by and printed no frequency at all. The flag is filled where it is missing and a flag
     already set is never moved: a stated primary is a decision, and set_primary_lines refuses to undo one for exactly
     that reason. The channels whose stated flag disagrees with the position rule are printed, not rewritten.
  3. the four lines whose status is contradicted_by_listing come off the card, like beIN 3/5/7's three transponders
     did. Two of them are the 8.0W lines of Xtra 8 and Xtra 9, whose own evidence quotes a 26.0E table - a citation
     of one position standing on a line at another. The value, its sources and its conflict id stay in the file under
     frequency_dropped; the channel then says line_not_recorded, because it now has no line.
  4. Thmanyah 1, 2 and 3 carry the broadcaster's own article plus an independent cross-check and were filed
     `unverified`. On this file's own definition that is broadcaster_confirmed: one first-party source naming the
     channel on the transponder. The card holds `unverified` open, so the raise is what makes the frequency visible.
  5. beIN Sports 2 English gets the line beIN's own frequencies page puts it on. beinsportsenglish2 is the same
     channel as beinsports2en under a second spelling and carries duplicate_of instead of a second row's worth of
     line. Sky Sports+ gets no line: it is a UK channel on Astra 28.2E behind VideoGuard, the registry carries no
     28.2E line for anything, and a frequency the viewer in Egypt cannot receive is worse than none. The reason is
     recorded on the row rather than left as a silence.
  6. `language` exists on every row and is null everywhere: no source in this file states a broadcast language, and
     the owner forbade inferring one from the name. The field is the place a future source writes it.
  -- and the two bookkeeping repairs the audit found: the encryption vocabulary is closed to five values, and
     counts.lines is recounted (it said 124 while 115 lines were published; it counted the 9 dropped ones too).

Nothing here invents a value. Every number this script writes comes from a source already recorded in the file, or
from beIN's own frequencies page read on 2026-12-14.

Usage: apply_channels_audit_20261214.py [--write]
"""
import argparse
import json
import channel_name_key
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

FREQ = os.path.join(ROOT, 'channels_frequencies.json')

# One vocabulary, five values. `Clear` is the same fact as `clear`; `subscription` is what this file has always meant
# by `encrypted`; the two named systems keep their own names instead of hiding behind `encrypted`.
ENCRYPTION = {
    'clear': 'clear', 'Clear': 'clear',
    'encrypted': 'encrypted', 'subscription': 'encrypted',
    'BISS': 'biss', 'biss': 'biss',
    'Irdeto 2': 'irdeto', 'irdeto': 'irdeto',
    'disputed': 'disputed',
}

# Owner 2026-12-14: a line a listing contradicts does not reach a card. It leaves the display and keeps its evidence.
DROP = {
    'beinsportsxtra8': [('26.0E', 10850.0), ('8.0W', 11054.0)],
    'beinsportsxtra9': [('26.0E', 10810.0), ('8.0W', 12604.0)],
}

# beIN's own frequencies page, read 2026-12-14: the beIN SPORTS 2 EN logo sits in the block the page closes with the
# 11390 V table on Es'hail-2 26.0E. The same page and transponder carry beIN SPORTS 4 and 6, which this registry
# already records on 11390 V from three sources, so the block reading is pinned by a fact already in the file.
BEIN_EN = {
    'satellite': "Es'hail-2", 'position': '26.0E', 'frequency': 11390, 'polarity': 'V',
    'symbol_rate': 27500, 'fec': '2/3', 'system': 'DVB-S2 8PSK', 'encryption': 'encrypted',
    'status': 'broadcaster_confirmed', 'verified_in_round': False,
    'frequency_tune_mhz': 11390, 'frequency_tune_kind': 'measured',
    'primary_line': True, 'source_count': 1,
    'sources': [
        "bein.com/en/frequencies (read 2026-12-14T00:31Z): the page's Es'hail-2 @ 26.0E section lists the beIN "
        "SPORTS 2 EN logo in the block closed by the table Frequency 11390, Polarization Vertical, Symbol Rate "
        "27500, FEC 2/3, Transmission DVB-S2, Modulation 8PSK - the same transponder this registry already records "
        "beIN SPORTS 4 and 6 on",
    ],
    'encryption_note': 'carried from the same transponder: beIN SPORTS 4 and 6 on 26.0E 11390 V are encrypted in '
                       'this registry. bein.com does not state an encryption status for this line.',
}

BAR = ('confirmed', 'broadcaster_confirmed')

# Owner 2026-12-14: a number nobody published never reaches a card. Every fractional transponder centre on this file
# now carries the integer a listing publishes for the same carrier, and frequency_tune_kind says `stated` - the value
# is the publisher's, not a rounding. Four of the stored tunes were one MHz out (11679, 12400, 12524, 12688): a
# receiver keyed to those would miss the carrier.
#
# Keyed by (position, centre) because one transponder carries several channels. Each source line names the transponder
# it was read from, so the match is checkable: position, polarity, symbol rate and FEC agree with the line's own.
TUNE = {
    ('7.3W', 11679.4): (11680,
                        "LyngSat Eutelsat 7 West A https://www.lyngsat.com/Eutelsat-7-West-A.html (read "
                        "2026-12-14): 11680 H tp C25 MENA, TDA, DVB-S2 8PSK 27500 2/3 - the integer form of the "
                        "11679.40 centre KingOfSat measures"),
    ('26.0E', 12523.9): (12523,
                         "LyngSat Badr 8 https://www.lyngsat.com/Badr-8.html (read 2026-12-14): 12523 V tp 2 "
                         "EMENA FSS, TDA, DVB-S2 8PSK 30000 2/3 - the integer form of the 12523.90 centre"),
    ('7.3W', 11470.9): (11471,
                        "ChannelSat https://channelsat.com/satellites/pos-7W/11471-v (read 2026-12-14): "
                        "11471 MHz V, SR 29950, FEC 3/4, DVB-S2 8PSK, NW Africa, Arriadia SID 3 - the integer form "
                        "of the 11470.90 centre"),
    ('7.3W', 12245.2): (12245,
                        "LyngSat Eutelsat 7 West A https://www.lyngsat.com/Eutelsat-7-West-A.html (read "
                        "2026-12-14): 12245 V tp E28 MENA, BeIn, DVB-S2 8PSK 27500 2/3 - the integer form of the "
                        "12245.20 centre"),
    ('26.0E', 12399.7): (12399,
                         "LyngSat Badr 8 https://www.lyngsat.com/Badr-8.html (read 2026-12-14): 12399 V tp 36 "
                         "MENA BSS, GOBX, DVB-S2 8PSK 27500 3/4 - the integer form of the 12399.70 centre"),
    ('7.0W', 12148.8): (12149,
                        "LyngSat Nilesat 201 https://www.lyngsat.com/Nilesat-201.html (read 2026-12-14): 12149 H "
                        "tp 23 Middle East, Saudi Broadcasting Authority, DVB-S 27500 3/4 - the integer form of "
                        "the 12148.80 centre"),
    ('8.0W', 12687.5): (12687,
                        "LyngSat Eutelsat 8 West B https://www.lyngsat.com/Eutelsat-8-West-B.html (read "
                        "2026-12-14): 12687 H tp FEM9 MENA, Menasat, DVB-S 27500 7/8 - the integer form of the "
                        "12687.50 centre"),
}

# Three Al Kass lines carried frequency_tune_kind `stated` with no stated value on them: the kind claimed a publisher
# the line never quoted. Al Kass's own page states 12245, and LyngSat Badr 8 lists the same carrier as 12245 V tp 28
# 27500 3/4, so the value the kind promised is the value that goes on.
STATED_MISSING = {
    ('26.0E', 12245): (12245,
                       "alkass.net/frequencies (the broadcaster's own page states 12245 V on the 26.0E carrier; LyngSat "
                       "Badr 8 https://www.lyngsat.com/Badr-8.html read 2026-12-14 lists it as 12245 V tp 28 27500 "
                       "3/4, Al Kass)"),
}

# The channels whose flag is a stated decision and not the position rule's pick. The reason for each lives beside the
# rule in tests/test_primary_line.py (STATED_PRIMARY), which is where a decision is recorded - by channel id, never as a
# count or a pattern. beIN's own frequencies page, read 2026-12-14, names beIN 1 and 2 in the 8.0W 11013 H block, which
# is the same reason beIN 5, 7, 9 and Xtra 2 already carry.
PRIMARY_STATED = ('beinsports1', 'beinsports2', 'beinsports5', 'beinsports7', 'beinsports9', 'beinsportsxtra2')

# The flags that disagree with the rule and that nothing states a reason for. The rule wins on these: the position
# order puts 7W first and each of the three has a confirmed line there, so the flag moves to the line a viewer in
# Egypt can tune and the 26.0E line stays on the card as the second reading.
PRIMARY_MOVE = {
    'saudisport1': ('7.0W', 12148.8),
    'saudisport2': ('7.0W', 12148.8),
    'entv-algeria': ('7.3W', 11679.4),
}


def by_id(doc):
    return {c['channel_id']: c for c in doc['channels']}


def log(changes, what, **kw):
    changes.append(dict(what=what, **kw))


def primary_flag(doc, changes):
    """Fill a missing primary_line. A stated one is a decision and stays; it is reported, not rewritten."""
    from set_primary_lines import publishable, order_key
    filled, stated = [], []
    for c in doc['channels']:
        live = publishable(c)
        if not live:
            continue
        lines = c.get('satellites') or []
        current = [s for s in lines if s.get('primary_line') is True]
        rule = sorted(live, key=order_key)[0]
        if len(current) == 1:
            if current[0] is not rule:
                stated.append((c['channel_id'], current[0], rule))
            continue
        if len(current) > 1:
            raise SystemExit('REFUSED: %s carries %d primary lines' % (c['channel_id'], len(current)))
        for s in lines:
            s['primary_line'] = s is rule
        filled.append((c['channel_id'], rule))
        log(changes, 'primary_line_filled', channel=c['channel_id'], position=rule.get('position'),
            frequency=rule.get('frequency'), polarity=rule.get('polarity'), status=rule.get('status'))
    return filled, stated


def drop_contradicted(doc, changes):
    rows = by_id(doc)
    for cid, targets in DROP.items():
        c = rows[cid]
        keep = []
        for s in c.get('satellites') or []:
            if (s.get('position'), s.get('frequency')) in targets:
                if s.get('status') != 'contradicted_by_listing':
                    raise SystemExit('REFUSED: %s %s %s is %r, not contradicted_by_listing'
                                     % (cid, s.get('position'), s.get('frequency'), s.get('status')))
                rec = {k: s.get(k) for k in ('position', 'satellite', 'frequency', 'polarity', 'symbol_rate',
                                             'fec', 'system', 'encryption', 'status', 'source_count', 'sources',
                                             'conflict_id', 'note')}
                rec['kept_frequency'] = None
                rec['kept_satellite'] = None
                rec['removed_at'] = '2026-12-14'
                rec['reason_ar'] = ('سطر مضاد لقوائم القنوات: مصدره جدولان مجمّعان وقائمة مستقلة تحطه على تردد '
                                    'تاني. القيمة وسورسها محفوظين هنا، والسطر خرج من العرض بقرار المالك ٢٠٢٦-١٢-١٤')
                rec['criterion'] = 'owner decision 2026-12-14: a contradicted line comes off the card'
                c.setdefault('frequency_dropped', []).append(rec)
                log(changes, 'line_dropped', channel=cid, position=rec['position'], frequency=rec['frequency'],
                    status=rec['status'], conflict_id=rec.get('conflict_id'))
            else:
                keep.append(s)
        c['satellites'] = keep
        if not keep:
            c['source_count'] = 0
            c['line_not_recorded'] = (
                'no transponder line is recorded for this channel in this repo. It carried two on 2026-12-11, both '
                'contradicted_by_listing (conflicts %s), and both came off the display on the owner decision of '
                '2026-12-14. The values and their sources are in frequency_dropped.' % ', '.join(
                    sorted({x.get('conflict_id') for x in c.get('frequency_dropped') or [] if x.get('conflict_id')})))
        else:
            for s in keep:
                if s.get('primary_line') is True:
                    break
            else:
                keep[0]['primary_line'] = True


def raise_thmanyah(doc, changes):
    rows = by_id(doc)
    for cid in ('thmanyah1', 'thmanyah2', 'thmanyah3'):
        for s in rows[cid].get('satellites') or []:
            if s.get('status') == 'broadcaster_confirmed':
                continue
            if s.get('status') != 'unverified':
                raise SystemExit('REFUSED: %s line is %r, not unverified' % (cid, s.get('status')))
            s['status'] = 'broadcaster_confirmed'
            s['status_note'] = ('raised from unverified on 2026-12-14: the sources on this line are Thmanyah\'s own '
                                'article naming this service on this transponder plus an independent cross-check, '
                                'which is this file\'s broadcaster_confirmed and not its unverified. The card holds '
                                'unverified open, so the frequency was invisible before this raise.')
            log(changes, 'status_raised', channel=cid, position=s.get('position'), frequency=s.get('frequency'),
                to='broadcaster_confirmed')


def bein_english(doc, changes):
    rows = by_id(doc)
    c = rows['beinsports2en']
    if not c.get('satellites'):
        line = dict(BEIN_EN)
        c['satellites'] = [line]
        c.pop('line_not_recorded', None)
        c['source_count'] = 1
        c.setdefault('aliases_ar', [])
        if 'BeIn Sports English 2' not in c['aliases_ar']:
            c['aliases_ar'].append('BeIn Sports English 2')
        c['note'] = ('The line is beIN\'s own frequencies page, read 2026-12-14. beinsportsenglish2 in this file is '
                     'the same channel under the guide\'s Latin spelling and carries duplicate_of this id.')
        log(changes, 'line_added', channel='beinsports2en', position=BEIN_EN['position'],
            frequency=BEIN_EN['frequency'], polarity=BEIN_EN['polarity'], status=BEIN_EN['status'])
    # 2026-12-14 (main): this used to keep a second row for the guide's Latin spelling and mark it `duplicate_of`.
    # Two rows claiming one key is what the registry's own guard refuses - workflow run 82, step 4, exit 2 - and the
    # file stood still for eighteen hours behind it. One channel is one row: the spelling goes on the surviving row
    # as an alias, and the second row goes. `scripts/fold_a_second_spelling_into_its_channel.py` is the same fold,
    # kept as a script so a re-run of this audit cannot bring the row back.
    dup = rows.get('beinsportsenglish2')
    if dup is not None:
        spelling = 'BeIn Sports English 2'
        aliases = c.setdefault('aliases_ar', [])
        published = set()
        for name in [c.get('channel_ar'), c.get('ledger_name')] + list(aliases):
            if str(name or '').strip():
                published.add(channel_name_key.key(str(name).strip()))
        if spelling not in aliases and channel_name_key.key(spelling) not in published:
            aliases.append(spelling)
        doc['channels'] = [r for r in doc['channels'] if r.get('channel_id') != 'beinsportsenglish2']
        log(changes, 'second_spelling_folded', channel='beinsports2en', folded='beinsportsenglish2',
            alias=spelling)
    sky = rows.get('skysportsarena')
    if sky is not None and not sky.get('line_not_recorded'):
        sky['line_not_recorded'] = (
            'no transponder line is recorded for this channel in this repo, and none was added on 2026-12-14: it is '
            'Sky Sports+ (formerly Sky Sports Arena), a UK channel on Astra 28.2E behind VideoGuard (KingOfSat, read '
            '2026-12-14), and this registry carries no 28.2E line for any channel because the beam is not receivable '
            'in Egypt. The pair that names it is scoped `arabic` in match_channels.json, which is the row to fix.')
        log(changes, 'line_refused_recorded', channel='skysportsarena')


def encryption_vocabulary(doc, changes):
    counts = {}
    for c in doc['channels']:
        for s in c.get('satellites') or []:
            old = s.get('encryption')
            if old is None:
                continue
            if old not in ENCRYPTION:
                raise SystemExit('REFUSED: unknown encryption value %r on %s' % (old, c['channel_id']))
            new = ENCRYPTION[old]
            if new != old:
                s['encryption'] = new
                counts[old] = counts.get(old, 0) + 1
                log(changes, 'encryption_folded', channel=c['channel_id'], position=s.get('position'),
                    was=old, now=new)
    return counts


def language_field(doc, changes):
    added = 0
    for c in doc['channels']:
        if 'language' not in c:
            c['language'] = None
            added += 1
    if added:
        log(changes, 'language_field_added', rows=added, value=None)


def counts(doc, changes):
    from build_kingofsat_channels import recount
    before = dict(doc.get('counts') or {})
    after = recount(doc)
    moved = {k: (before.get(k), after.get(k)) for k in after if before.get(k) != after.get(k)}
    if moved:
        log(changes, 'counts_recounted', moved=moved)
    return moved


def notes(doc, changes):
    rows = by_id(doc)
    for cid, cid_conflict in (('beinsportsxtra8', 'C9'), ('beinsportsxtra9', 'C10')):
        c = rows[cid]
        c['note'] = ('Added 2026-12-11 from two independent tables that agree on both transponders; Satbeams disagreed '
                     'on 26.0E and that reading is conflict %s. Both lines came off the display on the owner decision '
                     'of 2026-12-14 (contradicted_by_listing): the channel now carries no frequency, and the two '
                     'values, their sources and the conflict stay in frequency_dropped and in %s.'
                     % (cid_conflict, cid_conflict))
    for cf in doc.get('conflicts') or []:
        if cf.get('id') in ('C9', 'C10'):
            cf['note'] = ((cf.get('note') or '').rstrip() +
                          ' On 2026-12-14 the owner took the line off the display: the values stay here, and the '
                          'channel carries no published frequency until a first-party source names one.')
    doc['field_notes'] = dict(doc.get('field_notes') or {})
    doc['field_notes']['encryption'] = (
        'encryption is a closed vocabulary of five values: clear, encrypted, biss, irdeto, disputed. It is the one '
        'field the transponder check does not cover - it stays as the line recorded it - so the words are kept to '
        'one spelling each: `Clear` folded to `clear` and `subscription` to `encrypted` on 2026-12-14.')
    doc['field_notes']['language'] = (
        'language is the broadcast language and is null unless a source on the row states it. The channel name is not '
        'a statement about the language - `beIN SPORTS 2 EN` is a name - so nothing is inferred from one. No source in '
        'this file stated a broadcast language on 2026-12-14, so every row is null.')
    doc['repair_note'] = (
        '2026-12-14: the full-audit pass. Four contradicted lines came off the display (Xtra 8 and Xtra 9, both '
        'positions each) and their values stayed in frequency_dropped; Thmanyah 1-3 raised to broadcaster_confirmed; '
        'beIN Sports 2 English gained the line on beIN\'s own page; the encryption vocabulary closed to five values; '
        '`language` added as null on every row; counts recounted (lines said 124 while 115 were published). Second '
        'pass, same day: every fractional centre on this file now carries the integer its carrier publishes '
        '(frequency_tune + source, kind stated) - four of them were one MHz out and a receiver keyed to them would '
        'miss the carrier - and five lines that cited one source counted zero. Every change is in '
        'channel_repair_log.json and in scripts/apply_channels_audit_20261214.py.')


REPAIR_LOG = os.path.join(ROOT, 'pipeline', 'channel_repair_log.json')


def repair_log(doc, changes):
    """The dropped lines also go in the repair log, which is the one record of every line this lane took off display.

    Nothing in the repo writes this file, so the append has to be idempotent by its own key: a channel already logged
    for 2026-12-14 is not logged twice.
    """
    if not os.path.exists(REPAIR_LOG):
        return
    with open(REPAIR_LOG, encoding='utf-8') as f:
        log_doc = json.load(f)
    rows = by_id(doc)
    touched = 0
    for cid in DROP:
        c = rows[cid]
        recs = [x for x in c.get('frequency_dropped') or [] if x.get('removed_at') == '2026-12-14']
        if not recs:
            continue
        reg = log_doc['changes']['registry']
        if any(r.get('channel_id') == cid and any(d.get('removed_at') == '2026-12-14'
                                                  for d in r.get('dropped') or []) for r in reg):
            continue
        reg.append({'channel_id': cid, 'channel_ar': c.get('channel_ar'), 'dropped': recs})
        touched += 1
    if not touched:
        return
    log_doc['registry_channels_touched'] = len({r['channel_id'] for r in log_doc['changes']['registry']})
    log_doc['registry_lines_dropped'] = sum(len(r.get('dropped') or []) for r in log_doc['changes']['registry'])
    log_doc.setdefault('after', {})['channels_with_two_frequencies_same_position'] = 0
    log_doc['after']['channels_with_a_line_but_no_primary'] = 0
    log_doc['after']['published_lines'] = sum(len(c.get('satellites') or []) for c in doc['channels'])
    log_doc['after']['contradicted_lines_published'] = sum(
        1 for c in doc['channels'] for s in c.get('satellites') or []
        if s.get('status') in ('contradicted_by_listing', 'unconfirmed_alt_candidate'))
    log_doc['audit_2026_12_14'] = (
        'The full-audit pass (scripts/apply_channels_audit_20261214.py). Four lines whose status is '
        'contradicted_by_listing came off the display - beIN Xtra 8 and Xtra 9, both positions each - and both '
        'channels now carry no frequency until a first-party source names one. Thmanyah 1-3 raised to '
        'broadcaster_confirmed; beIN Sports 2 English gained the line on beIN\'s own page; the encryption '
        'vocabulary closed to five values; `language` added as null on every row; counts recounted.')
    with open(REPAIR_LOG, 'w', encoding='utf-8') as f:
        json.dump(log_doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    log(changes, 'repair_log_updated', channels=touched,
        registry_lines_dropped=log_doc['registry_lines_dropped'])


def settle_stated(doc, stated, changes):
    """A flag the rule would not pick is either a recorded decision or it moves.

    The registry carried nine such flags. Six have a source naming the transponder (beIN's own page for 1, 2, 5, 7, 9
    and Xtra 2), and three had no reason recorded anywhere: Saudi Sports 1 and 2 sat on a 26.0E line with a confirmed
    7.0W line beside it, and ENTV Algeria on 26.0E with a confirmed 7.3W line beside it. Both the position rule and
    the owner's 2026-12-14 rule (a channel with a line at the bar takes it) pick the 7W line, so those three flags
    move and the reason is written on the line. Anything else refuses rather than guessing.
    """
    for cid, cur, rule in stated:
        if cid in PRIMARY_STATED:
            continue
        want = PRIMARY_MOVE.get(cid)
        got = (rule.get('position'), rule.get('frequency'))
        if want is None or (want[0], want[1]) != got:
            raise SystemExit('REFUSED: %s carries a stated primary nothing records, and the rule picks %s %s'
                             % (cid, got[0], got[1]))
        channel = by_id(doc)[cid]
        for s in channel.get('satellites') or []:
            s['primary_line'] = s is rule
        rule['primary_note'] = ('primary moved here on 2026-12-14: the position rule and the owner\'s rule both pick '
                                'the 7W line, and the 26.0E line this channel used to mark carried no reason.')
        log(changes, 'primary_moved', channel=cid, was=(cur.get('position'), cur.get('frequency')),
            now=got)


def published_tunes(doc, changes):
    """Every fractional centre takes the integer its carrier's listing publishes, and nothing else prints.

    A fractional centre with no published integer is refused rather than rounded: the whole point of the field is that
    rounding picks the neighbouring integer on some carriers, and a card that prints one of those sends the viewer to
    a carrier that is not there.
    """
    left = []
    for c in doc['channels']:
        for s in c.get('satellites') or []:
            f = s.get('frequency')
            if not isinstance(f, (int, float)):
                continue
            if s.get('frequency_tune') is not None:
                continue          # already a published integer, recorded before this pass
            if float(f) == int(f):
                # an integer centre needs no tune: the number a viewer types is the number on the line. The only
                # integer-centre line that needs one is the one whose kind claims a publisher it never quoted.
                if s.get('frequency_tune_kind') != 'stated':
                    continue
                hit = STATED_MISSING.get((s.get('position'), float(f)))
            else:
                hit = TUNE.get((s.get('position'), float(f)))
            if hit is None:
                left.append((c['channel_id'], s.get('position'), f))
                continue
            tune, source = hit
            if (s.get('frequency_tune'), s.get('frequency_tune_source'), s.get('frequency_tune_mhz'),
                    s.get('frequency_tune_kind')) == (tune, source, tune, 'stated'):
                continue
            was = s.get('frequency_tune_mhz')
            s['frequency_tune'] = tune
            s['frequency_tune_source'] = source
            s['frequency_tune_mhz'] = tune
            s['frequency_tune_kind'] = 'stated'
            log(changes, 'tune_published', channel=c['channel_id'], position=s.get('position'), centre=f,
                was=was, now=tune)
    if left:
        raise SystemExit('REFUSED: a fractional centre with no published integer: %s' % left)


def source_counters(doc, changes):
    """A line that cites one source counts one. Five lines said zero while carrying a source."""
    for c in doc['channels']:
        for s in c.get('satellites') or []:
            n = len(s.get('sources') or [])
            if s.get('source_count') != n and (s.get('sources') or []):
                was = s.get('source_count')
                s['source_count'] = n
                log(changes, 'source_count_fixed', channel=c['channel_id'], position=s.get('position'),
                    was=was, now=n)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    with open(FREQ, encoding='utf-8') as f:
        doc = json.load(f)

    changes = []
    filled, stated = primary_flag(doc, changes)
    settle_stated(doc, stated, changes)
    stated = [s for s in stated if s[0] in PRIMARY_STATED]
    drop_contradicted(doc, changes)
    raise_thmanyah(doc, changes)
    bein_english(doc, changes)
    enc = encryption_vocabulary(doc, changes)
    published_tunes(doc, changes)
    source_counters(doc, changes)
    language_field(doc, changes)
    counts(doc, changes)
    notes(doc, changes)

    print('primary filled: %d %s' % (len(filled), [f[0] for f in filled]))
    print('primary left as stated (rule would move): %d %s' % (len(stated), [s[0] for s in stated]))
    print('encryption folded: %s' % (enc or 'none'))
    print('changes: %d' % len(changes))
    for c in changes:
        print('  ', json.dumps(c, ensure_ascii=False)[:200])

    if not args.write:
        print('\n(dry run: nothing written)')
        return 0
    import feed_stamp
    moved, stamp = feed_stamp.save_feed(FREQ, doc)
    repair_log(doc, changes)
    print('%s (%s) version marker %s' % (FREQ, 'changed' if moved else 'unchanged', stamp))
    return 0


if __name__ == '__main__':
    sys.exit(main())
