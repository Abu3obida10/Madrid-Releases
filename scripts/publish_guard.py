"""A published file is never written back older than the copy already on disk.

Owner 2026-12-09 (parent): commit a0eeae4f5 ("live: commentator_ar refresh", 22:22:37Z) wrote
match_center.json with `updated_at 2026-12-08T21:40:15Z`, older than the 22:19:12Z already published. The
commentator job loads both files at the top of its run, spends up to an hour reading pages, and dumps the
whole document at the end - so every centre build that landed during the run was thrown away. Twelve
fixtures went back from finished to live on the wire and their goals_state went to None: the screen showed
played matches as still running.

Three rules, all here:
  * `assert_not_stale` refuses a document whose `updated_at` is older than the file's own, so a lane can
    never publish a snapshot it took before someone else's newer build;
  * `merge_rows` re-reads the file at write time and writes ONLY the fields the lane owns, keyed by
    match_key, keeping everything else - including `updated_at` - exactly as the fresh copy has it.

The second rule is the real fix: a lane that owns one field has no business republishing the other fields.

  * a `top` stamp never moves backwards. 2026-12-10: `merge_rows` put
    `commentators_checked_at 2026-12-05T16:00:00Z` over `2026-12-10T11:27:50Z` on match_live.json, and a
    NEWER publish carried a five-day-old confirmation. That is lost work, not a write. The newer value
    stands, the older one is dropped, and the drop is printed with both values so the reason survives.
"""
import datetime as dt
import json
import os
from urllib.parse import urlsplit


# ---- sources our policy does not permit ------------------------------------------------
#
# Owner 2026-12-11: the centre row `2026-12-14|18:00|ys:585662|ys:103017` published
# `kickoff_source: https://www.fotmob.com/match/5996784`, and the correction that moved that row off
# 15:00Z rested on the same page - whose stored evidence said 15:00 UTC all along. The row carried a
# source we are not allowed to read, so the value it carried had no permitted page behind it and nobody
# could see that from the file.
#
# Two jobs, both at the write:
#   * `scrub_banned_sources` walks the document and replaces every value that is a URL on a banned host
#     with NOT_PERMITTED_SOURCE, returning where it was, so a published row never keeps one;
#   * `assert_no_banned_sources` raises, naming the file and the host, if any survives. The scrubber
#     only reaches the shapes it knows about; the assert is what turns a shape it missed into a failed
#     run instead of a quiet leak.
# Owner 2026-12-13 (parent): no host is banned. The user's own rule (11 Dec 13:57) is «متشلش اي مصادر مفيش اي شروط
# نهائي» - carry every source, no conditions - and the only limit is nothing behind a login or a captcha, which is a
# question about how a page is read, not about which host may be named. The list below is kept, empty, because the
# scrub, the assert and the source contract all read it: with nothing in it they are honest no-ops instead of four
# places that have to be deleted in the right order, and a host can never quietly come back without a line here.
BANNED_HOSTS = ()
NOT_PERMITTED_SOURCE = 'not_permitted_source'


class BannedSource(RuntimeError):
    """A document about to be published still carries a URL on a host the policy forbids."""


def _host(url):
    if not isinstance(url, str) or '://' not in url:
        return ''
    try:
        return (urlsplit(url).hostname or '').lower()
    except ValueError:
        return ''


def is_banned_source(url):
    """Whether this value is a URL on a banned host. A bare host is not a URL and is left alone."""
    host = _host(url)
    if not host:
        return False
    return any(host == b or host.endswith('.' + b) for b in BANNED_HOSTS)


# Owner 2026-12-13 (parent 03:42): a dated exception, not a rule. The ban is on a source we are not allowed to
# read, and a crest or a player photo is an image the screen draws, not a page we read: blanking it empties the
# badges Mostafa asked for. So the walk stops counting image fields as references, and the pictures stay until they
# come from a permitted source or ship as assets in the APK - `crest_photo_source_migration` in
# data/dispatch_steps.json is that open step, with this date on it, so the exception cannot become a rule by being
# forgotten. Measured when it was written: 9,125 references sat in these fields.
IMAGE_FIELDS = ('photo', 'crest', 'crest_url', 'home_crest', 'away_crest', 'coach_photo', 'player_photo',
                'logo', 'badge', 'image', 'thumbnail')


def is_image_field(name):
    text = str(name or '').lower()
    return text in IMAGE_FIELDS or text.endswith('_photo') or text.endswith('_crest')


def _walk(node, path, hits):
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if is_image_field(k):
                continue
            _walk(v, '%s.%s' % (path, k) if path else str(k), hits)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk(v, '%s[%d]' % (path, i), hits)
    elif is_banned_source(node):
        hits.append({'path': path, 'host': _host(node), 'was': node})


def find_banned_images(doc):
    """Every path in the document that holds a URL on a banned host inside an image field, as `a.b[0].c`.

    `find_banned_sources` skips image fields on purpose (the crest exception above), so a caller that needs to count
    the pictures - the crest list the migration works from, the "image urls only" bucket of the coverage number -
    cannot ask it and cannot get an answer out of it. This is the same walk with that skip inverted: the two answer
    different questions about the same document, and neither can drift into the other.
    """
    hits = []

    def walk(node, path, in_image):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                walk(v, '%s.%s' % (path, k) if path else str(k), is_image_field(k) or in_image)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, '%s[%d]' % (path, i), in_image)
        elif in_image and is_banned_source(node):
            hits.append({'path': path, 'host': _host(node), 'was': node})

    walk(doc, '', False)
    return hits


def find_banned_sources(doc):
    """Every path in the document that holds a URL on a banned host, as `a.b[0].c`."""
    hits = []
    _walk(doc, '', hits)
    return hits


def scrub_banned_sources(doc):
    """Replace every banned URL in the document with NOT_PERMITTED_SOURCE, in place.

    Returns the list of what was replaced, so the caller can print it: a removal nobody can see is a
    removal that gets argued about a week later.
    """
    hits = find_banned_sources(doc)

    def walk(node):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if is_image_field(k):
                    continue
                if is_banned_source(v):
                    node[k] = NOT_PERMITTED_SOURCE
                else:
                    walk(v)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if is_banned_source(v):
                    node[i] = NOT_PERMITTED_SOURCE
                else:
                    walk(v)

    if hits:
        walk(doc)
    return hits


# The keys the old policy wrote beside a value it removed. They are the evidence a restoration reads, and they are
# deleted once it has been used: a field that says "this came from a banned host" is a claim about a rule that no
# longer exists.
BANNED_RESIDUE = ('value_source_banned_was', 'value_source_banned_host', 'banned_domain')


def restore_banned_source_urls(doc):
    """Put back the URL the old policy replaced, and delete the fields that recorded the replacement.

    Owner 2026-12-13 (parent): the rule that a host was not permitted is gone, so the values it removed go back. The
    removal was recorded on the row itself - `value_source_banned_host` (the host) and `value_source_banned_was`
    (the path it held) - so the URL is rebuilt from the row's own evidence, never guessed: `https://` + host + path.
    A `source_url` that reads `not_permitted_source` is replaced by the rebuilt URL; a `source_url` that already
    names a page is left alone; a value with no host or no path to rebuild from is counted and left as it is, so the
    build can say how many it could not restore instead of inventing one.

    Returns {'restored': n, 'kept': n, 'unrestorable': n, 'placeholder_removed': n}.
    """
    out = {'restored': 0, 'kept': 0, 'unrestorable': 0, 'placeholder_removed': 0, 'residue_removed': 0}

    def url_for(node):
        # 2026-12-13 (parent): only a value that is already a URL is put back. 601 rows carried
        # `value_source_banned_was = not_permitted_source` - the placeholder itself recorded as if it were the value
        # that was removed - and rebuilding from host + placeholder produced a URL that never existed
        # (https://www.fotmob.com/not_permitted_source). A link like that is checkable and false, which is worse than
        # a value that stays missing: the evidence has to be the URL, not something to assemble a URL out of.
        path = str(node.get('value_source_banned_was') or '').strip()
        if path.startswith('http://') or path.startswith('https://'):
            return path
        return None

    def walk(node):
        if isinstance(node, dict):
            if any(k in node for k in BANNED_RESIDUE):
                rebuilt = url_for(node)
                current = str(node.get('source_url') or '')
                if current and current != NOT_PERMITTED_SOURCE:
                    # The row already names a page: it is the value, the residue is only a note about a removal
                    # that no longer describes this field.
                    out['kept'] += 1
                    for k in BANNED_RESIDUE:
                        node.pop(k, None)
                elif rebuilt:
                    node['source_url'] = rebuilt
                    out['restored'] += 1
                    for k in BANNED_RESIDUE:
                        node.pop(k, None)
                else:
                    # Owner 2026-12-15 11:40 Cairo (parent): nothing to restore from - 601 rows carried
                    # `value_source_banned_was = not_permitted_source`, the placeholder recorded as if it were the
                    # value that was removed, so no URL can be rebuilt. The residue goes anyway: it is a claim about
                    # a rule that no longer exists, and a published file that says "this came from a banned host"
                    # tells the screen a source is forbidden when the user has authorised every source.
                    out['unrestorable'] += 1
                    for k in BANNED_RESIDUE:
                        node.pop(k, None)
            # the placeholder itself, wherever it stands: a field whose whole value is `not_permitted_source` is a
            # value that was removed for a rule nobody holds any more. It is deleted, not published as a word.
            # any field that NAMES the placeholder or carries it in its value, in any shape: a published file that
            # mentions the word at all is a file that tells a reader a source is forbidden.
            for k in [k for k, v in list(node.items())
                      if (isinstance(v, str) and (NOT_PERMITTED_SOURCE in v or
                                                  any(res in v for res in BANNED_RESIDUE)))
                      or any(tok in str(k) for tok in (NOT_PERMITTED_SOURCE,) + BANNED_RESIDUE)]:
                node.pop(k, None)
                out['placeholder_removed'] = out.get('placeholder_removed', 0) + 1
            # 2026-12-15 11:41 Cairo (parent): the residue also rides in FLAT dotted keys - `stopped.reasons`
            # carried `coaches.away.value_source_banned_host` and its `_was.at` / `_was.host_removed` children, 20k
            # of them in one index - so a key that NAMES a residue field is a residue field, wherever it sits.
            for k in [k for k in list(node) if any(res in str(k) for res in BANNED_RESIDUE)]:
                node.pop(k, None)
                out['residue_removed'] = out.get('residue_removed', 0) + 1
            for v in list(node.values()):
                walk(v)
        elif isinstance(node, list):
            # a list of field NAMES carries the residue as strings: `stopped.fields` held 9376 entries naming
            # `coaches.away.value_source_banned_host` and its children. A string that names a residue field is a
            # residue field, so it leaves the list with the keys that held it.
            keep = [v for v in node
                    if not (isinstance(v, str) and (NOT_PERMITTED_SOURCE in v
                                                    or any(res in v for res in BANNED_RESIDUE)))]
            if len(keep) != len(node):
                out['placeholder_removed'] = out.get('placeholder_removed', 0) + (len(node) - len(keep))
                node[:] = keep
            for v in node:
                walk(v)

    walk(doc)
    return out


def assert_no_banned_sources(doc, path=None):
    """Refuse to publish a document that still carries a banned source. Names the file and the host."""
    hits = find_banned_sources(doc)
    if hits:
        first = hits[0]
        raise BannedSource('%s: %d value(s) from a source the policy does not permit, first at %s (%s)'
                           % (path or 'document', len(hits), first['path'], first['host']))


class StaleWrite(RuntimeError):
    """The document about to be written is older than the one already published."""


def _without_the_host(url):
    """The path of a url with the scheme and the host cut off. `/p.png` says what was there; it cannot be loaded."""
    text = str(url or '')
    if '://' not in text:
        return ''
    rest = text.split('://', 1)[1]
    return ('/' + rest.split('/', 1)[1]) if '/' in rest else ''


def record_banned_source(node, was):
    """Record on the row what a forbidden reference held - once - and never record the marker as the page.

    The first page wins. A second pass over a document that was already scrubbed used to overwrite
    `value_source_banned_was` with whatever the reference held at that point, and the reference had already been
    replaced by `not_permitted_source`, so the page the value came from was replaced by the marker that exists to
    say a page was removed. Measured on `match_center.json` in `1065a0c5e` (2026-12-11T05:23Z): 582 rows went from
    `https://www.fotmob.com/...` to `not_permitted_source` in one commit, and the file now answers "which page?"
    with the marker on 579 rows and with a URL on three.

    Only a value that is a reference on a forbidden host is evidence. The marker is not a page, an empty value is
    not a page, and a row that already carries a page keeps it. Returns the value it recorded, or None when it
    recorded nothing.
    """
    if not isinstance(node, dict) or not is_banned_source(was):
        return None
    # Owner 2026-12-13 (parent): the record of a refused reference may not carry the reference. A field that holds
    # the full url and calls itself a record is still a full url in a published file, and a rule with one written
    # exception is a rule the next person adds a second exception to. The record keeps the shape of what was refused
    # and not the way to reach it: `was` is the path with the host cut off, and `host_removed` says why it is short.
    if not node.get('value_source_banned_was'):
        node['value_source_banned_was'] = {
            'was': _without_the_host(was),
            'host_removed': True,
            'reason': 'banned_domain',
            'at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
        }
    node.setdefault('value_source_banned_host', _host(was))
    return was


def scrub_provenance_banned_sources(doc):
    """Replace a claim's reference on a forbidden host, and keep on the row what it was.

    Owner 2026-12-11: "النضف بيقول إن القيمة كانت من مصدر مش مسموح - مش بيشيلها في صمت." So the reference does not
    disappear: `source_url` becomes NOT_PERMITTED_SOURCE and the value it held is kept beside it in
    `value_source_banned_was` with its host. A reader who asks "فين المرجع؟" finds the answer on the row, not in a log
    nobody keeps.

    Claims only. A crest URL is an image the app displays and it is a different defect with its own name in the
    gate; blanking every badge would be the worse one.

    Every `source_url` in the document, not only the ones under a `_provenance` key. Measured on the tree at
    2026-12-11T03:57Z: 535 references were recorded because they sat under `_provenance`, and 2 more sat under
    `kickoff_evidence.fotmob_read.source_url` and were recorded by nothing - the guard did not look there and the gate
    skips a path that is not a provenance key, so between them the two references were invisible.

    Returns [(path, host, was)] so the caller can print how many moved - a scrub nobody can see is a scrub that gets
    argued about a week later.
    """
    hits = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                sub = '%s.%s' % (path, k) if path else str(k)
                if k == 'source_url' and is_banned_source(v):
                    record_banned_source(node, v)
                    node['source_url'] = NOT_PERMITTED_SOURCE
                    hits.append((sub, _host(v), v))
                else:
                    walk(v, sub)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, '%s[%d]' % (path, i))

    walk(doc, '')
    return hits


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _updated_at(doc):
    return (doc or {}).get('updated_at')


def assert_not_stale(path, new_doc):
    """Refuse to write `new_doc` when the file on disk already carries a newer `updated_at`.

    A missing file, a missing `updated_at` on either side, or an equal stamp is not stale: the guard only
    stops a visible step backwards, because that is the case that silently reverts other lanes' work.
    """
    if not os.path.exists(path):
        return
    try:
        old = read_json(path)
    except (OSError, ValueError):
        return
    old_at, new_at = _updated_at(old), _updated_at(new_doc)
    if old_at and new_at and str(new_at) < str(old_at):
        raise StaleWrite('%s: refusing to write updated_at %s over %s' % (path, new_at, old_at))


def _compact_feeds():
    """The feeds `feed_stamp` writes without indentation, read lazily so neither module needs the other at import."""
    try:
        from feed_stamp import COMPACT_FEEDS
        return COMPACT_FEEDS
    except Exception:  # a caller running outside the repo tree still gets a valid document
        return frozenset()


def write_json(path, doc):
    assert_not_stale(path, doc)
    # A banned source is removed before the write and refused after it: the scrub keeps the row, the
    # assert catches whatever shape the scrub did not reach. Both run on every write for that reason.
    for hit in scrub_banned_sources(doc):
        print('source scrubbed: %s was a URL on %s' % (hit['path'], hit['host']))
    assert_no_banned_sources(doc, path)
    tmp = path + '.tmp'
    # Owner 2026-12-18 (parent 03:06): match_center.json was 16,914,657 bytes on the commit this lane wrote and
    # 13,709,224 on the next centre commit, with the same content both times - 3,248,595 bytes of indentation, and
    # the two writers took turns. `feed_stamp.COMPACT_FEEDS` has decided this since 2026-12-13; every writer of a
    # served file asks it here, so there is one rule and one shape.
    _indent = None if os.path.basename(str(path)) in _compact_feeds() else 1
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=_indent,
                  separators=(',', ':') if _indent is None else None)
    os.replace(tmp, path)


def _instant(value):
    """A stamp as an instant, or None when it is not one. No guessing from a format."""
    if not isinstance(value, str) or not value:
        return None
    try:
        d = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _is_older(offered, held):
    """True only when both are instants and the offered one is earlier. An unreadable
    value is not older: it is a different defect, and this guard does not invent one."""
    o, h = _instant(offered), _instant(held)
    return o is not None and h is not None and o < h


def merge_rows(path, rows, fields, key='match_key', top=None, list_key=None):
    """Write only `fields` from `rows` onto the file as it is on disk right now.

    `rows` is the caller's snapshot; the file may be newer. Rows the file does not have are dropped (this
    lane adds no fixtures), fields the caller left None are not written, and every other field - including
    `updated_at` - is whatever the fresh file carries. Returns how many rows changed.
    """
    if not os.path.exists(path):
        return 0
    fresh = read_json(path)
    if list_key is None:
        list_key = 'matches' if 'matches' in fresh else 'rows'
    index = {r.get(key): r for r in (fresh.get(list_key) or []) if r.get(key)}
    changed = 0
    for src in rows or []:
        dst = index.get(src.get(key))
        if dst is None:
            continue
        touched = False
        for f in fields:
            if f in src and src[f] is not None and dst.get(f) != src[f]:
                dst[f] = src[f]
                touched = True
        changed += 1 if touched else 0
    for k, v in (top or {}).items():
        held = fresh.get(k)
        if _is_older(v, held):
            # The newer value stands. The older one is dropped and named here: a silent drop is
            # how five days of commentator work disappeared behind an `updated_at` that moved
            # forward and looked healthy.
            print('STAMP_REFUSED %s %s offered=%r kept=%r' % (path, k, v, held))
            continue
        fresh[k] = v
    write_json(path, fresh)
    return changed


def main():
    """Run the guard on itself: the guards lane calls this file with no arguments.

    A guard that is never executed is the defect `guard_callers` exists for, so this one proves its own two
    rules in a temporary directory: an older document is refused, and a field-merge keeps the newer file's
    other fields. It touches nothing in the repo.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_center.json')
        write_json(path, {'updated_at': '2026-12-08T22:19:12Z',
                          'matches': [{'match_key': 'K', 'state': 'finished', 'commentator_ar': None}]})
        try:
            write_json(path, {'updated_at': '2026-12-08T21:40:15Z', 'matches': []})
            print('FAIL publish_guard: an older updated_at was written')
            return 1
        except StaleWrite:
            pass
        merge_rows(path, [{'match_key': 'K', 'state': 'live', 'commentator_ar': 'x'}],
                   ('commentator_ar',), top={'commentators_checked_at': '2026-12-08T22:22:37Z'})
        doc = read_json(path)
        row = doc['matches'][0]
        if row['commentator_ar'] != 'x' or row['state'] != 'finished' or doc['updated_at'] != '2026-12-08T22:19:12Z':
            print('FAIL publish_guard: the merge did not keep the newer file own fields: %r' % (row,))
            return 1
    # The stamp rule: a merge offering an older top stamp must not overwrite the newer one.
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_live.json')
        write_json(path, {'updated_at': '2026-12-10T22:07:36Z',
                          'commentators_checked_at': '2026-12-10T11:27:50Z',
                          'rows': [{'match_key': 'K'}]})
        merge_rows(path, [{'match_key': 'K'}], ('commentator_ar',),
                   top={'commentators_checked_at': '2026-12-05T16:00:00Z'})
        doc = read_json(path)
        if doc.get('commentators_checked_at') != '2026-12-10T11:27:50Z':
            print('FAIL publish_guard: an older top stamp overwrote a newer one: %r'
                  % (doc.get('commentators_checked_at'),))
            return 1
        # and a newer stamp still writes
        merge_rows(path, [{'match_key': 'K'}], ('commentator_ar',),
                   top={'commentators_checked_at': '2026-12-11T00:30:00Z'})
        if read_json(path).get('commentators_checked_at') != '2026-12-11T00:30:00Z':
            print('FAIL publish_guard: a newer top stamp was not written')
            return 1
    print('publish_guard: stale writes refused, older top stamps dropped, field merges keep the newer file')
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main())


def carry_banned_marker(dst, src):
    """Copy a scrubbed reference's marker beside the value it belongs to.

    2026-12-17 (parent 11:53 Cairo): measured on the served `match_h2h.json`, 226 rows published
    `source_url: not_permitted_source` with `value_source_banned_host: None`. The reference had been scrubbed in the
    page file, and the build copied `source_url` alone - so the row arrived saying "this source is not permitted" and
    naming no host. A value and the marker that explains it travel together, or the marker means nothing.

    Copies only fields the source actually has: an absent marker stays absent rather than becoming a null that reads
    like a measured answer.
    """
    if not isinstance(dst, dict) or not isinstance(src, dict):
        return dst
    for key in ('value_source_banned_host', 'value_source_banned_was'):
        if src.get(key) is not None:
            dst[key] = src[key]
    return dst
