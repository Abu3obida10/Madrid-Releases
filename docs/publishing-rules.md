# Publishing rules for data files

These are the rules this repo's publishers learned the hard way. They apply to every lane that
writes a root data file, not only to the ones that were written first.

## Never use `--allow-shrink` to get past `skipped_regression`

`pub_api.py` refuses a push that would lose a value the live copy carries. The comparison is the SET OF VALUES,
not a count of them (owner 2026-12-07): a value the live copy repeats that the rebuild keeps once is a removed
duplicate, not a loss, and a value that exists nowhere in the rebuild is refused whatever the totals say. Stamps
and `content_sha256` are bookkeeping, not data, and are not compared. That refusal is not an obstacle: it is the
guard telling you the builder dropped a field.

The count it replaced refused a clean canon rebuild on 2026-12-07: `team_canon.json` carried the same
`merged_from` name 14-15 times for 21 teams (278 duplicate list entries), so 746 teams with identical content
read as 3563 values against the live 3845 and could not publish.

Worked example (2026-12-06, `team_stats.json`): a new builder rebuilt each match entry from the
league table, and the push was refused three times, dropping 1,238, then 235, then 229 values. The
missing values turned out to be `head_to_head` - a block the builder never produced because it
constructed the entry from scratch. The fix was to start from the previous entry and update it, not
to open the door with `--allow-shrink`. After the fix the difference was zero and the push went
through with the guard still armed.

Rules that follow from it:

* Start a rebuilt entry from the previous entry (`rec = dict(old)`), then overwrite the fields the
  new source actually provides. Anything a colleague adds later then survives the rebuild.
* A `None` from a source must never overwrite a value an earlier read proved. Filter the update, not
  the whole entry.
* Carry forward what the new source cannot give (squad, form, top scorers, possession) keyed by the
  team id, so a different team never inherits another team's numbers.
* If the guard refuses a push, diff the two files before touching anything: flatten both to
  `path -> value` for non-null leaves and look at the lost paths. That is how `head_to_head` was
  found in one step.

## A new root data file must be registered in the same commit

`scripts/make_state.py` exits when a root data file has no `MAIN` entry, which fails the cycle-stamp
Action for the whole team. Add the entry (`"<file>": "<collection key>"`) in the commit that first
publishes the file. There is no fallback by design: a guessed collection key would hide the next
unregistered file.

## Never run `build_channels.py`

It reads five curation files that were lost with the sandbox. The published `match_channels.json` is
more correct than anything the builder can produce without them.

## A field the app renders must be in the file

`team_crests.json` had 695 crests and the app still showed empty squares, because no app-facing file
carried a crest field. If the app needs a value to render something, that value belongs in the data
file, with `null` (never a placeholder string) when it is unknown.

## A stated value is the value; a measurement is a measurement

A number in a served file is the value the publisher states. A transponder-centre measurement is a different
fact, recorded as a measurement, and never written into the field the app prints as the number a viewer types.

`dubaisports2` is the case that taught us this. The channel states 12418 H on 7.3W and 12130 V on 26E, and those
are the integers the registry holds. The transponder listings print centres of 12417.7 and 12131.2 for the same
two transponders. Both numbers were in the data, the stored integer was right, and the source string was what
put a decimal in front of a viewer: a card reading the measurement prints a frequency no receiver accepts as
typed. So the registry keeps the stated integer in `frequency`, keeps the measured centre beside it, and names
which one it is - `frequency_tune` where the publisher states an integer, `frequency_note` where a listing
disagrees.

Two consequences for anyone writing these files:

- Never compute a stated value. Rounding a centre picks the neighbouring integer on 7 of the 21 lines where we
  hold a stated one, so a computed tune is a plausible number that is wrong.
- Where a line has only a measurement and no stated value, write the measurement and say that it is one. Do not
  invent an integer, and do not present the measurement as the value.

## A channel field carries the brand; an English descriptor sits beside it

Some feed names arrive with an English parenthetical describing the platform: «TIME Sport (free terrestrial, Egypt)».
That is not a name. It is a descriptor, and on an Arabic screen it prints exactly as it arrived.

The published channel field carries the brand only. The descriptor moves to its own field so nothing is lost:
`channel_descriptor` on the match_channels pair or broadcast row, and `channel_descriptors` on the centre row,
keyed by the brand (one map, because a row can carry two channels and either can have one).

The strip runs at publish time in `strip_channel_descriptors`, not only in the source, because `apply_channels`
only fills empty fields: a name that reached the published file once stays there however the source is corrected.
A registry lookup tries the brand first and then the name as the source spelled it, so a line keyed on the full
string still resolves.

An Arabic parenthetical stays part of the name. «الوطنية (بث أرضي)» is its own terrestrial feed in the registry
beside الوطنية 1 and الوطنية 2; stripping it would put three different channels on one display name. A brand with
no Arabic form is never translated: StarzPlay and STC TV stay as they are.

## One owner per root data file: the channel lane's contract

`match_channels.json` has exactly one writer: `scripts/refresh_channels.py`, run by the
`refresh-channels` Action and by the publisher's cycle. Nobody else writes it - not a hand edit, not
a second builder, not a helper script that "just fills one field".

The channel-name layer is downstream of it and owned separately:

| file | owner | produced by |
| --- | --- | --- |
| `match_channels.json` | the publisher | `scripts/refresh_channels.py` |
| `channel_alias_ar.json` | the channel layer | `scripts/build_match_sat_verified.py` |
| `match_satellite_verified.json` | the channel layer | `scripts/build_match_sat_verified.py` |
| `channel_sat_map.json`, `satellites.json`, `sat_frequencies.json` | the channel layer | `scripts/build_sat_data.py` from `sat_raw/<position>.json` |
| `sat_raw/<position>.json` | the channel layer | KingOfSat captures |

Order in one cycle: `refresh_channels.py` writes `match_channels.json`, then - in the same process -
calls `build_match_sat_verified.main()`, which rewrites the alias file and the per-match verified
satellite file from what was just written. Do not run these two in parallel: the alias layer is a
function of the channel file, and a second writer only produces a file that is correct for a few
seconds.

`channel_state` (`announced` / `none` / `not_yet`) and `channel_kind` (`tv` / `app` / `web`) are
computed inside `refresh_channels.py` (`channel_state_of`) and `build_match_sat_verified.py`
respectively, before the write, never patched afterwards. `channel_state` describes the channel only;
`status` / `status_ar` stay the kickoff time and must never stand in for it.

`build_sat_data.py` needs the KingOfSat captures and is therefore not part of the hourly cycle: it
runs when a capture is added, and its output is committed with the capture.

## Who writes what (channel chain), and in which order

| file | writer | readers |
| --- | --- | --- |
| `match_channels.json` | **publisher only**, through `scripts/refresh_channels.py` (one process, one write chain) | the app, every downstream builder |
| `channel_ys_layer.json` | **channels lane** (`ys_channel_layer.py` fetch mode) | the publisher, which applies it inside `refresh_channels.py` |
| `channel_listing_layer.json` | **channels lane** (`channel_listing_layer.py` fetch mode) | the publisher, which applies it inside `refresh_channels.py` |
| `channel_alias_ar.json`, `match_satellite_verified.json` | `build_match_sat_verified.py`, called by `refresh_channels.py` after the write | satellite lane |
| `channel_sat_map.json`, `satellites.json`, `sat_frequencies.json` | channels lane | app |

The publisher never hand-writes `channel_ys_layer.json`, `channel_alias_ar.json` or `channel_sat_map.json`.

Order inside `refresh_channels.py` (load-bearing, do not reorder):

1. refresh the daily table into the feed;
2. `channel_state` and `channel_kind` on every row **before** the write (no separate post-processing script:
   the file has one writer, so a field the app branches on is computed here);
3. write `match_channels.json`;
4. apply the ys channel layer (`ys_channel_layer.apply_layer`) - after the refresh, or the refresh erases it;
4b. fetch and apply the second listing layer (`channel_listing_layer.maybe_fetch_in_cycle` then `apply_layer`) -
   one GET of the live-feed.net TV guide per round, 30 minutes apart. goal.com/ar keeps the value when the two
   disagree: the guide's value is added as a later pair and both values land in `broadcast_conflict`;

   **Two sources naming two platforms for one match is not a conflict.** goal.com/ar still owns the `channel`
   field; the row also carries `platforms` - every channel named for that match, each with the source that named
   it - for a detail pane to read. `broadcast_conflict` keeps the evidence (`status: both kept: different
   platforms`). Do not mark these rows unresolved and do not drop the second platform: StarzPlay and Shasha are
   both right about the same match.

   **The guide renders times in UTC+3, Cairo is UTC+2.** Normalise kickoff as page time minus 3 hours
   (`kickoff_utc`); normalising it as Cairo time shifts every row by an hour and the join silently misses.
5. fill `channel_kind` on the pairs the layer just added;
6. `build_match_sat_verified.main()` in the same process;
7. publish.

A cycle that runs these steps in any other order can publish a file with the layer missing or with a pair whose
kind is null. `run_channels.sh` keeps an explicit `ys_channel_layer.py --apply` line after the refresh as a
visible safety net; it is idempotent and prints `applied: 0 rows` when the in-process step already merged it.

## The live lane has two URLs, and only one of them is live

`live_ticks.json` is served by two different routes on the worker, and they do not agree:

* `https://madrid-live.mostafahassan1582000.workers.dev/live_ticks.json` - the live route. It is
  generated per request, so `generated_utc` moves on every call and a match appears in it as soon as
  it is being ticked. **This is the URL to read.** `scripts/live_from_lane.py` already uses it.
* `https://madrid-live.mostafahassan1582000.workers.dev/v1/file/live_ticks.json` - a cached copy.
  Measured 2026-12-06 11:24Z: the live route returned `generated_utc 11:24:00Z`, 99 matches and one
  `LIVE` row (sc-heerenveen x sc-cambuur-leeuwarden, minute 6); this route still returned
  `generated_utc 10:35:10Z`, 98 matches and no `LIVE` row. Reading it makes a working lane look
  frozen, which is exactly the false alarm it produced that morning.

The copy of `live_ticks.json` in this repo is a **mirror** of the live route, written by
`live-lane-mirror` (cron `*/5`, which GitHub fires about once an hour here - see below). Expect the
repo copy to run up to an hour behind the worker. It is a mirror, never the current state of the
lane, and a stale mirror is not a broken lane.

The file's shape, as of 2026-12-06: `schema`, `generated_utc`, `stale_ms`, `paused`, `matches`.
`matches` is a **dict** keyed `date|time|slug|slug`, not a list. `updated_at` is no longer emitted;
`generated_utc` is the stamp. Nothing in this repo reads `updated_at` from this file.

## A stale read looks exactly like a broken publish

Measured 2026-12-07, 03:53 to 03:57, after `match_stats.json` was rekeyed and the verifier reported the worker still
serving the old bytes. Three separate surfaces told the same lie, and each one has a different fix.

**`x-published-at` is the file's own stamp, not the moment the worker fetched it.** `/v1/file/match_stats.json`
answered `x-published-at: 2026-12-07T00:59:41Z` before the change and the same header after it, while the bytes went
from `fa7855a4` to `4206d11d`. The header mirrors the file's `updated_at`/`cycle_at`, so a commit that does not touch
the stamp looks stale forever. `x-cycle-at` is the same field. Neither can answer "is this the file I just pushed".

**The cache is per file, not per URL, so a cache-busting query does nothing.** `cache-control: public, max-age=60`,
and `?cb=<random>` returns the same cached body. Between 03:53:45 and 03:56:39 both the verifier and this lane read the
pre-push bytes from that window, and the fix had in fact been served the whole time.

**`/v1/files` can name a file `repo_missing` while `/v1/file/<name>` serves it correctly.** On 2026-12-07 03:57 the
listing reported five (`channel_merge_log.json`, `channels_frequencies.json`, `lineups_index.json`, `news.json`,
`team_blocks_index.json`), and every one of them answered 200 with a sha256 identical to `git show origin/main:<file>`.
The listing is a diagnostic; the file route is the truth.

The only reliable freshness test:

```
curl -sS https://madrid-live.mostafahassan1582000.workers.dev/v1/file/<name>.json | sha256sum
git show <commit>:<name> | sha256sum
```

and pull it after the cache has aged out (about two minutes, measured 2026-12-07: a new root name answered unknown_file at +20s, +50s and +80s and 200 at about +110s; a deleted name kept answering 200 for 90s and was 404 by 4 minutes), not in the seconds after the push. If the two shas match,
the publish landed, whatever the headers say.

What this is not: there is no publish job to wait for. The worker reads the repo on demand (`x-source: repo-fresh`) and
serves the root file it finds, so a commit to a served data file reaches the app in about two minutes (see the measurement above).

**Serving is not the same as registering.** The worker keeps its own list of servable names, and a file it has never
heard of answers `{"ok":false,"error":"unknown_file"}` (35 bytes) - which is what `match_details_index.json` and every
path under `lineups/` return today, while `lineups_index.json` itself is served. `file_manifest_guard.py` compares the
repo against that list and cannot see the difference: the listing names `lineups_index.json`, so the guard is green
while the 266 files the index points at are unreachable. A directory of files needs a worker-side entry, not a commit.

**The guard that exists to catch this cannot.** `scripts/file_manifest_guard.py` asks the worker for its list of
servable names and compares that with the files in the repo. A name on the list satisfies it. So `lineups_index.json`
counts as served while the 266 files it points at are unreachable, and the guard reports 59 of 59, every cycle. It
enforces presence, not reachability: an index that resolves to nothing passes it, and its own failure message ("add
to __LV_FILES in worker.js") shows that obeying it means editing the list it checks. A guard that can only be
satisfied by editing the list it reads agrees with itself. The invariant it should carry is "every file an index
points at is fetchable and matches the repo", or at least "a registered directory answers with a real file".

## A scheduled workflow fires about once an hour here, whatever its cron says

Measured 2026-12-06 across this repo's workflows: `live-lane-mirror` (`*/5`), `refresh-stats`
(`17,47 * * * *`), `refresh-satellite` (`13,43 * * * *`) and `kickoff-map` (`37 * * * *`) all fired
at roughly 50-60 minute intervals, all with `event: schedule`. Every workflow is `active`; GitHub's
scheduler is collapsing them, so a `*/5` cron buys nothing over an hourly one in this repo.

Consequence: a lane that must be fresh every few minutes cannot rely on its own cron. The app reads
the worker directly for live data, so the repo mirror lagging by an hour does not reach the user -
but do not read the repo copy as the current state of the lane, and do not treat a stale repo copy
as a broken lane.

## A finished fixture's score is re-read, and the reader is not a second writer

`match_center.json` has one writer (`scripts/build_match_center.py`). A score that was never read - because
the fixture entered the list after its matchday, or the live window closed before the lane saw it - is not
filled by a second script editing the file. `scripts/backfill_scores.py` reads the source pages and writes
`data/score_backfill.json`; the builder applies it (`load_score_backfill` / `apply_score_backfill`).

The rules that reader keeps, and that the builder enforces again on the way in:

* a row that already carries a score is never touched;
* a postponed, cancelled or abandoned fixture is never filled;
* a score with no page URL and read time is not written at all, and the builder drops any row that has one
  of the two missing;
* two sources that disagree leave the fixture open - in the file and in the report - instead of being
  averaged or picked;
* a filled score does not claim the goals: an empty `scorers` object becomes `null` (genuinely unknown), so a
  2-2 never reaches the card with no goalscorer under it.

`data/score_backfill.json` is the reader's report as well as its output: `rows` are the fills, `open` is every
fixture it could not confirm with the reason, and `competitions` is the before-count per competition, so the
next run can be read without re-deriving the numbers.

## Freshness: the cron is not what keeps this fresh

Measured on 2026-12-07 from the run list, not from the workflow files. `refresh-centre`'s cron asks for `*/10`, and its
scheduled fires land about 50 minutes apart (2026-12-06T23:17Z, 2026-12-07T00:08Z), so the scheduler is landing roughly
one in five.

What actually keeps the file fresh is pushes: in the same two-hour window the lane ran 20 times, 4 of them scheduled and
the rest triggered by a push or by another workflow finishing. The centre has therefore been about six minutes old all
night, on the strength of our own commits.

The consequence, recorded as it is rather than fixed: on a quiet night with no commits, freshness falls back to the
scheduled ~50 minutes, and the live lane is the one that would go stale first. A cron in this repo is a request, not a
promise.

## Filling a scorer gap: the 365 game endpoint

Recorded 2026-12-07 because it is the endpoint that fills any future scorer gap, not just tonight's 64.

`https://webws.365scores.com/web/game/?appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63&gameId=<gameId>`

`game.events[]` where `eventType.id == 1` are goals. Each carries `competitorId`, `gameTime`, `addedTime`, `playerId`
and `eventType.subTypeName` (`هدف ميداني` field goal, `ركلة جزاء` penalty, `هدف ذاتي` own goal). `playerId` matches
`game.members[].id`, **not** `athleteId`; that member object gives the Arabic `name`, the `athleteId` and the URL name.

The rules that keep it honest, and each one exists because it could otherwise put a wrong name on a goal:

* the fixture is pinned by team search on `sportId == 1`, then by date **and exact final score**; opponent name is a
  tiebreak only;
* a goal's member must belong to the scoring competitor, or it is not a goal for that side - the two mismatches found
  were genuine own goals and were typed `own` rather than given the opponent's name as the scorer;
* Latin only when 365 has no Arabic name for the player, with the `athleteId` kept so a later source can resolve it;
* a goal that is not on 365 keeps a null type, because null is unknown and unknown is allowed.

One imprecision to fix next time somebody touches the scorer vocabulary: a goal filled from a game page is written with
`state: live_ticks_365`, which is the nearest existing value but not the true one - the goal was read from the finished
game page, not from a live tick. `page_read_365` belongs in the vocabulary for exactly this. It is not urgent because the
row carries the whole provenance itself (`source`, `url`, `athlete_id`, `sub_type_365`, `verified_by`), so the state is not
the only thing saying where the goal came from.

## An open question: a source correcting a value we already hold

`apply_channels` fills only what is empty. So does most of the centre merge. That is deliberate - it is what keeps a
rebuild from erasing a value somebody verified - but it has a consequence nobody wrote down until 2026-12-07: a value
we have already filled is frozen at whatever it held the first time, and a source that later says otherwise cannot
correct it. Only an empty field can be filled, and only a pass that runs after the merge (like the channel-descriptor
strip) can override one.

Found the hard way, not by reading: the source said «TIME Sport», the rebuild came back byte-identical with
«TIME Sport (free terrestrial, Egypt)» still in it, because the published value was non-empty and the fill rule kept it.
The visible symptom was a wrong channel name; the same freeze applies to a score, a kickoff, a competition, a venue.

Recorded as a question, not a task, because each answer costs something:

* **last writer wins, older value kept as history** - corrections land by themselves, but a bad source read overwrites a
  good verified value and the card shows it until somebody notices;
* **a source-priority order** - corrections land only from a source ranked above the one that filled the field, so the
  ranking has to be written down and kept honest per field;
* **a manual correction file that outranks both** - `data/channel_corrections.json` is already a small version of this
  for the centre, and it works, but every correction becomes a hand-written row that must be re-verified when the
  source changes again.

Not implemented. The next time a score or a kickoff looks wrong and the source plainly says otherwise, this is why.

## Two things to fix, recorded rather than done

`match_scorers.json`'s own `updated` field read `2026-12-05T22:18:19Z` while the file was published at `00:49Z`: the
stamp inside the file does not move with the publish. A file that lies about its own age is worse than one with no stamp,
because a reader trusts it.

On the 244 finished keys the coverage baseline was measured on, both-sides scorers went 125 -> 127 and one-side went
98 -> 107 while the empty band fell 21 -> 10. The empty band falling is the win; the one-sided band growing by 9 is what
happens when a source reports the goals for one side of a match and not the other. Not a regression, and worth knowing
before anyone reads the totals as a single number.

## The platform invariant on match_channels broadcasts

`channel_merge.py` refuses to publish a file whose platform **value** count falls below 216, and refuses one
whose counts do not close: entries must equal value plus null. An entry may be added with no platform - a
channel the lane knows about but cannot place yet - and that is not a regression. A platform the file already
carried disappearing is.

The rule this replaced counted nulls and refused any growth over a baseline number recorded by an older run. It
was wrong twice over. It punished the lane for adding an incomplete row, which is the ordinary way a new channel
enters the file. And because the baseline lived in an older commit rather than in the file's own arithmetic, it
went stale: six rows were added without a platform on 7 December and every run afterwards was refused, so the
served file stopped updating at 00:14 while each run reported a healthy refusal. A guard that compares today's
candidate against history can drift out of date and freeze the lane. A property of the file cannot.

## Answering it for a team id: the correction file, and why the key moves with the id

Owner 2026-12-07 06:46Z settled the question above for the one field where a wrong value puts a wrong crest on a
fixture: publishing null instead of a wrong id is correct when the choice is between null and a guess, and it is not
correct when a source resolves the question. The refusal path in `build_match_center` stays exactly as it is, and
`data/team_id_corrections.json` is the exception. `scripts/apply_team_id_correction.py` applies it. That is the third
of the three options above - a hand-written correction row - and it is chosen because it is the only one that cannot
let a bad read silently overwrite a verified value.

An entry carries three things, and if any of them cannot be established no entry is written and the null stays:

* **the page that shows the club.** For `2026-11-29|19:00|ys:102769|ys:164919` that is the ysscores canonical slug
  `Al-Hilal-Club-(Omdurman)`, whose page header reads الهلال - السودان and whose fixture list carries
  `Al-Hilal-Club-(Omdurman)-vs-Horoya-AC`; `ys:2529`'s canonical slug is `Al-Hilal-SFC`, its header reads
  الهلال - السعودية, and its page does not mention Horoya at all. The 365 game page for the same fixture names the
  home side الهلال السوداني. A canonical slug is authored by the site, not by us, so it carries weight even where the
  visible title is generic.
* **the canon it corrects, on the `match_channels` row as well as the centre row.** The canon is copied from
  `match_channels` into `match_center` on every build and `fill_centre_team_ids` reads it back, so patching only the
  centre is undone within ten minutes. That is what made this a code change rather than an edit.
* **the stats key the app will compute.** Binding the id alone leaves the stats row on the old key, and the app builds
  StatsBook.key from the centre's two team ids, so the card gets a crest with no stats. The row is rekeyed in the same
  change, and the retired key stays in `rekeyed_from` and `key_map`.

Where the existing key names a different club the entry is a correction, not a fill, and the row says so in
`team_id_note`, with the page on `<side>_team_id_source`. The applier refuses to touch a row whose state is not the
one the entry says it is correcting, so a second run changes nothing and a row that moved under us stops that entry
instead of being overwritten. Each entry is applied whole or not at all, and a refused entry does not stop the ones
after it: a drifted row is a finding to report, not a reason to abandon the rest. The other 45 bindings the matcher holds were not taken: their only support is that two
served files agree, no page names the club, and none of them moves a stats key.

## A refusal gets one retry with a browser user agent before it becomes a limitation

Owner 2026-12-07 06:48Z, after the ysscores pages: "a 403 to one client is not a 403 to all", and it became a
limitation in the record only because nobody retried with a different client. Two reads a minute apart on the same
URLs: the matcher got 403 behind a Cloudflare challenge at 04:46Z and wrote it down as a page that could not be read;
a plain fetch with a browser user agent got 200 at 04:47Z, with the canonical link, the country header and the
fixture list.

So when a source refuses a lane, retry once with a browser user agent before the refusal is recorded as a source
limitation, and record the limitation with the client that hit it and the minute it was hit. A limitation carried
into the record outlives the condition that caused it, and the next person reads it as a fact about the source.

## A push that rebases proves it kept the fields the commit set

Owner 2026-12-07 07:34Z, after a push of two home_team_id fills went out empty: "A push that rebases and silently
drops a field is the same class of failure as everything we chased this morning... make it mechanical."

The publish path fetches, rebases onto main and amends, and a rebase resolves a conflict by taking one side. On
2026-12-07 it took the incoming centre rebuild's side of the hunk carrying two home_team_id fills, so the committed
file said `home_team_id_source: canon ys:101919` with an empty id while the working tree was right. Only a person
re-reading the committed file caught it.

So every push runs `scripts/push_guard.py`. `--snapshot` before the fetch records each leaf field the commit changed
relative to its parent, keyed by the row's own id so the row is found again after a key move; `--verify` after the
rebase compares the tree against that snapshot and exits 1, listing every lost field, instead of pushing the merged
result. A field the commit removed is recorded as absent, so a rebase cannot bring a stale note back either.
`state.json` is excluded because make_state rewrites it after the rebase.

## The gate does not count a postponed, cancelled or abandoned fixture as a missing score

Owner 2026-12-07 07:38Z: "a postponed, cancelled or abandoned fixture legitimately has no score, so counting it as an
error is the gate reporting a permanent false positive, and a gate that cries about rows nobody can fix is how a real
error gets ignored. So the fifth change goes in, but it goes in named."

`past_match_without_score` now exempts a past row whose status is exactly `postponed`, `cancelled` or `canceled`
(the two spellings) or `abandoned`. Nothing wider: a null status, an empty status, any other value and any
capitalisation are still counted, because those are rows a lane can fix or wrote wrongly. The exemption is for a
fixture that cannot have a score, not a loosening of the check.

## Team country gate

`scripts/team_country_gate.py` answers one question the rest of the gate cannot: does each bound team id
carry a country its competition can have. It reads two data files, `team_country.json` (ys id to country,
harvested once from each club's own ysscores page h1, with the url and h1 kept on every entry) and
`competition_country.json` (each competition's kind and country, plus foreign countries that legitimately
enter it, declared by hand so a defect cannot vote on its own verdict). It is name-blind on purpose: the
shared-Arabic-name check cannot see a single-name club bound to the wrong country, which is how الوحدة v
النجمة carried two foreign ids.

It fails on a mismatch, on an id with no country, on a side with no id and no canon at all (the fill cannot
repair that, so it is a hard failure by design), and on an undeclared competition. `team_country_gate.baseline`
holds the failures that existed when it was wired in, one `kind|match_key|side` per line: a failure not in the
file fails the run, and a line that no longer fails also fails the run. Never add a line to silence a new
failure; delete a line when its row is fixed.

## Two served indexes name files the worker does not serve

`lineups_index.json` and `team_blocks_index.json` are served and parse. Between them they name 676 files that the
worker answers 404 for: 266 under `lineups/` and 410 under `team_blocks/`. The files exist in the repo; the worker's
served set holds root names only, so every one of them is unreachable by the app.

Nothing reads them today. The app fetches match_center, live_ticks, match_stats, channels_frequencies, news,
player_names_ar, open-meteo and crests, and nothing under either directory; the only reader of the two indexes
anywhere is a unit test parsing local fixtures. So this is invisible to a screen and visible only to a check.

Owner: the match-detail screen, which does not exist yet. Removal condition: the moment a screen reads `lineups/`
or `team_blocks/`, those paths are registered with the worker first, and the corresponding lines come out of
`scripts/served_refs_guard.baseline` in the same change.

The exception lives in that file, next to its reason, and the guard carries it the way `team_country_gate.baseline`
carries its known failures: `scripts/served_refs_guard.py` walks every reference a published file makes to another
file and compares it with what the worker serves. A reference that is not in the baseline fails the run, and so does
a baseline line that no longer applies. Never add a line to silence a new gap; delete the line when its file is
served or the reference goes away.

One thing this taught: a provenance label is not a reference. `match_satellite_verified.json` used to carry
`channel_id_source: "channel_id_map.json"`, naming a file the app never fetches, and the guard could only guess.
The label is now `channel_id_map`, without the extension, so the data says what it means and the guard does not
need an exception for it.

## A lane publishes only what it changed, and only from current main

Two lanes can be in flight over the same tree. The lane that loses the push race is fine, because a lost push is
rejected. The lane that wins while holding a stale checkout is the dangerous one: its push succeeds, its files
parse, the row counts are right, and `push_verify` compares the commit to the bytes its own builder wrote and finds
them equal, because they are - the builder's base was the stale thing. That is how a 407-row `match_center.json`
was replaced by a 165-row one on 2026-12-07, with a valid file and a fresh stamp.

`scripts/stage_guard.py` closes it without an ownership list, because a list of files per lane would rot the moment
a new published file appears. The rule is a property of the run, not of the lane: a lane may publish only files
whose content it changed during its own run, and its commit must sit on current `origin/main`.

    stage_guard.py --snapshot              after checkout, before the build
    stage_guard.py --check                 after git add, before git commit (the pre-commit hook runs this too)
    stage_guard.py --check-commit [REV]    after the commit, before the push

A file that differs from `origin/main` but that this run never touched was already different when the run started:
it is somebody else's newer bytes about to be overwritten, and the guard refuses it. A commit that is not built on
current `origin/main` is refused whole, because a stale base poisons every whole-file rebuild in it, not one file.

The two failure kinds are kept apart on purpose. A **finding** exits 1 and stops the lane. A guard that cannot do
its job - no snapshot, an unreadable file, a git command that failed - prints `INTERNAL ERROR` and exits 0, because
a bug in the guard must not be able to take out a lane that feeds the card. The run output always says which of the
two happened.

A lane that runs a reset-and-rebuild retry loop treats a refusal as what it is, a lost race: the check runs inside
the same `if` as the push, so a refusal falls through to the next iteration, which resets to the new main and
rebuilds. A refusal is never a reason to retry the same commit.

What it does not cover: a file that was current at checkout and goes stale *during* the run. That is the race, and
rebuild-on-race is what covers it - reset to the new base and rebuild, never merge two whole-file rebuilds. The
snapshot rule catches a stale checkout, not a stale run.

## The direction: one writer that cannot skip the stamp

A stamp is only worth reading if every writer moves it, and today they do not: each script sets its own, so a
direct edit, a hand recovery or a patcher that carries the old field publishes bytes that lie about their age. On
2026-12-07 that was not an exception - seven served files were carrying a stamp older than their own content, and
two of them were the ones the gate caught first.

The direction is that every writer of a published file goes through one helper that stamps the write, so a script
cannot publish bytes without moving the stamp. `scripts/publish_stamp.py` is that helper and
`scripts/restamp.py` is the repair for whatever gets past it - a hand edit, a recovery that puts older bytes back,
a lane that writes a file outside the helper. Until the helper is the only writer, the gate carries the catch:
`stamp_frozen` when the bytes moved and the stamp stood still, `stamp_ahead` when the stamp is later than the
commit that carries it.

First step, and it is the whole of the first step: the patchers. A script that loads an existing published file,
changes part of it and writes it back can carry the old stamp, while a whole-file builder moves it simply by
rewriting the file. `apply_alias_ids` and `apply_team_id_correction` call `publish_stamp.touch` already, and
`ys_channel_layer` sets both stamps itself. The rest of the patchers are the work.

One file is exempt from `stamp_ahead` and says so in the gate next to the exemption: `live_ticks.json`, whose
`generated_utc` is the lane's own generation time and whose repo copy is a mirror written later.

## The cron is a request, not a guarantee

Measured on 2026-12-07, not read off the workflow file. `refresh-centre.yml` asks for every ten minutes; GitHub
delivered it every 50 to 87 minutes, median 55, over fourteen scheduled fires. The same holds for every other
lane: `refresh-channels-30` asks for every thirty minutes and lands about hourly, and `live-lane-mirror` asks for
every five minutes and fired once in the two hours before this was written.

So what actually keeps the published files current is other lanes' pushes, not the schedule. A push of
`match_channels.json`, a completed publisher run, a completed mirror run - each of those starts a rebuild within
seconds. When nothing is pushing, the served centre can sit 40 to 90 minutes behind, and a served-file watch over
two hours saw a median gap of 18 minutes and a worst gap of 44.

Two things follow. Do not read a `*/10` in a workflow file as a freshness guarantee; it is a request the scheduler
is free to honour late. And do not add a workaround that polls GitHub from somewhere else to fake a scheduler: if
the answer needs a credential to dispatch a run, it needs the credential, and that is a decision for the owner of
the account rather than something to route around.

What is not affected: live scores. The app polls the worker's own live_ticks endpoint, which the worker refreshes
itself, so a live score never waits for a GitHub run. The cadence touches the static files only - fixtures,
channels, stats, tables, news - which is why the honest fallback on a quiet evening is to say the card may be
behind rather than to paper over it.

## A new root file needs no deploy, and the listing is not the truth

Measured 2026-12-07 with a throwaway root file (`_probe_serving.json`, 62 bytes, pushed and removed in one script): the
worker's registry reads names from the repo, so a new root name is served without a redeploy. Timing: unknown_file at
+20s, +50s and +80s, 200 with the committed bytes at about +110s. A name under a subdirectory (`lineups/x.json`) has no
handler at all; `/v1/raw`, `/v1/repo`, `/v1/data`, `/v1/files/<path>` and `/v1/file/<dir>/<name>` all miss.

Two traps for whoever reads the worker at 2am:

* **`/v1/files` keeps names it has seen.** After the probe file was deleted, the listing still named it (`served: repo`,
  `dyn_only`) and `count` stayed one higher, while `/v1/file/_probe_serving.json` was 404 unknown_file by about four
  minutes. The listing is a diagnostic of what the worker has registered; only `/v1/file/<name>` says what is served.
* **A deleted name keeps answering for a couple of minutes.** Check removal after the cache has aged out, not at once.

## Lineups are served as one root file per matchday

`lineups_YYYYMMDD.json`, for today plus the next six days (seven files), dated in Africa/Cairo, which is the date in every
match key. The app knows the date it is showing, so it builds the name and needs no index first. A day with no fixtures is
still a file with zero matches, so a screen that was off for two days never asks for a missing name. History is not built.

Size, measured on the data that existed: 2026-12-05, 78 matches (69 with an XI), 825,285 bytes with photo URLs (128,843
gzipped); 2026-12-06, 66 matches, 485,356 bytes. A shard for a day with no announced XI is about 1.4 KB. The bundle of all
266 per-match files would have been 4.6 MB, which is why this is per day.

The contract, and it is not negotiable because it is the defect the night was spent on: every match carries an explicit
`state` (`standard`, `predicted`, `predicted_not_carried`, `lastStarting11`, `unavailable`, `not_covered` (no source here carries an XI for this fixture; the index wrote this state as `unavailable` until 2026-12-09), `none`, `no_starters` (the source says announced but lists nobody), `postponed` / `cancelled` / `abandoned` (stated by the feed's own status), `not_indexed` (the feed carries the fixture and the index has no entry: the lanes disagree), `not_read`, `read_error`), and `lineup` is
`null` unless the state is `standard`. An empty array is never written, because it reads as an answer.

A predicted XI is data, not a team sheet. It rides in a separate `predicted` object on the match (checked_at, first_seen_utc,
source, both sides with formation, `status_label_ar` متوقعة, starters, bench and photos); `lineup` stays announced-only, so
a predicted XI can never render as a team sheet and the app still gets the players. The first version of the builder
hard-nulled every state but `standard` and threw a fetched XI away at the last step. The source is `expected_lineups.json`
(or `--predicted PATH`); a predicted match with no source row is `predicted_not_carried`, never `predicted` with nothing in it,
and the gate fails `predicted` without its XI.

The fixture list is the feed's (`match_center.json`), not the index's. An index entry whose key the feed no longer uses (old
team-id forms left by an identity correction inflated 2026-12-07 from 12 to 16 matches) cannot reach a shard; it is counted
in `dropped_index_keys`, and the gate fails a shard match whose key the feed lacks (`shard_dead_key`). A feed fixture the
index has never seen is `not_read`.

One owner per `lineup_type`: an index entry carrying `source: 365scores` is the 365scores lane's, and
`build_match_details.py` leaves it alone (`is_owned`, counted as `kept_owned_by_365`) instead of resetting it to
`lastStarting11` / `not_read` on the next FotMob refresh. A real change of state goes through the owner.

A predicted XI is read from `expected_lineups.json`, written by `scripts/build_expected_lineups.py`. A fixture
that cannot be resolved to a 365scores game is written with state `not_mapped` and a reason, never skipped: a
fixture with no sheet has to say there is no sheet yet, not that there are no lineups today. A source spelling
is recorded as an alias only with the competitor id that proves the club, and never for a youth side: 365scores
prints the senior name for the under-17 teams, and an alias there would merge a youth team into the senior one.
An unresolved fixture is a missing sheet; a merged one is a wrong club.

Provenance is inside the file: `index_updated_at` (the `lineups_index.json` it was built from), `generated_at` and
`updated_at` (when these bytes were written) and `counts` (matches by state). A reader can tell a stale shard from a
quiet day without trusting a filename.

Writer: `scripts/build_lineups_day.py --window`, run as the LAST step of the lane that owns `lineups/` and
`lineups_index.json`, never as a second job racing it. It rewrites only a shard whose content changed (the write stamps
do not count), so a quiet cycle commits nothing. `scripts/make_state.py` registers the day files by pattern, covered by
`tests/test_lineup_shards.py`. The feed gate fails the run on a missing day in the window, on a shard built from an older
index than the one in the tree, and on a lineup that does not match its state (see `docs/feed-gate.md`).

## A predicted XI computed from our history says so, and never reads its own match

Owner 2026-12-13: a predicted XI on every fixture, including fixtures days away. No source carries one for every
competition we serve, so `scripts/build_predicted_lineups_history.py` computes one from the confirmed XIs already in
`lineups/` and publishes it as `predicted_lineups_history.json`.

Three things make it safe to serve:

* **It never reads the match it predicts.** A team's history is its confirmed XIs strictly before that fixture's
  kickoff, so the same fixture gets the same prediction whenever it is rebuilt and a finished match cannot be
  "predicted" from its own team sheet. A key with a date but no time (`date|NA|...`) takes the start of its own day
  as the cut-off, so that day's later lineups are not history either.
* **It is never a team sheet.** Every predicted side carries `predicted_from_history: true`, `confirmed: false`,
  `status: "predicted"` and `status_label_ar` "متوقعة". Nothing in the file may be read as announced.
* **A missing prediction is written, not implied.** A team with fewer than 2 confirmed XIs before kickoff gets
  `predicted_from_history: false` and a `reason`/`reason_ar` pair; the reason is counted in `counts.sides_by_reason`,
  so "no prediction" is a number with a cause, not a gap a reader has to guess at.

Each predicted side also carries the match keys it was built from (`lineups_used`, with the shard path and the
kickoff it was read at), how many confirmed XIs that team had before kickoff (`lineups_available`), the starts count
per player (`starts` of `of`), the formation with the counts behind it (`formations_seen`) and whether the formation
was a tie (`formation_tie`).

The shape of a predicted side follows the `predicted` side in `expected_lineups.json` (`team_name_ar`, `status`,
`status_label_ar`, `formation`, `starters[]` with `name_ar`, `position`, `shirt_number`, `photo`, `x`, `y`), so a
merge into the file the app reads is mechanical. Three field problems in the shards are resolved by data, not by a
guess: `position` is null on many starters, so the group comes from `position` when it is there, else from the group
the same `position_id` carries elsewhere in the shards, else from the depth band of `x`; `player_id` is 0 on shards
whose source published no ids, so a player is keyed by id only when the id is a real one and by name when it is not,
because two players merged into one is a wrong XI, not a missing one; and a player with no `name_ar` takes one from an
exact Latin-name match in `player_names_ar.json`, never a generated spelling.

State: `internal` in `data/published_file_states.json` - the launcher's lineups screen reads `expected_lineups.json`
and only that, so this file is a working file until a reader is added. Writer:
`scripts/build_predicted_lineups_history.py`; it reads the tree and writes only its own output, and it is not part of
any cycle yet.

## A predicted XI computed from our history says so, never reads its own match, and never wears a label its eleven contradicts

Owner 2026-12-13: a predicted XI on every fixture, including fixtures days away. No source carries one for every
competition we serve, so `scripts/build_predicted_lineups_history.py` computes one from the confirmed XIs already in
`lineups/` and publishes it as `predicted_lineups_history.json`.

Four things make it safe to serve:

* **It never reads the match it predicts.** A team's history is its confirmed XIs strictly before that fixture's
  kickoff, so the same fixture gets the same prediction whenever it is rebuilt and a finished match cannot be
  "predicted" from its own team sheet. A key with a date but no time (`date|NA|...`) takes the start of its own day
  as the cut-off, so that day's later lineups are not history either. The owner was offered the extra 151
  both-sides fixtures that dropping this rule would buy and kept the rule.
* **It is never a team sheet.** Every predicted side carries `predicted_from_history: true`, `confirmed: false`,
  `status: "predicted"` and `status_label_ar` "متوقعة". Nothing in the file may be read as announced.
* **The label describes the eleven, or there is no label.** The eleven is filled to the most common formation's shape
  by position group (`--shape-locked`, the default), because a screen showing 4-2-3-1 over a drawing of 4-3-3 is a
  lie about the team. A side whose pool cannot fill a slot keeps the leftover places by starts and carries
  `formation: null`, `formation_history` (the formation it read), `formation_matches_xi: false` and a
  `shape_shortfall` naming the group it could not fill. `shape_filled` marks a side whose eleven contains a player
  outside the eleven most frequent - a player picked for his position, not for his starts.
* **A missing prediction is written, not implied.** A team with fewer than 2 confirmed XIs before kickoff gets
  `predicted_from_history: false` and a `reason`/`reason_ar` pair; the reason is counted in `counts.sides_by_reason`,
  so "no prediction" is a number with a cause, not a gap a reader has to guess at.

Each predicted side also carries the match keys it was built from (`lineups_used`, with the shard path and the
kickoff it was read at), how many confirmed XIs that team had before kickoff (`lineups_available`), the starts count
per player (`starts` of `of`), the formation counts behind the label (`formations_seen`) and whether the formation
was a tie (`formation_tie`).

The shape of a predicted side follows the `predicted` side in `expected_lineups.json` (`team_name_ar`, `status`,
`status_label_ar`, `formation`, `has_field_positions`, `single_source`, `sources_seen`, `starters[]` with `name_ar`,
`position`, `shirt_number`, `photo`, `x`, `y`), so the merge into the file the app reads is mechanical. The merge is
the 365 lane's: it writes the side where it has no sheet of its own, and it supplies the provenance fields that
belong to its own record (`first_seen_utc`, `first_seen_ever_utc`, `sheet_last_changed_utc`), which this file does not
invent. Three field problems in the shards are resolved by data, not by a guess: `position` is null on many starters,
so the group comes from `position` when it is there, else from the group the same `position_id` carries elsewhere in
the shards, else from the depth band of `x`; `player_id` is 0 on shards whose source published no ids, so a player is
keyed by id only when the id is a real one and by name when it is not, because two players merged into one is a wrong
XI, not a missing one; and a player with no `name_ar` takes one from an exact Latin-name match in
`player_names_ar.json` or stays Latin, never a generated spelling.

A quiet cycle commits nothing: `generated_at` is kept from the published file when the document body is unchanged
(`feed_stamp.body()`, the same definition of "the same file" the publisher and the stamp audit use), so a run that
found nothing new writes the same bytes.

Writer: `scripts/build_predicted_lineups_history.py`, run by `refresh-lineups` as the step before `make_state` and
staged in the same commit. State: `internal` in `data/published_file_states.json` until the merge above lands - the
launcher's lineups screen reads `expected_lineups.json` and only that, so this file is served as a working file
rather than rendered.

## A refusal about one field must not refuse on behalf of the whole run

Owner 2026-12-11 11:51Z, after the lane that publishes `match_channels.json` was found to have published nothing
since 09:56:27Z:

> "The refusal is a statement about the marker; it was implemented as a statement about the whole run. Those are
> different sentences and only the first one is true."

`scripts/stamp_feed_freshness.py` refused to move the freshness marker because the cycle read no page. That refusal
is correct: a lane that read nothing must not claim it read something. But the script exited 1, the step was fatal,
and the run died at step five holding a file it had built correctly one step earlier. Run 48749311306 (08:55Z) wrote
`match_channels.json` with marker 08:56:18Z and a merge log that agreed with it, then threw both away. Run 48729746651
(06:37Z) did the same. Four hours of a stale served file, and no reader could tell it from a lane with nothing to do.

The rule: **a step whose guard covers one field reports that field and lets the run continue; only a guard that covers
the file being published may stop the publish.** The honest output of the stamp refusal is a file whose content is
current and whose freshness marker says it was last read an hour ago. That is exactly true. A four-hour-old file with
the same marker is not.

Four instances of the same shape on 2026-12-11, which is why it is written down here rather than in the lane:

* a guard that measured what was staged instead of what the commit contained, so a lane staging everything reported
  green over the false record it shipped;
* `assert_nothing_written_is_left_unstaged.py`, correct and useless in a lane that stages `-A`: it looks for what the
  commit missed, and a lane that misses nothing has nothing for it to find;
* `merge_log_identity.recording_gap()` (the `--check-recorded` mode), written, correct, and red on main at 11:49Z while
  running in exactly one workflow — a check in one lane is a check for one lane;
* this one, where a correct refusal about a stamp stopped a publish it had nothing to say about.

The test to apply to any new guard: **if this guard fires, what should still happen?** If the answer is "the publish",
the guard is not fatal, whatever it protects.
