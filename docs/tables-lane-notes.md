# Tables lane notes

## Next thing to do in scripts/build_competition_tables.py

**Line 103 keys a competition by its display label instead of its id.** The LINK table names the competition
`('الدوري الإنجليزي | الدرجة الأولى', '1', 'تشامبيونشيب', ...)`, and `competition_display.DISPLAY_AR` now says that
string is an alias whose canonical name is `دوري الدرجة الأولى الإنجليزي`. That is why the file this builder writes
carries both keys for one competition, and why the committed `league_table_map.json` carries the same competition
twice, both pointing at league_id 48.

Owner 2026-12-08 (main): do not fix it in a hurry - it is a builder change with its own blast radius. The direction is
that a competition is keyed by its id and its label is a field, so a rename can never again produce a second entry.

## The rename that produced it

`scripts/competition_display.py` (added 2026-12-08) owns DISPLAY_AR: one name per competition, one owner for the rule.
The served `league_table_map.json` (04:13:43Z) applies it and carries only the canonical key; the committed one
(03:45:08Z) still carries both. Nothing was lost - 406 vs 413 leaf values is the alias entry, not missing content.
