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
| دوري أبطال أوروبا | yes | UEFA matchday dates (matchday 6: 8-9 Dec; 7: 19-20 Jan; 8: 27 Jan) | yes - read on 2026-12-08 while checking matchday 6 |
| الدوري الإسباني | yes | laliga.com jornada pages list each matchday's fixtures with dates | no - one page per jornada |
| الدوري الإنجليزي | yes | premierleague.com matchweek pages | no - one page per matchweek |
| الدوري المصري | yes, but the obvious source is ours | filgoal/ys publish round dates, and the reader parses the same pages (circular); an outside page per round (halascores, koraplus) is the independent route | no - one page per round |
| دوري الدرجة الأولى الإنجليزي | no | the EFL fixture list is dated by day, not by round | - |
| كأس ملك إسبانيا | no | single-leg ties, each announced by RFEF on its own date | - |
| دوري أبطال آسيا 2 | no | matchday windows per zone, dates per match | - |

So a date gate is buildable for three competitions (UCL from a page already in hand, LaLiga and the Premier League at
one fetch per round) and not for the other four. Where it is not buildable the date stays a human check, and that is
the honest state - a table invented for a competition whose rounds are not dated would blank real fixtures.
