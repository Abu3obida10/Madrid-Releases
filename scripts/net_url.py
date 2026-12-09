#!/usr/bin/env python3
"""A url that carries text is percent-encoded before it reaches the network.

Owner 2026-12-09 (parent 19:05): seven fixtures on tomorrow's list failed to read twice in a row and the
failure was recorded as `fetch_error_twice`, which reads like the source refusing to answer. The source
answered every time: `urllib.request.Request('.../Lech-Poznań-vs-Ferencvárosi-TC')` raises
`UnicodeEncodeError` while it encodes the request line, before any connection is made. Seven of forty-five
pages had a slug with a diacritic - Poznań, Beşiktaş, Lillestrøm, Nordsjælland, Mjällby, Žalgiris, União -
and every one of them was filed as a source that does not cover the fixture.

The same shape was in every script that fetches a url: a helper takes `url` and passes it straight to
`Request(url)`. Any caller that hands it a link read from a page or a feed - a slug built from a team name, a
redirect target, a stored `source_url` - hits the same error, and the failure is silent because it looks
exactly like a source that had nothing to say.

`quote_url` percent-encodes everything outside the ascii url grammar and leaves an already-encoded url alone,
so it is safe to apply at every call site and safe to apply twice.
"""
import urllib.parse

# the characters a url keeps as they are; `%` is in the set so an already-encoded url is not encoded twice
SAFE = ":/?#[]@!$&'()*+,;=%"


def quote_url(url):
    """Percent-encode a url so it can be sent, leaving an already-encoded one unchanged."""
    if not isinstance(url, str) or not url:
        return url
    return urllib.parse.quote(url, safe=SAFE)
