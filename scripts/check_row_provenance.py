#!/usr/bin/env python3
"""Every published row has to say where it came from, who wrote it, and why it changed.

Pipeline parent 2026-12-10 (0217): a row that cannot answer those three questions is a row nobody can check. The
defects this guard is built from are all the same shape - a record that was written and then left untrue:

  * 47 rows in match_channels.json name their OWN match_key as a retired key (26 in rejected_legacy_keys, 21 in
    legacy_keys, 3 in rekeyed_from): a row saying its live key is dead while it sits on it.
  * 13 rows publish a time that no source on the row agrees with, and carry no record of the change, so a reader
    cannot tell which of the two values is current. 11 of them say `restored_from_source`, which is a claim that a
    source held this time and the row cannot show which.
  * 9 rows carry `kickoff_corrected_from: null` - a record field present with no value in it, which reads as a
    recorded correction and is not one.
  * 86 rows carried `kickoff_sources` in a shape its readers skip: 59 as a map of source name -> the time that
    source stated, 3 as a list of names, 24 as the {url, read_at_utc, value_utc} reads every reader expects.
  * 24 rows hold a read that states a time and names no zone, so the instant cannot be traced back to the clock it
    was converted from. The zone is not recoverable; the row records the doubt instead of publishing a belief.

None of these is a number nobody can act on: each one is a row, and the guard names the row.

The number is a file, and it is the same shape as scripts/match_satellite_baseline.json: the rows that are already
wrong are named in scripts/row_provenance_baseline.json with the reason they are still wrong, and nothing else is
accepted. Three things make that file the only way past this guard:

  * a failure that is not named in the baseline fails the build, and so does a row that stops failing while the
    baseline still names it - a fix may not land in one commit and lower the number in a later one;
  * there is no flag, environment variable or argument that turns any rule off;
  * the writer count is a floor: `rows - writer_uncovered_ceiling` rows must carry a writer record, and the guard
    prints both numbers. A build that lost writer records cannot pass by staying under a total.

Usage: check_row_provenance.py [--root DIR]
Exit: 0 every row accounts for itself, 1 something does not (or the baseline is stale), 2 the files cannot be read.
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
BASELINE = os.path.join(HERE, 'row_provenance_baseline.json')

CHANNELS = 'match_channels.json'
CENTER = 'match_center.json'


def text(v):
    return str(v or '').strip()


def iso(v):
    """A recorded moment: 2026-12-10T17:45:00Z, never a dict, never a list, never an empty string."""
    return isinstance(v, str) and len(v) == 20 and v.endswith('Z')


def key_of(entry):
    return entry.get('key') if isinstance(entry, dict) else entry


def names_its_own_key(row):
    """Every field that records a key the row has left, checked against the key it carries now."""
    mk = text(row.get('match_key'))
    if not mk:
        return 'no match_key'
    for field in ('rejected_legacy_keys', 'legacy_keys'):
        if any(key_of(j) == mk for j in (row.get(field) or [])):
            return '%s names the row\'s own live key %s' % (field, mk)
    for field in ('rekeyed_from', 'previous_match_key'):
        if text(row.get(field)) == mk:
            return '%s names the row\'s own live key %s' % (field, mk)
    return None


def record_has_a_value(row):
    """A record field that is present carries a value. `null` is not a record of anything."""
    if 'kickoff_corrected_from' in row and not iso(row.get('kickoff_corrected_from')):
        return 'kickoff_corrected_from is present and holds %r' % (row.get('kickoff_corrected_from'),)
    return None


def record_travels_together(row):
    """A correction record is one record: the value it left, the page that states the new one, and the note.

    A note or a source on its own describes a change whose value is not on the row, and nine rows carried exactly
    that - `kickoff_corrected_from: null` beside a note saying the key was generated from a corrected time.
    """
    if not (text(row.get('kickoff_corrected_note')) or text(row.get('kickoff_corrected_source'))):
        return None
    if iso(row.get('kickoff_corrected_from')):
        return None
    return 'a correction note or source with no kickoff_corrected_from to describe'


def source_entry_is_a_record(row):
    """kickoff_sources is the row's own list of the reads behind its time: each entry is one of those reads.

    2026-12-10: of 86 rows carrying this field, 24 held a list of reads, 59 held a MAP of source name -> the time
    that source stated, and 3 held a list of names. Every reader in scripts/ walks the field expecting a list and
    skips anything that is not a dict, so the 59 maps were invisible to all of them: a row could carry two stated
    times and no script could see either. The map moves to kickoff_source_times and the names to
    kickoff_source_names, so this field holds the reads and one meaning.
    """
    srcs = row.get('kickoff_sources')
    if isinstance(srcs, dict):
        return ('kickoff_sources is a map of %s -> time: the field holds the reads, and a map of who said what '
                'belongs in kickoff_source_times' % '/'.join(sorted(srcs)[:3]))
    for s in srcs or []:
        if not isinstance(s, dict):
            return ('kickoff_sources carries a bare str (%r), a source name: names belong in '
                    'kickoff_source_names, and this field holds the reads' % (s,))
        missing = [f for f in ('url', 'read_at_utc', 'value_utc') if not text(s.get(f))]
        if missing:
            return 'a kickoff_sources entry names no %s' % '/'.join(missing)
        if not iso(s.get('value_utc')) or not iso(s.get('read_at_utc')):
            return 'a kickoff_sources entry has a value or read time that is not a moment'
    return None


def read_names_its_zone(row):
    """A read that produced an instant says which zone it converted in and what clock the page printed.

    Pipeline parent 2026-12-10 (0226): twelve entries came from one read at 2026-12-09T05:06:09Z, every one exactly
    two hours from the row it sat on, and no reader could say which side was wrong, because the record kept the
    converted value and threw away the zone and the printed clock. A value without its zone is a number with no
    origin: it cannot be reviewed, only believed. ys_day_fixtures.fixture_source has carried both since 2026-12-08;
    this rule is the same demand on every writer.
    """
    # Pipeline parent 2026-12-11: the standard, decided against this rule's first reading. A row complies when it
    # can be traced, and ALSO when it says it cannot: `state: unrecorded` with a non-empty `why` is this guard
    # succeeding, because it is the system admitting it does not know and recording why. A read that carries its own
    # `zone_absent_reason` is the same admission one layer down, and it is the only one the channels file has - that
    # file carries no evidence block at all. Refusing an honest "I cannot trace this" pushes the next person toward
    # inventing a zone, and an invented zone is worse than an admitted gap because it looks like provenance.
    ev = row.get('kickoff_evidence')
    admitted = isinstance(ev, dict) and str(ev.get('state') or '').strip() == 'unrecorded' \
        and bool(text(ev.get('why')))
    for s in row.get('kickoff_sources') or []:
        if not isinstance(s, dict) or str(s.get('kind') or '') != 'listing_read':
            continue
        if 'clock_zone' in s:
            return ('a source still carries `clock_zone`: that name claimed the venue zone and held the zone the page '
                    'printed its clocks in, so it is gone. The field is source_display_zone with '
                    'source_display_zone_kind, and a reader still reading clock_zone takes a reader locale for the venue')
        if admitted or text(s.get('zone_absent_reason')):
            continue
        missing = [f for f in ('source_display_zone', 'raw_clock') if not text(s.get(f))]
        if missing:
            return ('a listing read states %s and names no %s: the value cannot be traced back to the clock it was '
                    'converted from' % (s.get('value_utc'), '/'.join(missing)))
    return None


def change_is_recorded(row):
    """A time no source on the row agrees with is a time that moved, and a move has to say so.

    `kickoff_corrected_from` is the value the row carried before (a bare ISO moment, the shape the contract lane
    writes), and `kickoff_conflict` is the reading that was refused (the shape kickoff_policy writes). Either one is
    a record; neither is a decision about which value is right, and this guard does not make that decision.
    """
    if not text(row.get('kickoff_utc')) or not (row.get('kickoff_sources') or []):
        return None
    for s in row.get('kickoff_sources') or []:
        if isinstance(s, dict) and s.get('value_utc') == row.get('kickoff_utc'):
            return None
    if iso(row.get('kickoff_corrected_from')):
        return None
    conflict = row.get('kickoff_conflict')
    if isinstance(conflict, dict) and text(conflict.get('why')):
        return None
    return 'the row publishes %s and no source on it agrees, with no record of the change' % row.get('kickoff_utc')


def restoration_names_its_source(row):
    """`restored_from_source` says a source held this time. The row has to show which one, or say it cannot."""
    if text(row.get('kickoff_policy')) != 'restored_from_source':
        return None
    if iso(row.get('kickoff_corrected_from')):
        return None
    conflict = row.get('kickoff_conflict')
    if isinstance(conflict, dict) and text(conflict.get('why')):
        return None
    return 'kickoff_policy says restored_from_source and nothing on the row says what was restored or refused'


def identity_channels(row):
    return None if text(row.get('canon')) else 'no canon: nothing on the row says which fixture it is'


def identity_center(row):
    missing = [f for f in ('canon', 'home_team_id', 'away_team_id') if row.get(f) in (None, '')]
    return 'no %s' % '/'.join(missing) if missing else None


def kickoff_block(row):
    """The centre's time block, which every reader of the centre takes as present."""
    missing = [f for f in ('kickoff_policy', 'kickoff_state', 'kickoff_source_kind', 'kickoff_slot_state')
               if not text(row.get(f))]
    if missing:
        return 'no %s' % '/'.join(missing)
    ev = row.get('kickoff_evidence')
    if not isinstance(ev, dict) or not text(ev.get('state')):
        return 'kickoff_evidence carries no state'
    return None


CHANNEL_RULES = (('identity', identity_channels),
                 ('self_key', names_its_own_key),
                 ('record_value', record_has_a_value),
                 ('record_together', record_travels_together),
                 ('source_entry', source_entry_is_a_record),
                 ('read_zone', read_names_its_zone),
                 ('change_recorded', change_is_recorded),
                 ('restoration', restoration_names_its_source))
CENTER_RULES = (('identity', identity_center),
                ('self_key', names_its_own_key),
                ('record_value', record_has_a_value),
                ('record_together', record_travels_together),
                ('source_entry', source_entry_is_a_record),
                ('read_zone', read_names_its_zone),
                ('change_recorded', change_is_recorded),
                ('restoration', restoration_names_its_source),
                ('kickoff_block', kickoff_block))


def judge(rows, rules):
    """rule name -> [(match_key, why)]. Every rule runs on every row; the guard reports all of them at once."""
    out = {}
    for name, rule in rules:
        for row in rows:
            why = rule(row)
            if why:
                out.setdefault(name, []).append((text(row.get('match_key')) or '<no key>', why))
    return out


def writer_gap(rows, baseline):
    """Rows with no writer record, against the ceiling the baseline carries. Returns (covered, total, ceiling)."""
    covered = sum(1 for r in rows if text(r.get('added_by')))
    return covered, len(rows), int((baseline or {}).get('writer_uncovered_ceiling') or 0)


def read_file(path):
    raw = open(path, 'rb').read()
    doc = json.loads(raw.decode('utf-8'))
    rows = doc.get('matches')
    if not isinstance(rows, list):
        raise ValueError('%s carries no matches list' % os.path.basename(path))
    return rows, hashlib.sha256(raw).hexdigest()[:16], text(doc.get('updated_at')) or '?'


def check_file(path, rules, base, fails):
    name = os.path.basename(path)
    rows, sha, stamp = read_file(path)
    print('== %s: %d rows, updated_at %s, sha256 %s' % (name, len(rows), stamp, sha))
    found = judge(rows, rules)
    accepted = (base.get('accepted') or {})
    for rule, _fn in rules:
        bad = found.get(rule) or []
        named = accepted.get(rule) or {}
        named_keys = list(named.get('keys') or [])
        bad_keys = {k for k, _why in bad}
        unaccepted = [(k, why) for k, why in bad if k not in named_keys]
        stale = [k for k in named_keys if k not in bad_keys]
        print('   %-18s failed=%-4d accepted=%-4d %s' % (rule, len(bad), len(named_keys),
                                                         (named.get('reason') or '')[:60] if named else ''))
        for k, why in unaccepted[:40]:
            print('      NOT ACCEPTED %s: %s' % (k, why))
        if len(unaccepted) > 40:
            print('      ... %d more not accepted' % (len(unaccepted) - 40))
        if unaccepted:
            fails.append('%s: %d row(s) fail %s with no line in the baseline' % (name, len(unaccepted), rule))
        if stale:
            print('      STALE BASELINE %d key(s) no longer fail this rule: %s'
                  % (len(stale), ', '.join(stale[:8])))
            fails.append('%s: the baseline still accepts %d row(s) that %s no longer fails - lower the number in '
                         'the same commit as the fix, not after it' % (name, len(stale), rule))
    unknown = sorted(set(accepted) - {n for n, _ in rules})
    if unknown:
        fails.append('%s: the baseline names rules this guard does not run: %s' % (name, ', '.join(unknown)))
    if 'writer_uncovered_ceiling' in (base or {}):
        covered, total, ceiling = writer_gap(rows, base)
        floor = total - ceiling
        print('   %-18s covered=%d/%d floor=%d (uncovered ceiling %d)' % ('writer', covered, total, floor, ceiling))
        if covered < floor:
            fails.append('%s: %d row(s) carry a writer record against the %d this file already carried - a fall of %d'
                         % (name, covered, floor, floor - covered))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT, help='the directory the published files are read from')
    a = ap.parse_args()
    try:
        base = json.load(open(BASELINE, encoding='utf-8'))
    except (IOError, OSError, ValueError) as exc:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» The 2026-12-17 note here said the opposite - unreadable
        # warns and returns 0 - and a green that measured nothing is what that produced. 3 is "not measured":
        # neither a pass nor a finding.
        print('::error::ROW PROVENANCE: cannot read the baseline %s: %r - nothing is judged this run' % (BASELINE, exc))
        return 3
    files = base.get('files') or {}
    fails = []
    try:
        check_file(os.path.join(a.root, CHANNELS), CHANNEL_RULES, files.get(CHANNELS) or {}, fails)
        check_file(os.path.join(a.root, CENTER), CENTER_RULES, files.get(CENTER) or {}, fails)
    except (IOError, OSError, ValueError) as exc:
        # the same rule for the files it judges: unreadable is unmeasured, and unmeasured is not a pass
        print('::error::ROW PROVENANCE: cannot read a published file: %r - nothing is judged this run' % (exc,))
        return 3
    if fails:
        print()
        print('ROW PROVENANCE: blocked - %d finding(s)' % len(fails))
        for f in fails:
            print('  - ' + f)
        print('::error::row provenance: ' + '; '.join(fails[:3]))
        return 1
    print()
    print('ROW PROVENANCE: ok - every failing row is named in the baseline, and the baseline names no row that has '
          'been fixed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
