#!/usr/bin/env python3
"""One club, one name: a name that is only spelled differently takes the centre's spelling.

Owner 2026-12-11 (parent): the card, the channels screen and the match document agree on every club (0 of 806 rows
disagree), while match_live.json and match_satellite_verified.json carry their own spelling of the same club - measured
across five published files keyed by team id: 818 teams, 108 of them written more than one way. The centre is the one
source of a name, and a lane that publishes a name it invented is a lane the user reads as a second club.

What this does NOT touch, because the owner said so in the same breath: a name that adds or drops a word is a
different statement, not a different spelling. `الأهلي` and `الأهلي المصري` are two clubs, and `مالي` and
`مالي تحت 17` are two teams. Those are counted and named, never merged - a merge there would put an U17 side on a
senior card.
"""
import re

MARKS = re.compile('[\u064B-\u0652\u0670\u0640]')
SWAP = (('\u0623', '\u0627'), ('\u0625', '\u0627'), ('\u0622', '\u0627'),
        ('\u0649', '\u064A'), ('\u0629', '\u0647'), ('\u0624', '\u0648'), ('\u0626', '\u064A'))


def _tokens(name):
    s = MARKS.sub('', str(name or '')).strip()
    for a, b in SWAP:
        s = s.replace(a, b)
    s = re.sub(r'[^\w\s]', ' ', s)
    return [t for t in re.split(r'\s+', s) if t]


def _edit(a, b):
    """Levenshtein distance, small strings only."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def spelling_variant(a, b, max_edits=2):
    """True when a and b are the same words written two ways. False when one carries a word the other does not.

    Same number of words, and every word pair within two letters of its partner: فرايبورج/فرايبورغ and
    رايو فاليكانو/رايو فاييكانو are one name written twice. الأهلي/الأهلي المصري and مالي/مالي تحت 17 have a different
    number of words, so they are different teams and are never merged here.
    """
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb or len(ta) != len(tb):
        return False
    return all(_edit(x, y) <= max_edits for x, y in zip(ta, tb))


def unify_row(row, centre_row, fields=(('home_ar', 'home_ar'), ('away_ar', 'away_ar'))):
    """Take the centre's spelling for each side of this row when the two are the same name. Returns the fields moved.

    The row keeps its own name when the centre has none, when the two are already the same, and when they differ by a
    word - the last case is reported by the caller rather than changed here.
    """
    moved = []
    for mine, theirs in fields:
        a = str((row or {}).get(mine) or '').strip()
        b = str((centre_row or {}).get(theirs) or '').strip()
        if not a or not b or a == b:
            continue
        if spelling_variant(a, b):
            row[mine] = b
            moved.append({'field': mine, 'was': a, 'now': b, 'rule': 'the same name spelled differently; the centre '
                                                                     'is the only source of a club name'})
    return moved


def unify_rows(rows, centre_by_key, fields=(('home_ar', 'home_ar'), ('away_ar', 'away_ar'))):
    """(number of rows changed, the moves, the names left alone because they differ by a word)."""
    changed, moved, left = 0, [], []
    for row in rows or []:
        c = (centre_by_key or {}).get(row.get('match_key'))
        if not c:
            continue
        m = unify_row(row, c, fields)
        if m:
            changed += 1
            moved.append({'match_key': row.get('match_key'), 'moved': m})
        for mine, theirs in fields:
            a = str(row.get(mine) or '').strip()
            b = str(c.get(theirs) or '').strip()
            if a and b and a != b and not spelling_variant(a, b):
                left.append({'match_key': row.get('match_key'), 'field': mine, 'row': a, 'centre': b,
                             'rule': 'differs by a word, not by spelling: a qualifier is a different team'})
    return changed, moved, left
