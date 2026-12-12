#!/usr/bin/env python3
"""Clear the provenance records the lanes wrote wrong, in the published file, once.

Pipeline parent 2026-12-10 (0224): four records in match_channels.json say something untrue about their own row, and
each one is cleared by the lane that should have written it right, not by editing the file by hand:

  self_key    47 rows name their own live match_key as a retired key (26 in rejected_legacy_keys, 21 in legacy_keys,
              3 in rekeyed_from). Cleared by match_identity.drop_self_keys, the one function that owns the rule, which
              scripts/apply_channel_key_repair.py now calls after the key is final.

  restored    Rows whose kickoff_policy says `restored_from_source`:
                * a row whose own source list states another time, and which records no change, gets
                  kickoff_corrected_from / kickoff_corrected_source / kickoff_corrected_note - the shape
                  scripts/apply_kickoff_contract.py has written since 2026-12-07 (11 rows);
                * a row with no source at all gets kickoff_conflict naming that. Which value is right cannot be read
                  off such a row and this lane does not decide it (2 rows).

  null_record Rows carrying `kickoff_corrected_from: null`, written by the contract lane when the row had no time to
              correct from. A null in a record field is a record of nothing, so it is dropped (9 rows).

  source_names kickoff_sources carried three shapes: a list of reads (24 rows), a MAP of source name -> the time
              that source stated (59 rows, written by scripts/fill_channels_from_centre.py), and a list of names
              (3 rows, the old pipeline lane). The map moves to kickoff_source_times and the names to
              kickoff_source_names, so the field holds the reads and one meaning.

  conflict_shape A `kickoff_conflict` that is a bare moment is a value, not a record: it says a disagreement happened
              and nothing about it. It becomes the dict the policy lane writes (rejected_reading, why, kept_time_utc).

  zone_missing A row whose only read states a time and names no zone is a row whose time has no origin. Nothing here
              can recover the zone, so the row records the doubt instead: kickoff_conflict names the zone-less read
              and keeps the published time. The next read that carries a zone clears it.

The lane never invents a value. Every field it writes is read off the row it writes to: the retired key, the source
list, the conflict. It writes through feed_stamp.save_feed, so the file's marker moves only when the content does, and
it is idempotent: a second run finds nothing and writes nothing.

usage: repair_row_provenance.py [--root DIR] [--dry-run]
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
sys.path.insert(0, HERE)
from feed_stamp import save_feed, scope_for  # noqa: E402  the one place a feed's marker moves
from match_identity import drop_self_keys   # noqa: E402  the one owner of "a key is not its own retired key"

CHANNELS = 'match_channels.json'
BASELINE = os.path.join('scripts', 'row_provenance_baseline.json')


def text(v):
    return str(v or '').strip()


def iso(v):
    return isinstance(v, str) and len(v) == 20 and v.endswith('Z')


def hours_apart(a, b):
    """How far apart two recorded moments are, in whole hours, or None when they are not both moments."""
    if not (iso(a) and iso(b)):
        return None
    import datetime as dt
    try:
        d = dt.datetime.strptime(a, '%Y-%m-%dT%H:%M:%SZ') - dt.datetime.strptime(b, '%Y-%m-%dT%H:%M:%SZ')
    except ValueError:
        return None
    secs = d.total_seconds()
    return int(secs // 3600) if secs % 3600 == 0 else None


def clear_null_record(row):
    """A correction record whose value is null is not a record, and its note describes nothing.

    The three fields are one record: the value the time was, the page that states the new one, and the note. Nine rows
    carried `kickoff_corrected_from: null` beside a note saying the key was generated from a corrected time - a
    sentence about a correction that never happened, because the row had no time to correct from. The writer is fixed
    in scripts/apply_kickoff_contract.py; the remains go together here.
    """
    if 'kickoff_corrected_from' in row and not iso(row.get('kickoff_corrected_from')):
        for f in ('kickoff_corrected_from', 'kickoff_corrected_note', 'kickoff_corrected_source'):
            row.pop(f, None)
        return True
    return False


def record_restoration(row):
    """A row that says it restored a source's time has to name what it restored, or say it cannot."""
    if text(row.get('kickoff_policy')) != 'restored_from_source':
        return None
    if isinstance(row.get('kickoff_conflict'), dict):
        return None
    ko = text(row.get('kickoff_utc'))
    srcs = [s for s in (row.get('kickoff_sources') or []) if isinstance(s, dict)]
    if not srcs:
        # The policy says a source held this time and the row lists no source at all. That is the conflict, and it
        # is recorded even when a value was written: the value names what the time was, not what backs it.
        row['kickoff_conflict'] = {'rejected_reading': None,
                                   'why': 'restored_from_source_with_no_source',
                                   'kept_time_utc': ko}
        return 'conflict: no source on the row'
    if iso(row.get('kickoff_corrected_from')):
        return None
    other = [s for s in srcs if text(s.get('value_utc')) and s.get('value_utc') != ko]
    if not other:
        return None
    values = sorted({text(s.get('value_utc')) for s in other})
    if len(values) > 1:
        row['kickoff_conflict'] = {'rejected_reading': [dict(s) for s in other],
                                   'why': 'restored_from_source_many_readings',
                                   'kept_time_utc': ko}
        return 'conflict: %d readings disagree' % len(values)
    s = other[0]
    row['kickoff_corrected_from'] = s['value_utc']
    if text(s.get('url')):
        row['kickoff_corrected_source'] = s['url']
    gap = hours_apart(s['value_utc'], ko)
    row['kickoff_corrected_note'] = (
        'the row publishes %s and the only read on it states %s%s; nothing recorded the change, so this field names '
        'the value the row\'s own source list still carries'
        % (ko, s['value_utc'], (' (%d hours later)' % gap) if gap else ''))
    return 'corrected_from %s' % s['value_utc']


def split_source_names(row):
    """kickoff_sources holds the reads behind the time, and nothing else.

    Measured on 2026-12-10: of 86 rows carrying the field, 24 hold a list of reads, 59 hold a MAP of source name ->
    the time that source stated, and 3 hold a list of names. Every reader in scripts/ walks the field expecting a
    list and skips anything that is not a dict, so the 59 maps were invisible to all of them: a row could carry two
    stated times and no script could see either. The map keeps its own name (kickoff_source_times) because it is a
    different record - who said what - and the names list goes to kickoff_source_names.
    """
    srcs = row.get('kickoff_sources')
    if isinstance(srcs, dict):
        kept = dict(row.get('kickoff_source_times') or {})
        kept.update({k: v for k, v in srcs.items()})
        row['kickoff_source_times'] = kept
        row.pop('kickoff_sources', None)
        return len(srcs)
    if not isinstance(srcs, list):
        return None
    names = [x for x in srcs if isinstance(x, str)]
    reads = [x for x in srcs if isinstance(x, dict)]
    if not names:
        return None
    kept = list(row.get('kickoff_source_names') or [])
    for n in names:
        if n not in kept:
            kept.append(n)
    row['kickoff_source_names'] = kept
    if reads:
        row['kickoff_sources'] = reads
    else:
        row.pop('kickoff_sources', None)
    return len(names)


def conflict_is_a_record(row):
    """A conflict that is a bare moment says a disagreement happened and nothing about it."""
    c = row.get('kickoff_conflict')
    if c is None or isinstance(c, dict):
        return None
    rejected = {'value_utc': c} if isinstance(c, str) else {'reading': c}
    row['kickoff_conflict'] = {'rejected_reading': rejected,
                               'why': 'recorded_as_a_bare_value',
                               'kept_time_utc': text(row.get('kickoff_utc')) or None}
    return 'conflict_shape'


def record_zoneless_read(row):
    """A read that states a time and names no zone cannot back the time it is the only evidence for.

    Nothing here can recover the zone: the read was written before the zone was part of the record (0226). What the
    row can do is stop presenting the value as if its origin were known. The published time does not move.
    """
    srcs = [s for s in (row.get('kickoff_sources') or []) if isinstance(s, dict)]
    if not srcs or isinstance(row.get('kickoff_conflict'), dict):
        return None
    ko = text(row.get('kickoff_utc'))
    if not ko:
        return None
    if any(s.get('value_utc') == ko for s in srcs):
        return None                      # a read that states the published time: the doubt does not touch the value
    zoneless = [s for s in srcs if not text(s.get('source_display_zone')) or not text(s.get('raw_clock'))]
    if not zoneless:
        return None
    row['kickoff_conflict'] = {'rejected_reading': dict(zoneless[0]),
                               'why': 'the_read_states_a_time_and_names_no_zone',
                               'kept_time_utc': ko}
    return 'zone_missing'



# Why each rule can still fail after this lane has run. The lane writes these beside the keys, so the baseline a
# landing run regenerates says why the row is still wrong instead of only that it is.
REASONS = {
    ('match_channels.json', 'read_zone'):
        "the row's only reads state a time and name no zone, so the value cannot be traced back to the clock it was "
        "converted from. The zone is not recoverable; this lane records the doubt on the row (kickoff_conflict, why "
        "the_read_states_a_time_and_names_no_zone) and the next read that carries a zone clears it. The guard refuses "
        "a NEW read with no zone, so this list can only shrink.",
    ('match_center.json', 'read_zone'):
        "the same zone-less reads as the channels rows, in the centre. The centre was not in this lane's scope, so "
        "the doubt is not recorded on these rows yet; the count is here, named.",
    ('match_center.json', 'self_key'):
        "the same defect as the channels self-keys, in the centre: a row names its own live key as retired. One "
        "match_identity.drop_self_keys call clears them; left here because this lane was scoped to the channels rows.",
    ('match_center.json', 'change_recorded'):
        "the row publishes a time no source on it agrees with and records no change.",
    ('match_center.json', 'restoration'):
        "the centre copied kickoff_policy restored_from_source off the channels row and, with it, the same missing "
        "record of what was restored. Not in this lane's scope.",
    ('match_center.json', 'kickoff_block'):
        "kickoff_evidence is a dict with no state in it: the field is the centre's record of where the time came "
        "from, and these rows say nothing. Written by scripts/kickoff_policy.py finalise_row.",
    ('match_center.json', 'identity'):
        "a centre row with no canon or no team id: the row does not say which fixture it is.",
    ('match_center.json', 'record_value'):
        "a centre row's record field holds a value the rule cannot read.",
    ('match_center.json', 'record_together'):
        "a centre row records one half of a correction and not the other.",
    ('match_center.json', 'source_entry'):
        "a centre row's kickoff_sources entry is not a read.",
}

def repair(doc):
    """Clear every record the rules above name. Returns the counts and the keys it touched."""
    out = {'self_key': [], 'restored': [], 'null_record': [], 'source_names': [], 'conflict_shape': [],
           'zone_missing': []}
    for row in doc.get('matches') or []:
        key = text(row.get('match_key')) or '<no key>'
        before = json.dumps(row, sort_keys=True, ensure_ascii=False)
        drop_self_keys(row)
        if json.dumps(row, sort_keys=True, ensure_ascii=False) != before:
            out['self_key'].append(key)
            before = json.dumps(row, sort_keys=True, ensure_ascii=False)
        if clear_null_record(row):
            out['null_record'].append(key)
        moved = split_source_names(row)
        if moved:
            out['source_names'].append((key, moved))
        if conflict_is_a_record(row):
            out['conflict_shape'].append(key)
        what = record_restoration(row)
        if what:
            out['restored'].append((key, what))
        if record_zoneless_read(row):
            out['zone_missing'].append(key)
    return out



def write_baseline(root):
    """Measure the tree this lane just repaired and write the baseline that describes it.

    The published file is rebuilt every cycle, so a baseline carried in a patch describes the file it was measured
    on and nothing else. The landing run measures its own tree instead: the keys are the rows that still fail after
    this lane has done everything it can, each with the reason it is still wrong.
    """
    import check_row_provenance as guard
    path = os.path.join(root, BASELINE)
    old = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else {}
    out = {'schema': 1, 'reason': old.get('reason') or
           'The rows below are the ones that fail scripts/check_row_provenance.py today, named one by one with the '
           'reason each is still wrong. This file is the only way past that guard: there is no flag, and a key that '
           'stops failing while it is still listed here fails the build, so a fix and the number that describes it '
           'land in the same commit.',
           'measured': dict(old.get('measured') or {})}
    out['measured'].update({'by': 'check_row_provenance.py, written by repair_row_provenance.py --write-baseline',
                            'at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
    out['files'] = {}
    for name, rules in (('match_channels.json', guard.CHANNEL_RULES), ('match_center.json', guard.CENTER_RULES)):
        p = os.path.join(root, name)
        if not os.path.exists(p):
            continue
        rows = json.load(open(p, encoding='utf-8')).get('matches') or []
        found = guard.judge(rows, rules)
        prev = (old.get('files') or {}).get(name) or {}
        blk = {'rows_measured': len(rows), 'accepted': {}}
        for rule, items in sorted(found.items()):
            why = (REASONS.get((name, rule)) or (prev.get('accepted') or {}).get(rule, {}).get('reason')
                   # Pipeline parent 2026-12-10 (0227): a rule with no written reason still gets the guard's own
                   # sentence about the first row it failed on. A lane that runs every cycle calls this, and dying
                   # here would stop the lane over a baseline it does not own.
                   or ('the guard says, of %s: %s' % (items[0][0], items[0][1])))
            blk['accepted'][rule] = {'reason': why, 'count': len(items), 'keys': [k for k, _ in items]}
        if name == 'match_channels.json':
            # the ceiling may only fall: a tree that lost writer records does not get a bigger allowance
            covered, total, ceiling = guard.writer_gap(rows, prev)
            blk['writer_uncovered_ceiling'] = min(ceiling, max(0, total - covered)) if ceiling else max(0, total - covered)
            blk['writer_reason'] = prev.get('writer_reason') or (
                'rows that carry no added_by: they were built before the channels builder stamped a writer. The '
                'ceiling may only fall; the floor it implies is printed by the guard on every run.')
        out['files'][name] = blk
    # Owner 2026-12-12 (parent 19:47): the baseline may excuse a row that was already failing; it may not excuse a
    # row this build just broke. On 2026-12-12 commit 8174b733 moved seven kickoffs nine hours and then widened this
    # file to accept exactly those seven keys - `match_center.identity` 1 to 8, the new keys being the seven rows the
    # same commit had just broken - so the guard was handed the row it was failing on and passed. A key that is not
    # in the baseline already is a defect in this build, and this returns the refusal instead of a baseline that
    # covers it. The comparison is against the file as it stands on disk, which is the parent commit's version:
    # the lane resets to origin/main before it measures.
    grew = {}
    # a tree with no baseline yet is the first measurement, not a widened one: there is nothing to have grown from.
    for name, blk in ((out.get('files') or {}).items() if (old.get('files') or {}) else ()):
        was = ((old.get('files') or {}).get(name) or {}).get('accepted') or {}
        for rule, entry in (blk.get('accepted') or {}).items():
            before = set((was.get(rule) or {}).get('keys') or [])
            added = [k for k in entry.get('keys') or [] if k not in before]
            if added:
                grew.setdefault(name, {})[rule] = added
    if grew:
        print('BASELINE REFUSED: %d rule(s) would accept a key that was not already in the baseline. A row this '
              'build broke is a defect to fix, not an allowance to write down. Nothing written.'
              % sum(len(v) for v in grew.values()))
        for name, rules in grew.items():
            for rule, keys in rules.items():
                print('   %s %s: %s' % (name, rule, ', '.join(keys[:6])))
        return None
    # Pipeline parent 2026-12-10 (0227): a lane that runs every cycle calls this after every write, so an unchanged
    # measurement must not move the file - a timestamp is not a number, and a commit that only carries it is noise.
    same = json.dumps(out.get('files'), sort_keys=True) == json.dumps((old or {}).get('files'), sort_keys=True)
    if same:
        return out
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--write-baseline', action='store_true',
                    help='measure the repaired tree and write scripts/row_provenance_baseline.json from it')
    a = ap.parse_args()
    path = os.path.join(a.root, CHANNELS)
    doc = json.load(open(path, encoding='utf-8'))
    res = repair(doc)
    print('self_key    cleared %d row(s)' % len(res['self_key']))
    _cf = sum(1 for _k, what in res['restored'] if what.startswith('corrected_from'))
    print('restored    recorded %d row(s): %d kickoff_corrected_from, %d kickoff_conflict'
          % (len(res['restored']), _cf, len(res['restored']) - _cf))
    for key, what in res['restored']:
        print('   %-34s %s' % (key, what))
    print('null_record dropped %d row(s)' % len(res['null_record']))
    print('source_names moved %d name(s) off %d row(s)' % (sum(n for _k, n in res['source_names']),
                                                          len(res['source_names'])))
    print('conflict_shape rewrote %d row(s)' % len(res['conflict_shape']))
    print('zone_missing recorded on %d row(s)' % len(res['zone_missing']))
    if a.dry_run:
        print('dry run: nothing written')
        return 0
    if any(res.values()):
        save_feed(path, doc, scope=scope_for(path, 'repair_row_provenance'))
        print('wrote %s' % path)
    else:
        print('nothing to repair: the file already says where every row came from')
    if a.write_baseline:
        base = write_baseline(a.root)
        if base is None:
            return 3
        print('baseline %s: %s' % (BASELINE, ', '.join(
            '%s %s' % (name, '/'.join('%s %d' % (r, v['count']) for r, v in blk['accepted'].items()) or 'none')
            for name, blk in base['files'].items())))
    return 0


if __name__ == '__main__':
    sys.exit(main())
