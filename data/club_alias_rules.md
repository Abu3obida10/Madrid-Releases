# Club name aliases: what this table does, and what it deliberately leaves out

Owner 2026-12-07. Companion to `club_name_aliases.json`, `scripts/club_aliases.py` and
`tests/test_club_alias_guard.py`.

The table answers one question: which string does the card print for a club. It never
answers "are these two teams the same team". Identity is the team id, always. Every pair
here was measured between the match feed and the standings tables and is scoped to the
competitions where it was seen.

## The three rules

1. **Canonical is the standings spelling.** competition_standings publishes the fuller,
   official form (توتنهام هوتسبر), the feed publishes the short one (توتنهام). The short
   one becomes the alias.
2. **An age-group name is never an alias of a senior club.** فرنسا and فرنسا تحت 17 are
   two teams. Aliasing them puts a senior badge on a U17 fixture, and that is the kind of
   error that survives review because nothing looks broken.
3. **A short name that is a club of its own elsewhere is never aliased globally.** It
   carries `scope`: the competitions where the pair was measured. الأهلي (Egypt) and
   الأهلي طرابلس (Libya) are different clubs and are listed in `do_not_alias`.

## What was excluded, and why

Built from match_center sha 6e5553cee104 (405 rows) against competition_standings (67
competitions), after merging the five duplicate competition keys (الدوري السعودي = دوري
روشن السعودي, دوري أبطال أفريقيا = دوري أبطال إفريقيا, كأس الكونفدرالية = كأس الكونفيدرالية
= CAF Confederation Cup, كأس العالم تحت 17 سنة = كأس العالم تحت 17, دوري الدرجة الأولى
الإنجليزي = تشامبيونز شيب).

- **29 age-group pairs excluded.** France/France U17, Egypt/Egypt U17, Chile/Chile U17 and
  the rest of that competition. Two teams, not two spellings. They are listed under
  `age_group_pairs_excluded` so nobody re-adds them by accident.
- **1 merge forbidden outright:** الأهلي and الأهلي طرابلس. Both names exist in the feed
  and in the same competition standings, and they are two clubs. A name-based
  canonicalisation merges them silently.
- **5 pairs that were marked `needs_review`, now resolved** (see below): الاتحاد/الاتحاد السكندري, سيراميكا/سيراميكا كليوباترا,
  لاكورونيا/ديبورتيفو لاكورونيا, لاسك/لاسك لينز, الهلال/الهلال السوداني. Each is the same
  club in the evidence we have, but each short name is also a club in another competition.
  الهلال is the one to watch: in the African Champions League it is الهلال السوداني, in the
  Saudi league it is a different club. The alias is scoped and flagged.
- **19 entries carry `scope`** because their alias is a strict prefix of the canonical
  name. Outside the scope the alias is not applied.

## Adding a pair

Add it to `club_name_aliases.json` and run `python3 -m unittest tests.test_club_alias_guard`.
The test rejects an age-group mix, a blocked merge, and a prefix alias with no scope. If a
new pair trips the prefix rule, that is the rule working: decide whether the short name is
a different club somewhere, and scope the alias to the competitions where it is not.

## The five review pairs, resolved 2026-12-07

Four are one club inside the competitions named in their `scope`. One is not an alias at all.

| pair | verdict | evidence |
|---|---|---|
| سيراميكا / سيراميكا كليوباترا | confirmed, scoped to the two Egyptian competitions | `team_canon.json` cid `ys:608449` carries **both** spellings in `names_ar`. One id, two spellings, from the feed's own canon. |
| لاكورونيا / ديبورتيفو لاكورونيا | confirmed, scoped to الدوري الإسباني and كأس ملك إسبانيا | one id, `9783`, on every centre row in both; neither table carries a second club with that name. |
| لاسك / لاسك لينز | confirmed, scoped to الدوري النمساوي and دوري أبطال أوروبا | one id, `9977`, in both; the Austrian table has 12 teams on both sides, so the pair is 1:1 inside the competition. |
| الإتحاد / الاتحاد السكندري | confirmed, scoped to الدوري المصري and كأس الرابطة المصرية | one id, `101766`, in both, and no other club called الإتحاد anywhere in the feed. Kept scoped on purpose: a future Saudi الإتحاد must not inherit the alias. |
| الهلال / الهلال السوداني | **rejected**, moved to `do_not_alias` | `team_canon.json` holds three distinct cids named الهلال (`ys:2529`, `ys:102769`, `ys:157194`), and the feed binds two of them inside the same CAF competition: 2026-11-29 الهلال v حوريا carries `2529` (the Saudi club's id, also on الدوري السعودي and دوري أبطال آسيا للنخبة), while 2026-12-05 المغرب الفاسي v الهلال carries `102769`. |

## A scoped alias is now enforced, not documented

`canonical_of(name, doc, competition=None)` applies a scoped alias only when the competition
it is given is inside the entry's `scope`. With no competition it does not apply a scoped
alias at all. Before this change `scope` was a note in the file and a global lookup would
have applied it everywhere, which is the exact failure the scope exists to prevent.
