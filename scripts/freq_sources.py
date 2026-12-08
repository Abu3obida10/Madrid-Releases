#!/usr/bin/env python3
"""Read a frequencies line's `sources` in either shape it has been published in.

channels-frequencies/1 wrote `sources` as a list of source names:

    ["bein.com/en/frequencies", "cne-eg.com beIN tuning page", "KingOfSat"]

channels-frequencies/2 writes one record per measurement, so a source that was
read twice appears twice and a record that produced nothing says so:

    [{"name": "bein.com/en/frequencies", "value": {"frequency": "10810"},
      "url": "https://www.bein.com/en/frequencies/", "measured": true},
     {"name": "bein.com/en/frequencies", "value": null, "measured": true}]

`len(sources)` meant "how many sources back this line" under the first shape and
means "how many reads were attempted" under the second - the same number, a
different fact. Every reader goes through these two functions, so the number it
publishes keeps one meaning whichever shape it was handed.
"""


def source_names(line):
    """Distinct source names, either shape, in the order they first appear.

    An entry that is neither a name nor a record with a name is a shape this
    module does not know: it raises instead of skipping, because a reader that
    quietly drops what it cannot parse publishes a count that looks fine.
    """
    out = []
    for s in (line or {}).get('sources') or []:
        if isinstance(s, dict):
            name = s.get('name')
        elif isinstance(s, str):
            name = s
        else:
            raise ValueError('sources entry is neither a name nor a record: %r' % (s,))
        if name and name not in out:
            out.append(name)
    return out


def measured_sources(line):
    """Distinct source names that recorded a value.

    A record marked `measured: false`, or one whose `value` is null, is a read
    that produced nothing: it is not a source agreeing with the line. The first
    shape carried no measurement, so every name in it counts.
    """
    out = []
    for s in (line or {}).get('sources') or []:
        if isinstance(s, dict):
            if not s.get('measured') or s.get('value') is None:
                continue
            name = s.get('name')
        else:
            name = s
        if name and name not in out:
            out.append(name)
    return out
