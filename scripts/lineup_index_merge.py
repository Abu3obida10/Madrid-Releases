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
