#!/usr/bin/env python3
"""Guard: every fixture in match_channels must exist in match_center, under one identity and one name.

Where the gap closes (owner, 2026-12-06 01:39Z): the publisher cycle runs
`project_center_from_channels.py --write` after the centre is built and before the commit that carries
match_center.json, so this guard should read zero missing every cycle. It stays read-only and prints both
directions - channel fixtures the centre lacks, and centre fixtures no channel row backs - with the source
tags it found. It never writes anything.
"""
import collections
import json
import os
import re
import subprocess
import sys

import guard_baseline

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_identity  # noqa: E402
import unicodedata


# One identity for every lane: scripts/match_identity.py.
norm = match_identity.norm_team
ident = match_identity.fixture_key


def _kickoff_of(row):
    return row.get('kickoff_utc') or ''


def compare(ch, ct):
    """Every fixture on both sides, as three lists instead of one.

    Owner 2026-12-08 (parent): a pair that differs only in the name is not a missing fixture. One list held three
    different defects and made two of them look like the third - eleven fixtures that were present under one
    match_key read as absent, eleven others read as invented, and the two rows whose own kickoff contradicts the
    key they are filed under were invisible. Identity comes from match_identity.identity_of, which is the one rule
    both lanes compute.
    """
    centre, chan = {}, {}
    for m in ct.get('matches') or []:
        k = match_identity.identity_of(m)
        if k:
            centre.setdefault(k, m)
    # a row outside the 34 followed competitions stays in the channel file and is marked; it is not a fixture this
    # guard counts, so the numbers it reports are the ones it reported while those rows were being deleted
    for m in match_identity.visible_rows(ch.get('matches') or []):
        k = match_identity.identity_of(m)
        if k:
            chan.setdefault(k, m)
    missing = sorted(set(chan) - set(centre))
    only = sorted(set(centre) - set(chan))
    name_diff, kick_diff = [], []
    for k in sorted(set(chan) & set(centre)):
        a, b = chan[k], centre[k]
        names_a = (norm(a.get('home_name_ar') or a.get('home')), norm(a.get('away_name_ar') or a.get('away')))
        names_b = (norm(b.get('home_ar')), norm(b.get('away_ar')))
        if names_a != names_b:
            name_diff.append((k, a, b))
        if k[0] == 'key' and k[2] != 'NA':
            for side, row in (('channels', a), ('centre', b)):
                ko = _kickoff_of(row)
                # A row with no kickoff is not disagreeing with its key; it is saying it does not know yet,
                # which the key already encodes as NA. Only a stated kickoff can contradict the key.
                if ko and (ko[:10], ko[11:16]) != (k[1], k[2]):
                    kick_diff.append((k, side, row))
    return chan, centre, missing, only, name_diff, kick_diff, team_names(ch, ct)


def scope_split(rows, scope=None):
    """(lost, out_of_scope): the missing fixtures he asked for, and the ones his own filter dropped.

    2026-12-10: this guard compared the two files as if every channel fixture belonged in the centre. 365 of the
    367 it called missing had been dropped on purpose by the 34-competition filter, so it was asking for exactly
    the rows he does not want and the lane was red for a decision, not for a defect. The expected set is built
    here by running the same filter the builder runs, never from a list written by hand: a hand-kept list of
    what is allowed to be absent is a second scope table, and the two drift the first day a competition moves.
    stats_guard reads data/scope_dropped.json for the same question; that file is written by the build this
    guard judges, so this one runs the filter rather than reading its output back.

    A competition string the filter has never classified comes back KEPT, so it lands in `lost` and blocks. That
    is the intended direction: silence is not a verdict, and an unreadable filter excuses nothing.
    """
    try:
        import build_match_center as bmc
    except Exception as e:                 # noqa: BLE001 - a guard that cannot read the filter excuses nothing
        print('   scope: the scope filter could not be read (%s) - every missing fixture counts as lost' % e)
        return list(rows), []
    if scope is None:
        try:
            scope = bmc.load_scope()
        except Exception as e:             # noqa: BLE001
            print('   scope: the scope filter could not be read (%s) - every missing fixture counts as lost' % e)
            return list(rows), []
    in_scope, hidden, fav_ids = scope
    if in_scope is None:
        print('   scope: the alias table is unreadable, so no missing fixture is excused as out of scope')
        return list(rows), []
    kept, dropped, _unknown = bmc.drop_out_of_scope([dict(r) for r in rows], in_scope, fav_ids, hidden)
    return kept, dropped


def same_fixture_other_kickoff(lost, centre):
    """Split `lost` into rows whose two team ids sit in the centre under a different kickoff minute.

    2026-12-10: the two U17 semi-finals were corrected to 13:00 and 15:00 in the centre while the channel layer
    still carried 13:30 and 16:00, so the same fixture appeared on both sides under two keys and read as two
    missing rows. A row that differs only in the minute is drawn - under the key the centre holds - so it is not
    a row the screen loses. It is printed with both keys: the disagreement is worth seeing, the block is not.
    """
    by_ids = {(k[1], k[3], k[4]): (k, m) for k, m in centre.items() if k[0] == 'key'}
    same, gone = [], []
    for r in lost:
        k = match_identity.identity_of(r)
        hit = by_ids.get((k[1], k[3], k[4])) if k and k[0] == 'key' else None
        if hit:
            same.append((r, hit[0], hit[1]))
        else:
            gone.append(r)
    return same, gone


def key_time_row_silent(rows):
    """Rows whose own key states a kickoff time while the row says it does not know.

    Owner 2026-12-09 (parent): `kickoff_vs_key` asks the opposite question - a row that states a time its key
    does not - so the row that stays silent under a key carrying HH:MM was measured by nothing at all. It is the
    third case of the same fact: the key says 15:45, the row says `kickoff_utc: None`. Measured on the centre at
    2026-12-09T07:00Z: 9 rows, three of them Moroccan 2026-12-07|17:00 fixtures and one a postponed key.
    """
    out = []
    for m in rows or []:
        k = match_identity.identity_of(m)
        if not k or k[0] != 'key':
            continue
        if not re.match(r'^\d\d:\d\d$', str(k[2] or '')):
            continue
        if not str(m.get('kickoff_utc') or '').strip():
            out.append((k, m))
    return out


def team_names(ch, ct):
    """Team ids that print more than one Arabic name, whichever lane prints them.

    Owner 2026-12-08 (parent): the name is a property of the team, so one team id printing two names is the defect
    itself - and it is invisible to a per-fixture comparison, because each fixture only ever shows one of them.
    Measured when this was added: 61 ids carried more than one spelling across the two files and 51 of them were
    split inside the centre alone, so the fixture-level check could not see them at all.
    """
    seen = collections.defaultdict(collections.Counter)
    for m in ct.get('matches') or []:
        for idf, nmf in (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar')):
            tid, name = m.get(idf), m.get(nmf)
            if tid and name:
                seen[str(tid)][name] += 1
    for m in ch.get('matches') or []:
        parts = str(m.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        for tid, name in ((parts[2], m.get('home_name_ar')), (parts[3], m.get('away_name_ar'))):
            if tid.startswith('ys:') and name:
                seen[tid[3:]][name] += 1
    return sorted(((tid, c) for tid, c in seen.items() if len(c) > 1),
                  key=lambda x: (-sum(x[1].values()), x[0]))


def previous_centre():
    """match_center.json as the commit before the one that last changed it left it, or None.

    Owner 2026-12-09 (parent, 19:28): "المركز ممكن يفضل ١٠٦٣ وصف يتبدل بصف - العدد مش بيكشف ده. عايز keys_added /
    keys_removed في كل رن." A count cannot see a swap; the key sets can. Read-only, through git, and None when git
    cannot answer so the guard says the comparison did not run instead of printing two zeroes.
    """
    try:
        sha = subprocess.run(['git', 'log', '-1', '--skip=1', '--format=%H', '--', 'match_center.json'],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        if not sha:
            return None
        blob = subprocess.run(['git', 'show', '%s:match_center.json' % sha],
                              capture_output=True, text=True, timeout=60).stdout
        doc = json.loads(blob)
        return {match_identity.identity_of(m): m for m in doc.get('matches') or []
                if match_identity.identity_of(m)}, sha
    except Exception:
        return None


def key_movement(ct, prev):
    """The fixtures whose identity key left the centre and the ones that arrived, with their names.

    A row that leaves and a row that arrives keep the count still: 1063 rows before and after says nothing about
    whether the row the channel layer is waiting for is still there. Both directions are printed by name.
    """
    now = {match_identity.identity_of(m): m for m in ct.get('matches') or [] if match_identity.identity_of(m)}
    if prev is None:
        return None
    was = prev[0]
    added = sorted(set(now) - set(was))
    removed = sorted(set(was) - set(now))
    return added, removed, now, was


def index_gap(ct, idx):
    """Centre fixtures the details index does not carry, split by whether the row states a kickoff.

    Owner 2026-12-09 (parent, 19:32): "بعد ما كيرات ترجع، الحارس لازم يرجع أخضر بس بعد ما تتأكد إن الصف دخل الفهرس
    كمان، مش المركز بس. صف في المركز ومش في الفهرس = مش على الشاشة، والحارس مش شايفه."

    The index carries two lists: `matches`, which it serves, and `not_indexed`, which names the fixtures it
    deliberately does not serve and why. A row in neither is invisible to the screen and nothing says so - that is
    the finding, and it is a block. A row with no kickoff at all is counted separately: it cannot be placed on a
    screen by any lane, and the centre already carries it as held with a written reason, so it is reported and not
    a block (a guard that is red for ever stops being a guard).
    """
    served = set((idx.get('matches') or {}).keys())
    stated_absent = set()
    for keys in ((idx.get('not_indexed') or {}).get('reasons') or {}).values():
        for k in keys or []:
            stated_absent.add(str(k))
    stated, no_kickoff = [], []
    for m in ct.get('matches') or []:
        key = str(m.get('match_key') or '')
        if not key or key in served or key in stated_absent:
            continue
        (stated if str(m.get('kickoff_utc') or '').strip() else no_kickoff).append(m)
    return stated, no_kickoff


def main(argv):
    ch = json.load(open('match_channels.json'))
    ct = json.load(open('match_center.json'))
    chan, centre, missing, only, name_diff, kick_diff, two_names = compare(ch, ct)
    # 2026-12-10: MISSING was one number over two different facts - fixtures his scope dropped on purpose, and
    # fixtures he asked for that the centre does not carry. Only the second is a defect, so only the second blocks.
    in_scope_lost, out_of_scope = scope_split([chan[k] for k in missing])
    same_fixture, lost = same_fixture_other_kickoff(in_scope_lost, centre)
    tagged = sum(1 for m in ct.get('matches') or [] if m.get('source') == 'filgoal_only')
    print('centre_guard: channels %d | centre %d | MISSING: %d | out of scope: %d | same fixture other kickoff: %d'
          ' | centre-only: %d | same match two names: %d | kickoff disagrees with its key: %d'
          ' | one team id with two names: %d | filgoal_only tags: %d'
          % (len(ch.get('matches') or []), len(ct.get('matches') or []), len(lost), len(out_of_scope),
             len(same_fixture), len(only), len(name_diff), len(kick_diff), len(two_names), tagged))
    # Owner 2026-12-09 (parent, 19:28): "كل صف MISSING يتطبع بالاسم والضربة والمفتاح في التقرير، مش عدّاد." Every
    # one of them, not the first forty: this number is expected to be zero, so a list of them is a list of defects.
    for m in lost:
        print('   missing: %s - %s (%s) key=%s' % (m.get('home_name_ar'), m.get('away_name_ar'),
                                                   _kickoff_of(m) or 'none', m.get('match_key')))
    by_key = {m.get('match_key'): m for m in ch.get('matches') or []}
    for d in out_of_scope:
        m = by_key.get(d.get('match_key')) or {}
        print('   out of scope: %s - %s (%s) competition=%s key=%s'
              % (m.get('home_name_ar'), m.get('away_name_ar'), _kickoff_of(m) or 'none',
                 d.get('competition_ar'), d.get('match_key')))
    for a, ck, c in same_fixture:
        print('   same fixture, other kickoff: %s - %s channels key=%s (channels says %s) vs centre key=%s '
              '(centre says %s)'
              % (a.get('home_name_ar'), a.get('away_name_ar'), a.get('match_key'), _kickoff_of(a) or 'none',
                 c.get('match_key'), _kickoff_of(c) or 'none'))
    for k in only[:40]:
        m = centre[k]
        print('   centre-only: %s - %s (%s) key=%s' % (m.get('home_ar'), m.get('away_ar'),
                                                       _kickoff_of(m) or 'none', m.get('match_key')))
    for k, a, b in name_diff[:40]:
        print('   two names: %s - %s (channels) vs %s - %s (centre) key=%s|%s'
              % (a.get('home_name_ar'), a.get('away_name_ar'), b.get('home_ar'), b.get('away_ar'), k[1], k[2]))
    for k, side, row in kick_diff[:40]:
        print('   kickoff vs key: %s says %s, its key says %s|%s (%s - %s)'
              % (side, _kickoff_of(row) or 'none', k[1], k[2],
                 row.get('home_ar') or row.get('home_name_ar'), row.get('away_ar') or row.get('away_name_ar')))
    try:
        idx = json.load(open(os.path.join('match_details', 'index.json')))
    except Exception:
        # parent instructed, 2026-12-17: a guard that cannot read its input says WARN and continues. The index is
        # what this guard compares against, not what it judges, and the line below already says the run is not a
        # pass - this adds the word a lane's log greps for.
        print('WARN centre_guard: an input could not be read; nothing measured here, and the run continues')
        idx = None
    if idx is None:
        print('   index: match_details/index.json was not readable, so no centre fixture was compared with it - '
              'that is not a pass')
        index_stated, index_no_kickoff = None, None
    else:
        index_stated, index_no_kickoff = index_gap(ct, idx)
        for m in index_stated:
            print('   index missing: %s - %s (%s) key=%s' % (m.get('home_ar'), m.get('away_ar'),
                                                             _kickoff_of(m) or 'none', m.get('match_key')))
        for m in index_no_kickoff:
            print('   index unlisted, no kickoff stated: %s - %s key=%s' % (m.get('home_ar'), m.get('away_ar'),
                                                                           m.get('match_key')))
    silent = key_time_row_silent(ct.get('matches') or [])
    for k, m in silent[:40]:
        print('   key states a time, row is silent: key %s|%s (%s - %s) kickoff_utc=%r'
              % (k[1], k[2], m.get('home_ar'), m.get('away_ar'), m.get('kickoff_utc')))
    for tid, names in two_names[:40]:
        print('   two names for ys:%s: %s' % (tid, ' | '.join('%s x%d' % (n, k) for n, k in names.most_common())))
    moved = key_movement(ct, previous_centre())
    if moved is None:
        print('   keys: the previous centre was not readable through git, so added/removed were not compared')
    else:
        added, removed, now_by_key, was_by_key = moved
        print('   keys: %d now, %d added, %d removed since the previous centre' % (len(now_by_key), len(added),
                                                                                  len(removed)))
        for k in removed:
            m = was_by_key[k]
            print('   key removed: %s - %s (%s) key=%s' % (m.get('home_ar'), m.get('away_ar'),
                                                           _kickoff_of(m) or 'none', m.get('match_key')))
        for k in added:
            m = now_by_key[k]
            print('   key added: %s - %s (%s) key=%s' % (m.get('home_ar'), m.get('away_ar'),
                                                         _kickoff_of(m) or 'none', m.get('match_key')))
    for name, n in (('missing', len(missing)), ('centre-only', len(only)),
                    ('two names', len(name_diff)), ('kickoff vs key', len(kick_diff)),
                    ('one id two names', len(two_names))):
        if n > 40:
            print('   ... %d %s not printed' % (n - 40, name))
    # Owner 2026-12-09 (parent): the two standing numbers are recorded in scripts/centre_guard.baseline and the guard
    # falls when either grows. They are what made this lane red on every run - one fixture the channels file has and
    # the centre does not, and thirteen matches the two files name differently - so they are held at today's size
    # instead of being cleared before anything else can be seen.
    ok = guard_baseline.compare('centre_guard',
                                {'missing_in_scope': len(lost), 'centre_only': len(only),
                                 'two_names': len(name_diff),
                                 'kickoff_vs_key': len(kick_diff), 'one_id_two_names': len(two_names),
                                 # Owner 2026-12-09 (parent): a separate number from kickoff_vs_key, because
                                 # that one measures the opposite direction and merging them would hide both.
                                 'key_declares_time_row_silent': len(silent),
                                 # Owner 2026-12-09 (parent, 19:32): the index beside the centre. A fixture the
                                 # index does not serve and does not name as absent is not on the screen.
                                 'index_missing': 0 if index_stated is None else len(index_stated),
                                 'index_unlisted_no_kickoff': (0 if index_no_kickoff is None
                                                               else len(index_no_kickoff))},
                                guard_baseline.path_for(__file__),
                                # 2026-12-11 (parent 06:41: "centre_guard كمان عنده نفس العيب، ضيفه بنفس الشكل"):
                                # the two name counts move with the data. `two_names` and `one_id_two_names` count how
                                # many names the centre states twice, so a fall there is the names line working, not
                                # a measurement that stopped - and a guard that goes red when it is right teaches
                                # everyone to ignore it. The other four stay still: `missing_in_scope`,
                                # `centre_only`, `kickoff_vs_key` and `key_declares_time_row_silent` count fixtures
                                # that are absent or wrong, and a defect that falls is still a defect until the
                                # baseline is brought down with it.
                                moving={'two_names', 'one_id_two_names'})
    # Owner 2026-12-09 (parent, 19:28): "MISSING يبقى blocking-class. ماتش موجود في القنوات ومش في المركز = صف مش
    # هيظهر على الشاشة، ومحدش هيسأل عنه. مش تنبيه - حجب." So it is not held at a recorded number like the two name
    # counts: a single missing fixture fails this guard whatever the baseline says, because the baseline could be
    # raised over it and then the screen would lose a match in silence.
    if index_stated is None:
        print('BLOCKING centre_guard: match_details/index.json could not be read, so no fixture was checked '
              'against the index - a check that did not run does not read as green')
        return 1
    if index_stated:
        print('BLOCKING centre_guard: %d fixture(s) are in the centre and in neither the index nor its not_indexed '
              'list - they will not be drawn and nothing says why' % len(index_stated))
        return 1
    if lost:
        print('BLOCKING centre_guard: %d fixture(s) in his scope are in the channel layer and have no row in the '
              'centre - they will not be drawn and nothing else in the pipeline asks for them' % len(lost))
        return 1
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
