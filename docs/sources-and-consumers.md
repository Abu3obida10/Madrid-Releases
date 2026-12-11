# Sources and their consumers (§13)

Every source in this repo names the thing that reads it, and when it was last read. A source with no consumer is a
source nobody reads, and a table with no consumer is a table nobody checks. `sources_without_consumer N` counts them
every build.

## Why this exists

Six in one day, all the same shape: something was built, and nothing read it.

| source | consumer | what went wrong |
| --- | --- | --- |
| `CHANNELS_ARRAY` / `MATCH_CENTER_CHANNELS_ARRAY` | `build_match_center.py` → app `LiveMatch.kt:768` | the flag defaulted off behind an env var nobody set, so 0 rows carried `channels[]` and the transponders never reached the app; turned on in `16cb8fbe` |
| `player_names_ar.json` | `player_entry` in `build_match_details_feed.py` | `player_stats` copied `name_ar` verbatim instead of asking the map: 1,764 Latin names in a field called `_ar` |
| `almasryalyoum.com` | `article_container()` in `build_news_ticker.py` | the page opened, the text was there, the domain was not in the table: 13 of 31 stories had no body until `4b95be73` |
| `live_news.json` | none in the app | published every build, read by nothing; the launcher polls the worker's own route instead |
| `match_live.json` | the centre, and the app through it | published, but no screen reads it directly; every fact it carries has to travel through `match_center.json` to be seen |
| `ys_match_page.json` | no writer | every judgement built on it is at least five days old, because nothing refreshes it |

## The rule

- A source with no declared consumer does not get published.
- A consumer that reads a file instead of the page the file came from is recorded as `source_is_internal_file`.
- A field whose `source` names something that did not produce the value is `source_not_verifiable`, not a source.

## Open

The full table needs a build-time scan: every file the lanes write, and every reader of it. Until that scan exists this
document is the six cases we already know, and the counter that would find the seventh does not run yet.
