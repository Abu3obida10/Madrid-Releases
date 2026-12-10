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
