# X as a news source: the routes, measured

2026-12-10. Read this before spending another night on the fifteen X profiles in `X_HANDLES`
(`scripts/build_news_ticker.py`).

## What was wrong

The sources block built `https://t.me/s/<name>` and the label `telegram` for every row in `per`, and `per` holds the
X profiles under names prefixed `x:`. So fifteen rows published a telegram address that was never the source. Every
one of them reads 403 to anyone who checks it, which is where the "dead channels" came from, and the family that was
actually refused - x.com - was invisible in the file.

Fixed in `publish_sources()`: the address comes from the kind, the kind comes from `per`, and the X family is counted
in `sources_not_carried` instead of published.

## The four routes, and what each returned

Measured 2026-12-10 22:36Z, browser user agent, from a normal host; the runner's own result noted where it differs.

| Route | Response |
| --- | --- |
| `https://x.com/<handle>` | 200 from a normal host, **403 from the runner on every profile**. Address-based: the same request, same header, two addresses, two answers. |
| `https://syndication.twitter.com/srv/timeline-profile/screen-name/<handle>` | 429, no posts. |
| `https://cdn.syndication.twimg.com/timeline/profile?screen_name=<handle>` | 200 with a zero-byte body. |
| `https://publish.twitter.com/oembed?url=https://twitter.com/<handle>` | 200, 444 bytes, profile embed metadata only, no posts. |

## Conclusion

There is no route that is not a login or a bypass, so X does not ship. The fifteen are counted in
`sources_not_carried` with the reason and the attempts, and `sources_summary` states how many sources the page
actually reads.

X comes back the day there is a route - a paid API key, or a feed someone owns - and that is a decision for the owner,
not a scraping change.

## Known limitation, measured 2026-12-11: the route answers on some builds and refuses on others

Same code, no commit to `scripts/build_news_ticker.py` between the two groups. Read off `health/news_status.json`
itself, one line per build, commit in brackets:

| `channels_read` | builds |
| --- | --- |
| 35 - fourteen X accounts read, one refused (`x:Saad_iQ7`) | 06:14:53Z (54fd8c80), 06:17:54Z (95d73514), 06:21:03Z (e684d73c), 06:27:00Z (6e9325e8) |
| 21 - all fifteen refused | 06:04:41Z (5873e896), 06:07:25Z (b580c3e7), 06:09:49Z (82a3b9dc), 06:12:17Z (4aeef840), 06:24:03Z (30349fb1), 06:29:43Z (f8367e54) |

A refusal that arrives on all fifteen profiles at once is one fact about the address the build runs from, and here
the same build range both answers and refuses, so the address is not uniformly closed. Nothing in the reader changed
between those builds: the flip is the route's answer, not the reader's diligence.

Do not chase it and do not paper over it. What a reader sees is the counter: on a build where fourteen answered, the
page states fifteen sources working and one X account not read; on a build where none answered, it states the
telegram channels and fifteen not read. Both are true of the run that wrote them. If X ever becomes load-bearing for
the product, that is the moment for a proxy or a route someone owns - a decision for the owner, not a scraping change.

## One verdict, 2026-12-11

`publish_sources` used to count every X row as not carried whatever it answered, so on the build that served
06:25:30Z `news.json` said fifteen X accounts were not read while that run's own status file said
`sources_not_carried: 1`. `not_carried_channel()` is now the single verdict both files ask, and an X account that
answered counts in `sources_summary.read` and in the served `sources_read`, even though its address stays off the
row list.
