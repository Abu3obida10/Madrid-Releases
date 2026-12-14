#!/usr/bin/env python3
"""A name comes off a row only when the page that gave it was read and printed nobody.

Owner 2026-12-14 06:46 Cairo (parent): four fixtures named at 18:45Z and 20:44Z carried no name again on the
04:39Z build, and the page had not changed - it printed the name at 04:45Z. The absence that removed them was
not a read of that page: the review behind it stood on a filgoal page for a name read off ysscores, and two of
the four stood on no page at all. Silence is not a result.

The rule, in the owner's words: a read that comes back "no name" must not erase a name that is on the row. The
name stays unless the absence is a read of the name's own page that kept the commentator box and printed nobody,
and that read is newer than the moment the name was read. Everything else is an attempt, and it is recorded as
one.

Three shapes of absence are refused here, and each has a measured example on 2026-12-14:

  another page        the evidence is a filgoal page and the name came off ysscores. Two sites, one of them
                      silent about a name it never carried: not an absence for this name. 11 of the 27 names
                      the review took off were removed this way.
  no page at all      the review's own note says the source that published the name has no page for the
                      fixture, so nothing was read. 16 of the 27.
  a placeholder slug  `.../match/5996786/x` is not the page; the page is `.../5996786/El-Gouna-FC-...`. A name
                      printed on a placeholder URL is still a name (the same fixture renders under both), but an
                      ABSENCE read on one is refused: the reader may have been given a partial page, and a
                      partial page cannot speak for a name.

`may_remove_a_name` is the only decision this module makes, so both writers ask the same question and a third
caller cannot invent a fourth answer.
"""
import re
from urllib.parse import urlsplit

# The words a read uses when it kept the commentator box and printed nobody. A page that was read and carries no
# broadcast block at all is NOT here: that page did not answer the question, it answered a different one.
ABSENCE_IS_A_RESULT = ('page_read_no_name', 'channel_listed_commentator_not_listed', 'not_listed',
                       'not_published_yet')

# The words that say no page was read. An absence written with one of these is a gap of ours, and a gap of ours
# never takes a name off a row.
NOT_A_READ = ('no_link', 'page_not_recorded', 'page_read_failed', 'beyond_source_horizon', 'never_attempted',
              'never_read', 'not_read', 'not_read_in_window', 'source_not_covering', 'not_published',
              'page_has_no_broadcast_block', 'no_commentator_field', 'read_no_commentator_field',
              'not_attempted', 'no_broadcast_info')

# The last segment of a ysscores fixture URL when the slug was never filled in: the fixture id is the page, the
# slug is display text. Anything else in this tuple is a page that was never really addressed.
PLACEHOLDER_SLUGS = ('x', 'match', 'index', 'detail', 'page', 'undefined', 'null', '0')


def page_identity(url):
    """(host, the number that names the fixture) - the page itself, whatever its slug says.

    ysscores serves one fixture at `/ar/match/5996786/x` and at `/ar/match/5996786/El-Gouna-FC-vs-Abo-Qir`. The
    slug is display text; the number is the page. Two URLs with the same host and the same number are one page,
    and a comparison that called them different would refuse a real read and accept a fake one.
    """
    if not isinstance(url, str) or not url.strip():
        return None
    parts = urlsplit(url.strip())
    if not parts.netloc:
        return None
    segs = [s for s in parts.path.split('/') if s]
    numbers = [s for s in segs if s.isdigit()]
    if numbers:
        return (parts.netloc.lower().replace('www.', ''), numbers[-1])
    return (parts.netloc.lower().replace('www.', ''), segs[-1].lower() if segs else '')


def same_page(a, b):
    """Are these two URLs the same page? Same host and same fixture number, or the same string.

    2026-12-14 14:47 Cairo (parent): `settle_commentator_page_state` compared two URLs as strings, so a row whose
    name came off `/ar/match/5749780/x` and whose page is `/ar/match/5749780/Atalanta-BC-vs-Genoa-CFC` was called
    `page_read_no_name` - "the page was read and printed nobody" - while the name it carries was printed by that
    very page. A slug is not a page; the number is.
    """
    a = (a or '').strip() if isinstance(a, str) else ''
    b = (b or '').strip() if isinstance(b, str) else ''
    if not a or not b:
        return False
    ia, ib = page_identity(a), page_identity(b)
    if ia and ib:
        return ia == ib
    return a == b


def is_a_placeholder_slug(url):
    """Whether the URL addresses the fixture by number with a slug nobody filled in."""
    if not isinstance(url, str) or not url.strip():
        return False
    segs = [s for s in urlsplit(url.strip()).path.split('/') if s]
    if not segs:
        return True
    last = segs[-1].strip().lower()
    if last in PLACEHOLDER_SLUGS:
        return True
    if last.isdigit():
        # the number is the address: `/ar/match/5996786` and `/matches/375962` are the page itself
        return False
    return not re.search(r'[a-z\u0600-\u06FF]', last)


def is_a_time(value):
    """True when the value is a moment. Imported lazily so this module stays importable on its own."""
    try:
        import placeholder_values
        return placeholder_values.is_a_time(value)
    except Exception:  # pragma: no cover - a broken import must not turn a sentence into a time
        return False


def _first(read, *keys):
    for k in keys:
        v = read.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ''


def read_from_a_review(rv):
    """The read a review row stands on, in the shape `may_remove_a_name` reads."""
    return {'page_state': rv.get('page_state'), 'source_url': rv.get('evidence_url'),
            'read_at_utc': rv.get('evidence_read_at'), 'read_in': 'pipeline/commentator_review.json'}


def read_from_a_fill_row(row):
    """The read a commentator-fill row stands on, in the shape `may_remove_a_name` reads.

    The lane records its own check in `name_checked_no_name` - the page and the moment - and that block is what
    an absence may stand on. A row that carries no such block and no read time is a row that has not looked, and
    its missing name says nothing about a name another lane read.
    """
    checked = row.get('name_checked_no_name') if isinstance(row.get('name_checked_no_name'), dict) else {}
    srcs = [x for x in (row.get('sources') or []) if isinstance(x, dict)]
    url = _first(checked, 'source_url') or _first(row, 'page_url') or (srcs[0].get('url') if srcs else '')
    at = _first(checked, 'read_at_utc') or _first(row, 'read_at') or (srcs[0].get('read_at') if srcs else '')
    state = _first(checked, 'page_state') or _first(row, 'note_state', 'state', 'commentator_state')
    if checked and not _first(checked, 'page_state'):
        # a `name_checked_no_name` block IS a read of the box that printed nobody; the row's own state word is
        # the sentence written for the card, not the page state, so it does not get to decide this question
        state = 'page_read_no_name'
    return {'page_state': state, 'source_url': url, 'read_at_utc': at,
            # the word the lane wrote for the card, kept apart from the page state: one says what the page did,
            # the other says what the row is to print
            'verdict_state': _first(row, 'state', 'note_state', 'commentator_state'),
            'note': _first(row, 'display', 'note_ar'),
            'read_in': _first(checked, 'read_from') or 'pipeline/commentator_fill.json'}


def may_remove_a_name(read, name_page=None, name_read_at=None):
    """(may it, why) - whether this absence may take an existing name off the row.

    `read` is the absence: `page_state`, `source_url`, `read_at_utc`, and optionally `read_in`.
    `name_page` is the page the row cites for the name, `name_read_at` the moment that name was read.
    """
    read = read if isinstance(read, dict) else {}
    state = str(read.get('page_state') or '').strip().lower()
    url = _first(read, 'source_url', 'url', 'page_url')
    at = _first(read, 'read_at_utc', 'read_at', 'checked_at')
    if not url:
        return (False, 'no_page: the absence names no page, so nothing was read of this name')
    if not is_a_time(at):
        return (False, 'no_read_time: the absence carries no moment of a read')
    if state in NOT_A_READ:
        return (False, 'not_a_read: %s says the page was not read' % state)
    if state and state not in ABSENCE_IS_A_RESULT:
        return (False, 'not_the_box: %s is not a read of the commentator box' % state)
    if is_a_placeholder_slug(url):
        return (False, 'placeholder_slug: %s is not the page, so its silence is not the page\'s silence' % url)
    if name_page:
        if page_identity(url) != page_identity(name_page):
            return (False, 'another_page: the name was read off %s and this absence is %s'
                    % (name_page, url))
    if is_a_time(name_read_at) and at <= name_read_at:
        return (False, 'older_than_the_name: the absence was read at %s, the name at %s' % (at, name_read_at))
    return (True, 'the page that gave the name was read and printed nobody')


def newest_absence_on_the_same_page(rec, name_page, name_read_at):
    """The newest read of the name's own page on this row that says the name is gone, or None.

    Owner 2026-12-14 06:52 Cairo (parent): the newest read of the same page wins, not the rule that a review
    without a read is wrong. A row can hold both - the page printed the name at 20:44 and the same page printed
    nobody at 02:00 - and the 02:00 read is the later fact. Such a row is not put back by this build; it is
    reported for a person to look at, because a page that changed its mind twice is not something a rule settles.

    Every place a read of this page can sit on a row is checked: the page evidence the state was derived from,
    the absent provenance, and the recheck the last build wrote.
    """
    if not name_page or not is_a_time(name_read_at):
        return None
    want = page_identity(name_page)
    found = []
    for key in ('commentator_page_evidence', 'commentator_absent_provenance'):
        block = rec.get(key)
        if isinstance(block, dict) and page_identity(block.get('source_url')) == want:
            at = str(block.get('read_at_utc') or block.get('read_at') or '').strip()
            if is_a_time(at) and at > name_read_at:
                found.append({'read_in': key, 'source_url': block.get('source_url'), 'read_at_utc': at})
    if str(rec.get('commentator_page_state') or '') == 'page_read_no_name' \
            and page_identity(rec.get('commentator_page_url')) == want:
        at = str(rec.get('commentator_read_at_utc') or '').strip()
        if is_a_time(at) and at > name_read_at:
            found.append({'read_in': 'commentator_page_state', 'source_url': rec.get('commentator_page_url'),
                          'read_at_utc': at})
    recheck = rec.get('commentator_recheck')
    if isinstance(recheck, dict) and page_identity(recheck.get('page_url')) == want:
        at = str(recheck.get('read_at') or '').strip()
        if is_a_time(at) and at > name_read_at:
            found.append({'read_in': 'commentator_recheck', 'source_url': recheck.get('page_url'),
                          'read_at_utc': at})
    if not found:
        return None
    return max(found, key=lambda x: x['read_at_utc'])
