#!/usr/bin/env python3
"""The previous build's row for this one: the stable source id decides, the folded name is the fallback.

2026-12-10: build_match_table.py looked the previous row up by its Arabic name alone. A source that rewrote a
word (نيوكاسل -> نيوكاسل يونايتد, منتخب السويس -> منتخب السويس بتروجت) made the lookup miss, so three rows lost
their ys_team_id, their crest and their home/away split: the published file went from 8451 to 8438 non-null
values and the build refused to write, correctly, for five hours. The row already carried the id 365scores
prints beside the name (`source_competitor_id`); nothing looked it up.

A name is a label a source can rewrite. The id it prints next to the name is not. So the id is asked first, the
folded name second, and a row that finds neither says so (`carry_missing`) instead of looking like a first build.

One definition, called from every builder that carries a value out of the file it replaces - not a copy per file.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold


def find_prev(rows, source_competitor_id=None, name_ar=None):
    """(row, basis): the row in `rows` that this one replaces, and how it was found.

    basis is 'source_competitor_id', 'name_ar', 'ambiguous', or None when nothing matched. `rows` is the previous
    build's table; a row without `source_competitor_id` is never matched by id, and an empty name never matches.

    Two rows answering to the same key are not a match, they are a question: picking the first would copy one
    team's values onto another and look like a clean carry. That is why 'ambiguous' is a basis of its own - the
    Arabic names repeat (الأهلي, الاتحاد, المصري are clubs in more than one country), so the count is reported
    rather than the first hit taken.
    """
    cid = '' if source_competitor_id is None else str(source_competitor_id).strip()
    if cid:
        by_id = [r for r in rows or [] if str(r.get('source_competitor_id') or '').strip() == cid]
        if len(by_id) == 1:
            return by_id[0], 'source_competitor_id'
        if len(by_id) > 1:
            return None, 'ambiguous'
    if name_ar:
        by_name = [r for r in rows or [] if r.get('name_ar') and ar.same_name(r.get('name_ar'), name_ar)]
        if len(by_name) == 1:
            return by_name[0], 'name_ar'
        if len(by_name) > 1:
            return None, 'ambiguous'
    return None, None


def carry(row, prev_rows, fields):
    """Copy `fields` from the previous row onto `row` when the previous row carries a value.

    Returns (row, basis). When nothing matched, the row is marked `carry_missing` with the reason and no field
    is touched; when more than one previous row matched, it is marked `carry_ambiguous` instead. A row that lost
    its carry, or could not be told apart from another, must be countable - not silent.
    """
    prev, basis = find_prev(prev_rows, row.get('source_competitor_id'), row.get('name_ar'))
    if basis == 'ambiguous':
        # more than one previous row answers to this key: carry nothing and say so, never pick one at random
        row['carry_ambiguous'] = ('more than one row in the previous build carries this key - '
                                  'no value is carried and none is dropped')
        return row, 'ambiguous'
    if not prev:
        row['carry_missing'] = 'no source_competitor_id and no folded name in the previous build'
        return row, None
    # the basis is returned, never written on the row: a bookkeeping field would add one non-null value per row
    # and make the non-null comparison it feeds read as growth.
    for k in fields:
        if prev.get(k) is not None:
            row[k] = prev[k]
    return row, basis
