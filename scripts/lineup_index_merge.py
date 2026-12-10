#!/usr/bin/env python3
"""Writing one shared index from many lanes: this run's fields, onto the document that is on disk now.

Owner 2026-12-09 (parent): several writers read `lineups_index.json` once, mutate their copy and write the whole
file back, so a run that started before another lane's push writes its older view over the newer one. At 03:17Z the
lineups lane typed six fixtures `not_covered` and recorded `post_whistle_checks` on ten entries; 74 seconds later
the match-details cycle wrote back the copy it had read before that and put the previous entries - and the word
"nothing read" - back on fixtures that had just been read. The same shape is what dropped `state_was` from
`build_match_stats.py`.

The rule this module enforces, in one place so any writer can hold itself to it:

  a key this run did not touch   -> whatever the file says now. Another lane's write during this run is newer than
                                    anything this run could know about it.
  a key this run did touch       -> the file's entry, with the fields this run authored applied on top, and only the
                                    fields it deliberately removed taken away. Everything it does not author
                                    (`post_whistle_checks`, `source_by_side`, a newer `checked_at` from another
                                    lane) survives.
"""


def merge_entries(disk_matches, updates, pops=None):
    """The on-disk entries with this run's authored fields re-applied to the keys it touched.

    `updates` maps a key to the fields this run authored for it; `pops` maps a key to fields it removed on purpose
    (a prediction's own fields when an announced sheet replaced it). Neither input is mutated.
    """
    out = dict(disk_matches or {})
    for key, fields in (updates or {}).items():
        ent = dict(out.get(key) or {})
        ent.update(fields or {})
        for name in (pops or {}).get(key) or []:
            ent.pop(name, None)
        out[key] = ent
    return out


def changed(disk_matches, merged):
    """Which keys the merge actually changed, for a writer that only wants to report what it moved."""
    out = []
    for key, ent in (merged or {}).items():
        if (disk_matches or {}).get(key) != ent:
            out.append(key)
    return sorted(out)


def merge_rows(disk_rows, base_rows, run_rows, key='match_key', carry=()):
    """The same rule for a document whose rows are a list, not a mapping (`match_stats.json`).

    `base_rows` is what this run read, `run_rows` is what it built. A row this run did not touch is the file's row.
    A row it touched keeps every field it did not change - another lane's `state_was` on the same row survives a
    cycle that only moved the score - and the fields it did change are written. A row it dropped on purpose leaves
    the list; a row another lane added during the run stays in it.

    `carry` names fields that survive a rebuild that does not speak about them. A field listed here is kept when the
    built row has no such key at all, and is replaced or removed the moment the built row states one - an explicit
    `[]` is a value and clears it. That is the difference between "this cycle did not ask the question" and "this
    cycle asked it and settled it", and a record that a run never re-derives (a detected disagreement, held until a
    fresh read settles it) needs that difference to survive the merge at all: on 2026-12-10 the 01:34Z build dropped
    `stats_conflicts` from 36 rows and 55 fields, because the rebuilt row no longer named it and the loop below pops
    every field the built row does not carry.
    """
    carry = tuple(carry or ())
    out = {}
    for row in (disk_rows or []):
        k = (row or {}).get(key)
        if k:
            out[k] = dict(row)
    base = {(r or {}).get(key): r for r in (base_rows or []) if (r or {}).get(key)}
    order = []
    for row in (run_rows or []):
        k = (row or {}).get(key)
        if not k:
            continue
        order.append(k)
        was = base.get(k)
        if was is None:
            out[k] = dict(row)                      # a row this run added
            continue
        if row == was:
            out.setdefault(k, dict(row))            # unchanged here: the file's copy is at least as new
            continue
        fresh = dict(out.get(k) or {})
        for field, value in row.items():
            if was.get(field) != value:
                fresh[field] = value
        for field in set(was) - set(row):
            if field in carry:
                continue                            # the built row did not ask about it, so the file's answer stands
            fresh.pop(field, None)
        out[k] = fresh
    for k in [k for k in out if k in base and k not in order]:
        out.pop(k)                                  # this run withdrew the row
    return [out[k] for k in order] + [out[k] for k in sorted(out) if k not in order]
