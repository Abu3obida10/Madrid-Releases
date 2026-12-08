# 365scores endpoints this repo's data lanes use

Written 2026-12-07 by the standings/scorers lane, after a night of scorer gaps. Every fact below was
checked against a live response; none of it is from memory.

Base: `https://webws.365scores.com`. Common query string: `appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63`.
Send a browser `User-Agent` or the call comes back empty. Paths that appear *inside* a payload (for example
`paging.previousPage`) start with `/` and need the base prefixed before they can be followed.

## Two rules before any call

* **`sportId == 1` is football.** A name is not an identity. `الدوري السعودي` matched the Saudi First
  Division (5502), and `الدوري القطري` resolved to 8435 which was `sportId 8`; the football competition is
  408. Check the id you got, not just the name you searched.
* **`/web/athletes/?athletes=<id>` takes exactly one id.** Pass `a,b,c` and it silently returns `a` only.
  One call per athlete, or you will believe you verified three and have verified one.

## The endpoints

| what | call | what comes back |
|---|---|---|
| league table | `/web/standings/?competitions=<id>` | `standings[].rows[]` with `competitor`, `groupNum`; qualifier rows share the stage and are not group members |
| fixtures by competition | `/web/games/results/?competitions=<id>` | `games[]`, and `paging.previousPage` for older pages |
| fixtures by team | `/web/games/results/?competitors=<teamId>&sportTypeId=1` | the same shape, scoped to one club - this is the reliable locator |
| one match | `/web/game/?gameId=<id>` | `game.members[]`, `game.events[]`, `game.homeCompetitor` / `game.awayCompetitor` (each with `id` and `score`) |
| name -> id | `/web/search/?query=<name>` | `competitions[]`, `competitors[]`, each with `id` and `sportId` |
| one athlete | `/web/athletes/?athletes=<athleteId>` | `athletes[0]` with `name` and `nameForURL` |

## The `gameId` shape

A plain numeric 365 game id, for example `4732605` (Lazio 2-2 Atalanta, 2026-12-06). The number ranges are
per competition and are not contiguous: the same night gave `4734508` for an Eredivisie match and `4905487`
for an FA Cup tie. Never build one from a neighbouring id, and never assume a `match_key` maps to one.

## `playerId` -> player name: the answer to every scorer gap

`game.events[]` where `eventType.id == 1` are goals. Each goal carries:

* `competitorId` - which side the goal counts for
* `gameTime`, `addedTime` - the minute and stoppage
* `playerId` - **matches `game.members[].id`, not `athleteId`**
* `eventType.subTypeName` - `هدف ميداني` (field goal, normal), `ركلة جزاء` (penalty), `هدف ذاتي` (own goal)

`game.members[]` is the roster for that match: `{competitorId, id, athleteId, name, shortName, jerseyNumber, nameForURL}`.
`name` is the Arabic name, `athleteId` is the stable player id, `id` is the match-scoped member id the goal
points at. So the name comes from `members[].name` where `members[].id == events[].playerId`.

Two things this gives for free:

* **Own goals identify themselves.** The member for an own goal belongs to the *other* competitor, and the
  subtype says `هدف ذاتي`. Check `members[].competitorId == events[].competitorId`; when it does not match,
  the row is an own goal for the side that `competitorId` names, and `match_scorers.json` types it `own`.
  Do not credit it to the opponent as a scorer.
* **`athleteId` is the key for the name map.** `/web/athletes/?athletes=<athleteId>` confirms the name but
  carries no match context, so it is a cross-check, not the source.

## Pin the fixture before trusting its events

A right name on the wrong match is worse than a gap. In this order:

1. Team search: `/web/search/`, keep `sportId == 1`, accept name similarity >= 0.85; fall back to the Latin
   form of the feed slug when the Arabic name finds nothing.
2. `/web/games/results/?competitors=<id>` for that club.
3. The game must match the feed fixture on **date and exact final score**. Opponent name is a tiebreak only.
4. Re-check the located game: 365 `homeCompetitor.score`/`awayCompetitor.score` equal to the feed score.
5. Require `members[].competitorId == events[].competitorId` for every goal you are about to use.

Step 3 is what makes this safe: on 2026-12-07 it closed 26 team-sides / 64 missing goals / 18 matches with
zero wrong names, and it is why the two own goals in that set came out typed `own` instead of as the
opponent scoring.

## The day list: the date must be `DD/MM/YYYY`, and an ISO date fails silently

Checked 2026-12-08 by the FotMob-id lane while mapping fixtures that have no FotMob page.

`/web/games/?sports=1&startDate=<date>&endDate=<date>` **ignores an ISO date and serves today instead**. Ask
for `2026-11-29` and you get 139 games, all of them today's; ask for `2026-12-15` and you get the same 139
games again. No error, no warning, no empty result — a plausible payload that is simply the wrong day.

The date it honours is `DD/MM/YYYY`:

```
/web/games/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=63&sports=1&startDate=09/12/2026&endDate=09/12/2026
```

That call returned 136 games for 2026-12-09. Verified against three different dates on the same day. If a
lookup "finds nothing" on this endpoint, check the date format before believing the competition is missing:
a night was lost to it, and every fixture looked like it had no page.

The other params are worth knowing too: `competitions=<id>` filters the day list, and past days can come
back with far more games than today (2026-12-06 returned 448 games, 2026-12-07 returned 136), so do not
treat the size of a payload as a sign the call worked.

## There is no stable per-game URL on the 365 website

`https://www.365scores.com/ar/football/match/<gameId>` redirects (301) to
`https://www.365scores.com/ar/football/league/<gameId>` — a generic league page, not the match, and
`https://www.365scores.com/ar/match/<gameId>` answers 410. Checked 2026-12-08 with two different ids; both
redirects landed on the same 73 KB league page.

So the citation for a 365 game id is the endpoint the app itself reads:

```
https://webws.365scores.com/web/game/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=63&gameId=<id>
```

Do not build a `www.365scores.com` match link from an id. It looks like a citation and is not one.
