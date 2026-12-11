# The Arabic player-name map

`player_names_ar.json` is the only record of Arabic player names in this repo. Its key is the Latin spelling the
feed prints; its value is the Arabic 365scores prints for the same athlete, with the URL it came from. Nothing here
is transliterated: a name is Arabic when a source states it, and the Latin is published otherwise.

This file is the map's notes because the map's own `note` field is written by `scripts/build_player_names_ar.py` on
every cycle, and a hand-written paragraph there would be overwritten by the next run.

## What the map can hold

The builder reads two inputs: `match_center.json` (the served centre) and `competition_scorers.json`. So the map's
coverage is *the names the feed prints* - scorers, cards, lineups - and not *the names the squads hold*. A team
block carries every squad member, and a club whose players never appear in the centre or the scorer file gets no
records at all. That is a coverage fact, not a spelling rule, and it is what the three zero-resolvable blocks are
(measured 2026-12-11: 0 of the 48 Gangwon FC, 45 Al Sharkeyah-ENPPI and 50 Club Atlético Platense names appear in
either input).

## How a Latin name finds its Arabic

1. The exact key, lower-cased.
2. The folded key: case, accents, punctuation and the letters NFKD does not decompose (`Højbjerg`, `Łukasz`) are
   folded away, so `Julián Quiñones` finds a map keyed `Julian Quinones`. Folding belongs to the lookup alone; the
   Latin published beside the Arabic stays exactly as the source wrote it.
3. Fourteen folded keys in the published map carry two different Arabic names. Those keys are dropped and the exact
   lookup stays the only answer for them: a wrong name is worse than a generated one.

## A fold may not turn one player into another

The map holds **Jobe Bellingham**, Arabic `جوب بيلينغهام`, athlete id 64350505, read from 365scores game 4755335.
That is Jude's brother. Nothing in the map is Jude: `Jude Bellingham` has no record under any spelling, and
`team_blocks/8633.json` carries him as `جودي بيلينغهام` stamped `generated`.

A matcher that reached the brother because the surname matched would put a real player's Arabic on a different real
player - a wrong name where a true one was available, which is the same defect as a generator inventing one. So a
match that is not the exact key has to pass `player_name_guard.same_given_name()`: the given name, folded, must be
the same words on both sides (`jude` is not `jobe`; `pierre emile` is `pierre emile`). The check fails closed - a
name the map does not hold stays exactly as it is.

### Why a threshold on the sound score cannot do this job

The obvious alternative - require the Arabic given name to sound like the Latin one - was measured on this tree and
cannot separate the two cases. `name_pair_score('Jude Bellingham', 'جوب بيلينغهام')` (the brother's Arabic) is
**0.571**, and `name_pair_score('Pierre-Emile Højbjerg', 'بيير اميل هوبيرج')` - a real fold match that must apply -
is **0.533**. The one that must be refused scores higher than the one that must be applied, because a compound given
name is split across two Arabic words. Any threshold above 0.571 refuses Højbjerg; any threshold below it applies the
brother. That is why the check is on the Latin given name and not on the sound score, and why adding a threshold
here later would be a regression, not a tightening.

As shipped, the fold does **not** merge the two Bellinghams (`jude bellingham` and `jobe bellingham` are different
folded keys), so today Jude stays a name the map does not hold and keeps its generated spelling. The check exists
for the shape the defect comes back in: a surname-only, token-subset or fuzzy matcher, where the surname matches and
the given name is the only thing that separates the players. Measured on the same tree: `Jude Bellingham` scores
0.571 against the brother's Arabic on the given-name sound check, and `Pierre-Emile Højbjerg` - a real fold match
that must apply - scores 0.533. No threshold separates those two, which is why the check is on the Latin given name
and not on the sound score.

## The write guard

`player_name_guard.guard_write()` refuses to stamp `generated` on a name the map holds (exact or accepted fold). It
is called by `build_match_details.name_block()`, the one function every team block name goes through, so it is live
at runtime and not only in a rebuild. `scripts/rebuild_team_block_names.py` writes every name through that same
function and exits non-zero if it would leave an owned name stamped `generated`.

A name the map does not hold is not a defect in the writer: it stays `generated`, it is counted, and the count is a
worklist for the map.

## Measured 2026-12-11

Over the 410 blocks in `team_blocks/` (16,004 names carrying both a Latin and an Arabic form):

| | before | after the rebuild |
|---|---|---|
| from the map | 5,605 | 5,623 |
| stamped `generated` | 10,399 | 10,381 |
| of those, no decision in the map | 10,381 | 10,381 |

The rebuild moved 18 names in 9 files. All 18 were folded matches (accents or punctuation), none was an exact key
that the old lookup would have found, and none was invented.

### The third input, the same day

`build_player_names_ar.py` now reads the team pages as a third input (`team_block_names()`): the squad names in
`team_blocks/` that the map does not hold, tied to the Arabic club name the centre prints for that team id, resolved
by the same rule the scorer names use - exactly one Arabic-named athlete at that club. The budget is
`TEAM_SEARCH_BUDGET` (200 a run, `TEAM_SEARCH_BUDGET=0` to stop it), spent on Arab-country names first because those
are the ones the generator gets wrong, in name order so the next run resumes where this one stopped.

First run, 2026-12-11: 60 names searched, 48 resolved from 365scores, map 3,921 -> 3,969 names. The names that came
back are the ones the generator could not produce: `Abdel Rahman Samir` `عبدالرحمن سمير` (the block said
`أبديل راهمان سامير`), `Abderrazak Hamdallah` `عبد الرزاق حمد الله`, `Abdulaziz Al Awardi` `عبد العزيز العويرضي`,
`Abdessamad Ezzalzouli` `عبدالصمد الزلزولي`.

The rebuild then applied 65 block names that the new entries made resolvable:

| | after the fold rebuild | after the third input |
|---|---|---|
| from the map | 5,623 | 5,688 |
| stamped `generated` | 10,381 | 10,316 |
| of those, no decision in the map | 10,381 | 10,316 |

So the two numbers that matter: 48 of the 1,469 Arab-country squad names now come from a source, and 1,421 still
have no decision. At 200 searches a run the lane walks the rest in about seven cycles. `data/player_names_worklist.json`
is the list it walks (1,274 distinct names, 1,566 nodes, each with the club it was seen at).

### Running the builder by hand

`build_player_names_ar.py` is a step inside `.github/workflows/refresh-competition-tables.yml`: a `23 * * * *` cron as
a fallback, a `workflow_run` on `refresh-centre` completing (every ten minutes), and a freshness guard that skips
the build unless the oldest of `competition_standings.json` / `competition_scorers.json` / `player_names_ar.json` is
40+ minutes old. So the map is rebuilt about every 40 minutes, and a manual run is always racing that schedule:
expect the lane to write the file within forty minutes of a hand-run build, and expect `carry_forward()` to put the
hand-run entries back on its next pass. That is not a lost run - it is one cycle of delay.

**When the two copies conflict, do not pick a side by size.** On 2026-12-11 a hand run and a lane run of the same
script wrote the map in the same minute; the hand copy happened to be a strict superset (48 extra names, 0 keys with
a different Arabic), and taking it was right that time. It will be wrong the first time the lane has a fresher feed
and a name the hand copy lacks. The rule is: take the newer build, re-run the builder or the rebuild on the rebased
tree, and let the numbers be computed on the newest inputs instead of merged.

## Are the 10,381 wrong, or merely unrecorded?

A stratified sample of 150 names, drawn proportionally across the 150 files that carry the population (seed
20261211), read as Arabic against the Latin beside it. The test is whether a football fan would see a real player's
name, not whether the spelling matches the map.

| | names | readable | ambiguous | wrong |
|---|---|---|---|---|
| all | 150 | 99 (66%) | 34 (23%) | 17 (11%) |
| non-Arab names | 116 | 90 (78%) | 24 (21%) | 2 (2%) |
| players from an Arab country | 34 | 9 (26%) | 10 (29%) | 15 (44%) |

The split is by where the name comes from, not by league:

* **Readable** - `Takashi Usami` `تاكاشي أوسامي`, `Chanathip Songkrasin` `تشاناثيب سونغكراسين`, `Kevin Chamorro`
  `كيفين تشامورو`. These are unrecorded, not wrong.
* **Ambiguous** - `Luke McCormick` `لوكي مكورميك` (Luke written لوكي), `Aaron Lewis` `أارون ليويس`, `Tom Renaud`
  `توم ريناود`. A reader gets the player; the spelling is a convention nobody checked.
* **Wrong** - `Abdel Rahman Osama` `أبديل راهمان أوساما` (عبد الرحمن أسامة), `Abdulrahman Ghareeb` `أبدولراهمان غاريب`
  (عبد الرحمن غريب), `Khaled Abdelaal` `خالد أبديلال` (خالد عبد العال), `Mohamed Ezz` `محمد إيز` (محمد عز). Every
  one of these is an Arabic name written as if it were a Latin one.

So the answer is both, and the population says which is which: 1,618 of the 10,381 nodes (1,313 distinct Latin
names, 15.6%) are players whose country is an Arab country. That subset is where the generated Arabic is wrong and
where the map can actually resolve a name, so it is the worklist worth building. The other 8,763 are readable
transliterations the map does not hold, and a worklist of all 10,381 would bury the 1,618 that matter.

## Measured on twenty blocks, 2026-12-11 16:05

Twenty blocks drawn at random (seed 20261212) from the 410, each asked the same question: of the names still stamped
`generated`, how many does 365scores state in Arabic for an athlete at that club?

| | names | from the map | generated | source has Arabic | source has none | not askable |
|---|---|---|---|---|---|---|
| 20 blocks | 562 | 226 | 336 | 154 (46%) | 145 | 37 |

Of the 299 that could be asked at all, 52% are names the source already states in Arabic - so the generated Arabic
is not a limit of the source, it is a name nobody asked for. The remaining 145 have no Arabic at 365scores (English
lower leagues, Ecuador U17, Newport, Barrow), and there a transliteration is the only honest answer.

It is not spread evenly, and where it lands matters:

| block | team | names | generated | source has Arabic |
|---|---|---|---|---|
| 8191 | Burnley | 32 | 29 | 29 |
| 8657 | Sheffield United | 27 | 26 | 25 |
| 9847 | Paris Saint-Germain | 24 | 22 | 22 |
| 9911 | Bochum | 31 | 31 | 23 |
| 8462 | Portsmouth | 36 | 22 | 13 |
| 10204 | Brighton & Hove Albion | 30 | 11 | 9 |
| 8633 | Real Madrid | 26 | 6 | 6 |
| 178268 | El Gouna FC | 37 | 6 | 2 |
| 10262 | Newport County | 31 | 29 | 2 |
| 6350 | Barrow | 32 | 30 | 0 |

The big leagues are almost entirely resolvable and the English lower leagues are almost entirely not, which is the
opposite of what "the source has no Arabic for most of them" would have predicted.

And the case the notes were written for: 365scores states **Jude Bellingham as جود بيلينجهام** at Real Madrid. The
map can hold the right Bellingham, and it does once the team page asks for him - the fold guard is what stops that
name from ever being served from his brother's record.

## The three zero-resolvable blocks

`10089` (Club Atlético Platense, Argentina), `164734` (Gangwon FC, Korea) and `101754` (Al Sharkeyah-ENPPI, Egypt)
resolved none of their 63, 61 and 58 generated names. That is not one phenomenon:

* All three squads are absent from both map inputs (0 of 48, 45 and 50 names in `match_center.json` or
  `competition_scorers.json`). The map never saw them, so zero is a coverage number, not a spelling convention.
* `10089` and `164734` are readable - `بريان بوستوس`, `بارك تشيونغ هيو` - so nothing is wrong there today.
* `101754` is an Egyptian squad and its generated Arabic is wrong in the same way as the sample's Arab names:
  `Reda El Sayed` `ريدا إيل سايد` (رضا السيد), `Mohamed Abdelmonem` `محمد أبديلمونيم` (محمد عبد المنعم).

If the map is to own Arab squads, its inputs need squad lists - the team page a block is built from - and not only
the centre and the scorer file. That is a change to `build_player_names_ar.py`, not a spelling rule to teach.
