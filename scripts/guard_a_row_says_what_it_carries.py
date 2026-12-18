#!/usr/bin/env python3
"""A row that carries eleven starters must not say there is no sheet, and its state must match what it carries.

Owner 2026-12-16 (parent 18:49 Cairo): "حارس يمنع رجوعهم... أي صف فيه جانب بـ١١ لاعب وجملته بتقول مفيش تشكيلة، وأي
صف state بيخالف محتواه. من غير الحارس ده أنا بصلّح ٦ صفوف النهاردة و٦ تانيين بكرة. والحارس يطبع الصف بالاسم والمفتاح
مش عدد."

Measured on the published file of 2026-12-16T16:44:45Z, before the restatement landed:
  * five rows from 2026-12-15 said `state: none` with «التشكيلة لسه ما نزلتش» and carried eleven starters on one side;
  * one `not_mapped` row carried the same sentence, although an unmatched fixture is not waiting for a sheet. Owner
    18:55 Cairo: that row says it is unmatched now, and this guard refuses it if it ever borrows the wait sentence.
  * and `counts.both_sides` said 98 while 99 fixtures carried both sides, because one of them said `confirmed`.

The rule is read from the row, never from the word in `state`: a side carries an eleven or it does not.

usage:
    guard_a_row_says_what_it_carries.py                      # expected_lineups.json
    guard_a_row_says_what_it_carries.py --file other.json
exit 0 when every row agrees with itself, exit 1 naming each row that does not.
"""
import argparse
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_LINEUP_AR = 'التشكيلة لسه ما نزلتش'
# the states that assert a shape, and the shape each one asserts
SHAPE_STATES = {'both': 'both', 'confirmed': 'both', 'one_side': 'one_side', 'none': 'none'}
# the states that say why a row has no XI. A row in one of these may not carry an eleven.
# The one wait sentence belongs to the rows that are waiting; an unmatched fixture says it is unmatched (owner 18:55).
NO_XI_STATES = {'none', 'not_mapped', 'read_error', 'not_read', 'read_zero'}


def side_starters(side):
    return len(((side or {}).get('starters')) or [])


def shape_of(row):
    h, a = side_starters((row or {}).get('home')), side_starters((row or {}).get('away'))
    if h >= 11 and a >= 11:
        return 'both'
    if h >= 11 or a >= 11:
        return 'one_side'
    return 'none' if (h == 0 and a == 0) else 'partial'


def problems(row):
    """The reasons this row does not say what it carries. Empty when it agrees with itself."""
    out = []
    state = row.get('state')
    shape = shape_of(row)
    want = SHAPE_STATES.get(state)
    if want is not None and want != shape and shape != 'partial':
        out.append('state %r but the row carries %r' % (state, shape))
    if shape in ('both', 'one_side') and state not in SHAPE_STATES:
        out.append('carries %r but its state is %r, which says there is no sheet' % (shape, state))
    if shape in ('both', 'one_side') and str(row.get('reason_ar') or '').startswith(NO_LINEUP_AR):
        out.append('carries %r and its sentence says there is no sheet' % shape)
    # owner 18:55 Cairo: an unmatched fixture is not waiting for a sheet. The sentence is generated from the state
    # (`not_mapped_reason_ar`), so this can only fire if a row was written beside its state again.
    if state == 'not_mapped' and str(row.get('reason_ar') or '').startswith(NO_LINEUP_AR):
        out.append('state not_mapped with the sentence that means the sheet is late, not that the fixture is unmatched')
    return out


def has_real_position(p):
    """A place on the app's pitch: a number, inside 0-100. Anything else is not a place the screen can draw."""
    return (isinstance(p.get('x'), (int, float)) and not isinstance(p.get('x'), bool) and 0 <= p.get('x') <= 100
            and isinstance(p.get('y'), (int, float)) and not isinstance(p.get('y'), bool) and 0 <= p.get('y') <= 100)


def position_problems(row):
    """Sides that claim field positions they do not carry.

    Owner 2026-12-16 (parent 19:04 Cairo): a side with eleven starters, `has_field_positions: true` and fewer than
    eleven players with coordinates is a row that announces something it does not have - and the screen draws a side
    without coordinates as nothing, so the pitch comes out empty. Measured on the published file of 16:44:45Z: 25
    sides, 22 of them with no coordinate at all, five fixtures with both sides that way.
    """
    out = []
    for side_name in ('home', 'away'):
        side = row.get(side_name) or {}
        starters = side.get('starters') or []
        if len(starters) < 11 or not side.get('has_field_positions'):
            continue
        with_pos = sum(1 for p in starters if has_real_position(p))
        if with_pos < 11:
            out.append('%s claims field positions but %d of %d starter(s) carry an x/y inside 0-100'
                       % (side_name, with_pos, len(starters)))
    return out


def duplicate_problems(row):
    """Two starters on one side carrying the SAME documented player id.

    Owner 2026-12-16 (parent 22:43 Cairo): "للتكرار اقبل نفس المعرّف الموثق داخل نفس المصدر والمباراة، لا تدمج لاعبين
    مختلفين لتطابق اسم عربي ولاتيني." So the identity is the source's own `player_id` and nothing else: two players who
    share a name are two players, and a row that arrived once with an id and once without is not a duplicate this
    guard can prove - it is named below as `unproven` instead, so the case is visible without merging anyone.
    """
    out = []
    for side_name in ('home', 'away'):
        side = row.get(side_name) or {}
        starters = side.get('starters') or []
        ids = [p.get('player_id') for p in starters if p.get('player_id')]
        repeated = sorted({i for i in ids if ids.count(i) > 1})
        if repeated:
            out.append('%s carries the same player id twice: %s'
                       % (side_name, ', '.join(str(i) for i in repeated)))
    return out


def unproven_duplicates(row):
    """Sides where two starters look like one player but no documented id proves it. Named, never merged."""
    out = []
    for side_name in ('home', 'away'):
        side = row.get(side_name) or {}
        starters = side.get('starters') or []
        names = collections.Counter()
        for p in starters:
            for n in {str(p.get('name_ar') or '').strip(), str(p.get('name_latin') or '').strip().lower()}:
                if n:
                    names[n] += 1
        repeated = [n for n, c in names.items() if c > 1]
        if repeated:
            out.append('%s carries a repeated name (%s) with no shared player_id - not merged, not refused'
                       % (side_name, ', '.join(repeated)))
    return out


def check(doc):
    """[(match_key, [problem, ...])] for every row that disagrees with itself."""
    bad = []
    for f in (doc or {}).get('fixtures') or []:
        why = problems(f) + position_problems(f)
        if why:
            bad.append((f.get('match_key'), why))
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=os.path.join(ROOT, 'expected_lineups.json'))
    args = ap.parse_args(argv)
    try:
        with open(args.file, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:38 Cairo): a guard that could not open the file it judges exited 0 here.
        print('::error::row_says_what_it_carries: cannot read %s (%s) - no row is judged this run' % (args.file, e))
        return 3
    # a duplicated player is named and does not stop the publish: the row still says what it carries, and eleven
    # names with one of them twice is ten men on a pitch the screen can still draw. A field that LIES stops the
    # push; a pool that picked the same man twice is a defect to fix, not a reason to freeze every other fixture.
    for f in (doc or {}).get('fixtures') or []:
        for why in duplicate_problems(f) + unproven_duplicates(f):
            print('::warning::row_says_what_it_carries: %s: %s' % (f.get('match_key'), why))
    bad = check(doc)
    if not bad:
        print('row_says_what_it_carries: %d row(s) agree with what they carry'
              % len((doc or {}).get('fixtures') or []))
        return 0
    for key, why in bad:
        print('::error::row_says_what_it_carries: %s: %s' % (key, '; '.join(why)))
    print('::error::row_says_what_it_carries: %d row(s) do not say what they carry' % len(bad))
    return 1


if __name__ == '__main__':
    sys.exit(main())
