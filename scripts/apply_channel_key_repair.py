#!/usr/bin/env python3
"""Apply the matcher's channel key repair: rows take the key of the fixture they describe.

Owner 2026-12-07: in 30 of 47 rows the channel row's key disagreed with its own canon, because the key builder chose
an id from a second lookup that could pick a foreign namesake (الهلال السعودي ys:2529 for الهلال Omdurman ys:102769 in
a CAF tie). The key now follows the row's own canon ids. A retired key that named a DIFFERENT fixture is not a legacy
key: it goes in rekeyed_from and rejected_legacy_keys, so a join on it cannot land on the wrong fixture.

Two fixtures are genuinely wrong on the site side and would be added as centre rows with their own ids, score and
status. That addition is held behind --with-untimed-centre: a finished centre row whose key carries no time is not a
shape the centre has ever published, and tests/test_centre_holdout_rule.py refuses it. Re-keying the channel rows is
unconditional; only the two new centre rows wait for a decision.

Owner 2026-12-07 (parent): this tool formats no key of its own. It used to mint `date|NA|ys:H|ys:A` here, outside
every workflow, so one manual run would have put the retired shape back after the build was moved off it. A centre
addition now asks match_identity for its key, and a row match_identity mints no key for is refused and named instead
of being given a shape nobody publishes.
and no kickoff, because the site prints no time: بلاك بولز v اتحاد العاصمة 2-3 and ريال باماكو v الصفاقسي 1-4.

Usage: apply_channel_key_repair.py PATCH --root DIR [--dry-run]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from feed_stamp import save_feed  # noqa: E402
from match_identity import drop_self_keys, postponed_key, rejected_key  # noqa: E402


def apply(patch, root, dry_run=False, with_untimed_centre=False):
    ch_path = os.path.join(root, 'match_channels.json')
    ce_path = os.path.join(root, 'match_center.json')
    ch = json.load(open(ch_path, encoding='utf-8'))
    ce = json.load(open(ce_path, encoding='utf-8'))
    rows = ch.get('matches') or []
    by_key = {r.get('match_key'): r for r in rows}

    moved, skipped, refused = [], [], []
    for op in patch['ops']:
        old, new = op['old_key'], op['new_key']
        row = by_key.get(old)
        if row is None:
            if new in by_key:
                skipped.append(old)          # already applied
            else:
                refused.append((old, 'row not in the file'))
            continue
        if new in by_key:
            refused.append((old, 'target key already used by another row'))
            continue
        row['match_key'] = new
        row['rekeyed_from'] = old
        # Owner 2026-12-07 (parent): an op that says same_fixture is a key the row carried before its ids were
        # resolved, and it still names this fixture - a consumer holding it must still find the row, so it stays a
        # legacy key. Without the flag the old key named a different fixture (the namesake case) and goes in
        # rejected_legacy_keys, where a join on it cannot land on the wrong match.
        legacy = [k for k in (row.get('legacy_keys') or []) if k != old]
        if op.get('same_fixture'):
            legacy = [old] + legacy
        if legacy:
            row['legacy_keys'] = legacy
        else:
            row.pop('legacy_keys', None)
        if op.get('same_fixture'):
            rej = [j for j in (row.get('rejected_legacy_keys') or []) if rejected_key(j) != old]
            if rej:
                row['rejected_legacy_keys'] = rej
            else:
                row.pop('rejected_legacy_keys', None)
        else:
            rej = list(row.get('rejected_legacy_keys') or [])
            # 2026-12-10: this line used to append the bare key while the rest of the file writes
            # {'key': ..., 'why': ...}. The field carried two shapes and every comparison against it was
            # dict-only, so one key could be recorded twice and 46 of 99 published entries were invisible to
            # the guards. One shape from here on.
            if not any(rejected_key(j) == old for j in rej):
                rej.append({'key': old,
                            'why': 'retired by a channel key repair to %s; the old key named another fixture'
                                   % str(new)})
            row['rejected_legacy_keys'] = rej
        # Pipeline parent 2026-12-10 (0224): the key is final here, and a row may not name its own live key as a
        # retired one. 47 published rows did: a kickoff correction retires key A when it moves the row to B, a
        # later re-key brings the row back onto A, and A's retirement stays on the row. drop_self_keys is the one
        # function that clears it and scripts/apply_match_channels_patch.py already calls it after every
        # correction; this lane is the one that did not, which is how 26 rows came to call their live key dead.
        drop_self_keys(row)
        moved.append((old, new))

    added = []
    held = []
    ce_by_key = {r.get('match_key'): r for r in ce['matches']}
    for add in (patch.get('centre_additions') or []) if with_untimed_centre else []:
        key = add.get('match_key') or postponed_key(add)
        if not key:
            refused.append((add.get('home_ar') or add.get('date') or '?',
                            'no documented key shape: match_identity mints no key for a %r row with no kickoff'
                            % (add.get('status'),)))
            continue
        if key in ce_by_key:
            skipped.append(key)
            continue
        row = {
            'match_key': key,
            'date': add['date'],
            'kickoff_utc': None,
            'competition_ar': add['competition_ar'],
            'home_ar': add['home_ar'],
            'away_ar': add['away_ar'],
            'home_team_id': int(add['home_team_id']),
            'away_team_id': int(add['away_team_id']),
            'status': add.get('status') or 'finished',
            'score_home': add.get('score_home'),
            'score_away': add.get('score_away'),
            'canon': '|ys:%s|ys:%s' % (add['home_team_id'], add['away_team_id']),
            'source_url': add.get('source_url'),
            'note': add.get('time_note'),
            'kickoff_state': 'time_unread',
            'kickoff_time_unknown': True,
        }
        ce['matches'].append(row)
        ce_by_key[key] = row
        added.append(key)

    if not with_untimed_centre:
        held = [(add.get('match_key') or postponed_key(add) or '<no documented key shape>')
                for add in patch.get('centre_additions') or []]

    if not dry_run:
        save_feed(ch_path, ch, scope={'merged': False, 'by': 'apply_channel_key_repair'})
        if added:
            save_feed(ce_path, ce)
    return dict(moved=len(moved), added=len(added), skipped=len(skipped), refused=refused, moved_list=moved[:3],
                added_keys=added, held=held)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('patch')
    ap.add_argument('--root', default='.')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--with-untimed-centre', action='store_true',
                    help='also add the two centre rows whose fixture has no published kickoff time')
    a = ap.parse_args()
    patch = json.load(open(a.patch, encoding='utf-8'))
    res = apply(patch, a.root, a.dry_run, a.with_untimed_centre)
    print('moved %d | added %d | skipped %d | refused %d' % (res['moved'], res['added'], res['skipped'], len(res['refused'])))
    for o, why in res['refused']:
        print('REFUSED', o, why)
    print('sample moved', res['moved_list'])
    print('added', res['added_keys'])
    print('held (centre additions, needs --with-untimed-centre)', res['held'])
    return 1 if res['refused'] else 0


if __name__ == '__main__':
    sys.exit(main())
