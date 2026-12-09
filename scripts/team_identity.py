#!/usr/bin/env python3
"""When are two rows the same club? The rule, in one place.

Owner 2026-12-06 04:05Z, after two false reports in one night: "شالكه x دورتموند" was called a missing fixture while
"شالكه x بوروسيا دورتموند" sat in the file, because the match compared normalized names for equality. Arabic club
names carry optional qualifiers (بوروسيا, ستاد, 29), so equality is the wrong test, and containment alone is the
wrong test in the other direction: "الأهلي" is four clubs, and it must never bind to الأهلي المصري by name.

The order, and nothing else:
  1. both sides carry a source team id -> the ids decide, in both directions
  2. otherwise a name may match only when one name contains the other AND neither name is ambiguous
  3. a name alone is never enough

`ambiguous_names` builds the set in rule 2 from the canon itself: a normalized name that points at more than one cid
is ambiguous, so it can never be the basis of a match. That keeps the list honest - it comes from the data, not from
someone remembering which clubs share a name.
"""
import re
import unicodedata
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold


def norm(s):
    return ar.fold(s, letters=ar.LETTERS_WIDE)


def similar_name(a, b):
    """One name carries the other: دورتموند / بوروسيا دورتموند, بريست / ستاد بريست 29. Never equality of short words."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 3 and short in long_


def same_team(a_name, a_id, b_name, b_id, ambiguous=()):
    a_id, b_id = str(a_id or ''), str(b_id or '')
    if a_id and b_id:
        return a_id == b_id
    na, nb = norm(a_name), norm(b_name)
    if not na or not nb:
        return False
    if na in ambiguous or nb in ambiguous:
        return False
    return similar_name(na, nb)


def ambiguous_names(teams):
    """Normalized names the canon points at more than one team: never a basis for a match."""
    seen = {}
    for t in teams or []:
        cid = t.get('cid')
        if not cid:
            continue
        for f in ('name_ar', 'names_ar'):
            v = t.get(f)
            names = v if isinstance(v, list) else [v]
            for name in names:
                k = norm(name)
                if k:
                    seen.setdefault(k, set()).add(cid)
    return {k for k, v in seen.items() if len(v) > 1}
