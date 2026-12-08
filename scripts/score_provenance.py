#!/usr/bin/env python3
"""Where a score came from, written once, by the function every lane calls.

Owner 2026-12-09: 167 rows of `match_live.json` carried `score.source = "live-lane/365scores"` while 127 of their
`source_url` values pointed at ysscores, and no row carried `source_url_source`. The label was a constant, the URL
came from another script, and nothing joined them. A reader asking "where is this score from" got a lane name.

The rule, and nothing else:
  - `source` is the site the number was read from, never a lane name and never "unstated". Unknown is `None`:
    a value that looks like information and is not is worse than an absence that says so.
  - `lane` is who did the reading, and it is a different field on purpose.
  - `source_url` is the page actually read, and `source_url_source` names its site. A URL without it is refused
    rather than published, because nobody can check a page that does not say what it is.
"""
from urllib.parse import urlparse

# The sites this project reads. A host that is not here still yields its own host as the source name - the rule is
# "name the site", not "name one of these five" - and the map only shortens the ones that are read every cycle.
SITE_NAMES = {
    'ysscores.com': 'ysscores',
    '365scores.com': '365scores',
    'kooora.com': 'kooora',
    'filgoal.com': 'filgoal',
    'fotmob.com': 'fotmob',
}

LANE_FIELDS = ('lane', 'read_by', 'lane_name')


def host_of(url):
    """The bare host of a URL, or None when there is no URL to name."""
    try:
        host = (urlparse(str(url or '')).hostname or '').lower()
    except ValueError:
        return None
    return host or None


def site_of(url):
    """The site a URL belongs to: the short name for a known one, the host itself otherwise, None for no URL."""
    host = host_of(url)
    if not host:
        return None
    bare = host[4:] if host.startswith('www.') else host
    return SITE_NAMES.get(bare, bare)


def score_provenance(read):
    """(source, source_url, source_url_source, lane) for one read.

    `read` is whatever the reading lane has: the page it fetched and who fetched it. Nothing here invents a name:
    no URL means the source is None, and a lane name is never promoted into a source.
    """
    read = read or {}
    url = None
    for key in ('source_url', 'url', 'page_url', 'read_url'):
        if read.get(key):
            url = str(read[key]).strip()
            break
    site = site_of(url)
    lane = None
    for key in LANE_FIELDS:
        if read.get(key):
            lane = str(read[key]).strip()
            break
    return {'source': site, 'source_url': url, 'source_url_source': site, 'lane': lane}


def problems(row):
    """What is wrong with a published row's score provenance, as a list of reasons. Empty means it is checkable."""
    out = []
    score = row.get('score') if isinstance(row.get('score'), dict) else {}
    src = score.get('source')
    url = row.get('source_url') or score.get('source_url')
    url_src = row.get('source_url_source') or score.get('source_url_source')
    if isinstance(src, str) and '/' in src:
        out.append('score.source %r is a lane path, not a site' % src)
    if src == 'unstated':
        out.append('score.source is "unstated": unknown is null, not a word that reads like information')
    if url and not url_src:
        out.append('source_url %r carries no source_url_source' % url)
    if url and url_src and src and site_of(url) != src:
        out.append('score.source %r and source_url host %r disagree' % (src, site_of(url)))
    return out
