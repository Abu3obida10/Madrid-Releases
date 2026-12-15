# One channel is one row: `Al Kass One` resolves to `alkassone`, and `alkassone2` is marked merged

Path: `docs/decisions/alkass-one-alias.md` (owner instruction 2026-12-15 02:25 EET: the decision lives in `docs/decisions/`).

Owner 2026-12-15 (parent, 02:25 EET): `alkassone2` (`Al Kass One`) and `alkassone` (`الكأس 1`, ledger
`Alkass 1`) are two rows for one channel, and the card resolves to the English row, so the card's
frequencies land on a row the app does not draw. Unify them with an explicit alias and record the decision.

## What was wrong

`alkassone` is the real row: `channel_ar` الكأس 1, `ledger_name` Alkass 1, `kind` tv, two sourced lines -
Es'hail-2 26.0E 10770 V (alkass.net/frequencies, cne-eg.com beIN tuning page) and Nilesat 201 7.0W
11919 H (`primary_line`, three sources).

`alkassone2` is a stub a listing lane created on 2026-12-13 from the English label: `kind` discovered,
`satellites` [], `source_count` 0, and the same `name_key` `alkassone`. The card prints `Al Kass One`,
which equals the stub's `channel_ar` exactly and the real row's not at all. On the 2026-12-14 card the row
`Al Kass One` carried 26.0E 12245 V 27500 (Al-Sadd vs Al-Rayyan) and that line was written onto
`alkassone2`, a row with no satellite line. On screen that is a channel with no frequency.

`channel_alias_ar.json` already had the evidence and left it open: `Al Kass One`, status unresolved,
candidates `[alkassone, alkassone2]`.

## The decision

One channel is one row. `Al Kass One` is an alias of `alkassone`, recorded in `alkassone.aliases_ar`
beside `Alkass One` and `Al Kass 1`, and `channel_alias_ar.json` maps the label to `alkassone` with the
method `explicit alias, owner decision 2026-12-15`. `alkassone2` is not deleted: it keeps its row, gains
`merged_into: alkassone`, `merged_at: 2026-12-15` and the reason, and receives no line afterwards.

The card's 12245 V is not silently promoted. `alkassone` already carries 10770 V at the same position from
two recorded sources, so after the alias the card value becomes a disagreement at one position: the
registry keeps its line and records the card reading beside it with proof `listing`. Nothing is overwritten
and nothing is dropped.

Patch: `patch/registry_alias_patch_20261215_alkass.json`.

## Why it matters beyond this channel

Any listing lane that mints a row from a Latin label while the registry already carries the same channel
under its Arabic name creates the same pair. The tell is not a `name_key` collision - the two rows do not
collide here (`alkassone` keeps `الكاس1`, the stub took `alkassone` from the Latin label). The tell is a
`discovered` row with `satellites: []` whose `channel_ar` is the Latin name of a `tv` row that already
carries lines, and whose label sits unresolved in `channel_alias_ar.json` with both rows as candidates.

One more instance exists today: `abudhabisports1` (`Abu Dhabi Sports 1`, discovered, no satellites) beside
`abudhabisports` (`أبو ظبي الرياضية 1`, tv, 26.0E 11805.1 H and 7.3W 11410.9 H). No card read has carried
that label yet, so it has not broken a screen - the patch carries it anyway, marked as the same pair.

The candidate lists in `channel_alias_ar.json` are similarity suggestions and not all of them are pairs:
`Eleven Sports 1` lists `elevensports14k` beside `elevensports1`, and those are two different channels.
Whoever acts on this check decides pair by pair; the stub-plus-lines shape narrows the list, it does not
settle it.
