# A reader that has not read its source is not healthy

Owner 2026-12-08. Written after the third time the same defect showed up in one night.

## The defect

Every lane reports the health of the *work it did*, never the health of the *read that should have happened*.
So a lane whose source fetch failed keeps its last good file, exits zero or warns, and the health line reads ok.
The file is fine. The data in it is stale. Nothing says so.

Three sightings, same shape:

1. The news health field said `ok: true` while two desks were down, because it judged the file it had written,
   not whether the desks had answered.
2. A gate judged a stale file and passed it, because "valid" was asked of the bytes, not of their age.
3. The day-listing reader (scripts/ys_day_fixtures.py, added 2026-12-07) stopped regenerating its layer at
   2026-12-07T11:47Z while refresh-live completed successfully three times the next morning. The workflow treats a
   failed fetch as a warning by design, so the lane looked healthy with a dead source read. The centre kept
   serving rows from an eighteen-hour-old layer and nothing in the run said so.

## The rule

Every reader writes the time it last read its source, in the file it writes:

    "source_read_at": "2026-12-08T03:41:00Z"      # the last successful read, never the write time
    "source_read_ok": true|false                   # the last attempt's outcome

Health fails, it does not warn, when either:

* `now - source_read_at > stale_after_hours`, or
* `source_read_ok` is false for the most recent attempt.

`stale_after_hours` is a number in a config file next to the limits the feed gate already reads
(`scripts/feed_gate/limits.json`), per feed, never a judgement made in code:

    "match_channels.json": {"source_read_stale_after_hours": 3}

## Why a number and not a judgement

A judgement ("looks fresh enough") is what let all three sightings through. A number can be tested, printed in the
run page, and argued about once instead of every cycle. It also gives the gate something to fail on that does not
depend on anyone remembering to look.

## What it does not do

It does not retry, and it does not fix the fetch. It makes a dead source read visible in the same place the app's
health is already read, which is the part that was missing.
