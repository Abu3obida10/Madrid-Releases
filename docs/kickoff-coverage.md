# What the kickoff gates cover, and what they do not

Owner 2026-12-08. Written after the night that corrected two kickoffs and marked five as not announced, because a
green gate reads as full coverage and this file exists to stop that reading.

## The three things that check a kickoff

1. **The slot table** (`data/kickoff_slots.json`, applied by `scripts/kickoff_policy.py`): a competition's UTC times,
   one rule per kind of round (weekend, midweek), each with the dates it was built for and the page that settled it.
   A time the competition never plays stops being published.
2. **The pins** (`data/kickoff_pins.json`): fixtures settled by hand, each with the page that settled it. A correction
   states a time two pages agree on; a not-announced pin publishes no time at all, and carries `date_window` when the
   organiser published a window instead of a date.
3. **The stats comparison** (`check_stats_follows_centre` in `scripts/feed_gate/validate_feeds.py`): `match_stats` is
   a join, so its key and kickoff must be the centre's for the same fixture. It catches the retired time coming back.

## Which zone a kickoff read was taken in

Every kickoff source carries `source_display_zone` and `source_display_zone_kind`. The zone is the one the clock was
printed in, and the kind says where it came from: `page_zone` when the page itself printed the zone with its clock
("the page prints the kickoff in GMT", "the page states the start in +00:00"), `reader_locale` when the page printed a
bare clock and the reader's locale supplied the zone, `venue` when the source states the venue's own zone. The words
live in `scripts/kickoff_policy.py` (`ZONE_KINDS`), and `zone_kind_from_page_said` reads the kind off what the page
said rather than guessing it. A read whose zone cannot be judged is named by the gate, not given a kind.

## What is still unchecked, in the order it will bite

1. **The date has no gate at all.** The slot table checks the time of day, not the day. A fixture moved from 15 to 17
   December with a legal 20:00Z passes the slot table and passes the stats comparison. What caught the one real case
   (Real Avila v Real Madrid) was a hand pin, not a gate.
2. **A competition with no slot table is unchecked, not verified.** Five have none: كأس الكونفيدرالية, كأس الرابطة
   المصرية, دوري أبطال آسيا للنخبة, كأس الإنتركونتيننتال للأندية, and any cup round. Their rows are confirmed one by
   one or publish no time. `unchecked` in the build line is the count of rows no table judged - it is not a pass.
3. **Rows outside a rule's `applies` window are unchecked.** The winter tables stop on 2027-03-28; a fixture in April
   is outside every rule until the table is rebuilt for summer time.
4. **Played rows are never rewritten by design.** A wrong kickoff on a finished or live row stays wrong.
5. **The stats comparison is keyed on the key.** A stats row whose key exists in the centre but belongs to another
   fixture with the same kickoff would pass. Duplicate keys are checked; the identity behind a key is not.
6. **The join is one-directional.** A stats row with no centre row is an error. A centre row with no stats row is not:
   it is only visible in the coverage ratios, which allow a drop inside a margin.
7. **Nothing checks the fixture itself.** Two clubs, a venue, a competition: the gates say nothing about whether the
   row is the right match.

## The one that matters most: agreement is not correctness

The stats comparison proves two files agree. If the centre is wrong, stats copies it faithfully, both are consistent,
no check goes red, and the user is told the wrong kickoff with a green tick beside it. A comparison gate is green by
construction whenever both sides share the same mistake. Only a source outside both files can catch that, which is
why the row-by-row scan against club and league pages is the real check and the gates are the cheap net around it.

## Round calendars: where a date gate could come from

A date gate needs the dates each round is played. The centre already carries `round_ar` on every row, but it comes
from the same reader as the date, so clustering rows by round inside the centre is circular, and it is also weak:
the centre only holds followed fixtures, so most rounds carry one or two rows (measured 2026-12-08: 29 rounds, most
with a single row, no round spanning more than one day). There is nothing to cluster against.

| Competition | Round calendar available? | Where | Already fetched? |
| --- | --- | --- | --- |
| دوري أبطال أوروبا | yes | one UEFA article holds the whole league phase with dates (6 = 8-9 Dec, 7 = 19-20 Jan, 8 = 27 Jan) | yes - audited row by row 2026-12-08, 21 of 21 correct; no gate, see below |
| الدوري الإسباني | yes | laliga.com jornada pages list each matchday's fixtures with dates (the calendar page itself is JS-only and returns no dates) | no - one page per jornada, 7 requests per cycle for 7 rows |
| الدوري الإنجليزي | yes | premierleague.com/en/fixtures returns one matchweek per fetch, with its window and the day of each fixture | no - 7 requests per cycle for 7 rows |
| الدوري المصري | yes | هالاسكور gives the next three rounds per fetch with each round's window and carries the corrected calendar; كورا بلس holds rounds 1-19 day by day but its 5 August edition is stale | yes - audited 2026-12-08, 30 of 32 confirmed, see below |
| دوري الدرجة الأولى الإنجليزي | no | the EFL fixture list is dated by day, not by round | - |
| كأس ملك إسبانيا | no | single-leg ties, each announced by RFEF on its own date | - |
| دوري أبطال آسيا 2 | no | matchday windows per zone, dates per match | - |

So a date gate is buildable for three competitions (UCL from a page already in hand, LaLiga and the Premier League at
one fetch per round) and not for the other four. **None of the three is built, and the measurement below is why.**
Where it is not buildable the date stays a human check, and that is the honest state - a table invented for a
competition whose rounds are not dated would blank real fixtures.

## Measured 2026-12-08: what a date gate would actually have done

Three competitions were priced before anything was built. None was built.

**دوري أبطال أوروبا: audited, no gate.** One UEFA article carries the whole league phase with its dates (matchdays
1-8). Against it, all 21 future rows were checked one by one: 18 in matchday 6 sit on the right day and the right
time (9 on 8 December, 9 on 9 December, and the two 18:45 CET fixtures on each day matched by name), two matchday 7
rows on 19 and 20 January, one matchday 8 row on 27 January. 21 of 21 correct, 0 caught, 0 falsely rejected. A window
check would therefore have measured a yield of zero, and its ceiling is the reason not to build it: **it cannot catch
an 8 to 9 December swap, because both days sit inside the matchday window.** A one-day swap is the likeliest error
there and the one that reaches the user as a wrong day, so the gate would not protect the thing that matters. The
row-by-row audit is the check that does. Repeat it at the start of each matchweek: read the UEFA matchday page,
compare the day and the time of every future row in that matchday.

**الدوري الإنجليزي and الدوري الإسباني: priced, not built.** Both are one page per round. The Premier League page
returns a single matchweek with its window per fetch, and a LaLiga jornada page carries one matchday. The centre
holds 7 future rows in each, across 7 different rounds, so the cost is 7 requests per league per cycle: **14 requests
per cycle for 14 rows, one request per row.** For a check with the same ceiling as the UCL window (a fixture outside
its round, never a swap inside it) that ratio does not pay for itself. Recorded here so the next person does not
derive it again. Revisit only if a wrong date actually reaches a screen.

**الدوري المصري: the one where the aggregate layer is wrong.** Four sentences, because they are the finding.

1. 30 of the 32 future Egyptian fixtures match an independent calendar (كورا بلس, published 5 August).
2. The 2 that differ are ours that are right: الأهلي × بترول أسيوط on الاثنين 14 ديسمبر at 8:00 مساءً at استاد
   السلام, and المقاولون العرب × أبو قير on 27 ديسمبر at 5:00 مساءً, both confirmed by the clubs association's own
   scheduling announcement, to the hour.
3. The August calendar is stale, and so are كورا سكور and ترانسفرماركت, so this is not one bad page: the whole
   aggregate layer sits behind the league's amendments.
4. هالاسكور is independent of our reader and carries the corrected calendar (round 11 from الاثنين 14 ديسمبر, round
   12 from الثلاثاء 22 ديسمبر), but it publishes a round **window**, not a day per match, so it can support a window
   check and never a day-by-day one.

A date gate built on the August calendar would have marked 2 of 32 rows wrong, and both were right: it would have
deleted two real matches from the user's screen, with no way for him to see why. **A published round calendar is
evidence about the schedule at the moment it was published, not about the schedule now.** Before it is used against
a row, check the organiser's own amendments.

## Two gaps that block every per-match check

**`round_ar` is empty on 18 of the 21 Champions League rows** and filled on the other three. That is a gap in what we
build, not a property of the source: any check keyed on the round has to infer it from the date window instead. Worth
closing in the canon; not worth building a gate around.

**Latin team names are mostly there, but not everywhere.** Of the 168 teams on the 121 future rows, 138 already carry
`names_latin` in the canon. 30 do not: 28 teams are missing from the canon entirely and 2 canon entries (الترجي,
مستقبل المرسى) carry no Latin name. A row-by-row check against a page in Latin script needs that gap closed: roughly
30 lookups, one per team, from the competition's own page or by the id already recorded, not a mapping built from
scratch. **Any such check must match on team id, never on name.** Measured 2026-12-08, a name match reported 6
mismatches where there was 1, and 5 of the 6 were spelling variants of the same club (منتخب السويس بتروجت / م
السويس بتروجيت, أبو قير للأسمدة / ابو قير للاسمدة). A check that cries six times for one real difference is the
disease this file exists to cure.

## Known red at the time of writing

13 tests fail in `tests/test_resolve_365_game_ids.py` on base `9b45594d`, and the same 13 fail with these patches
applied and the centre and stats rebuilt (base: 13 failed / 1552 passed; patched: 13 failed / 1574 passed). They
belong to another lane. Nothing in this document depends on them, and none of them is a kickoff, date or coverage
check.
