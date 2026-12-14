#!/usr/bin/env python3
"""The referee the Egyptian FA announced for a matchday, put on the fixtures that announcement names.

Owner 2026-12-14 (parent), second pass: the source is now the public Arabic newspaper youm7.com, read by
`scripts/read_youm7_referee_crews.py`. The FA's own page is the official announcement, but it answers 403 behind a
Cloudflare challenge, and passing a bot check is not something this repo does - so the FA's record stays in
`data/efa_referee_crews.json` as a one-off reference and nothing fetches it. Everything below about matching,
provenance and refusal applies to either record unchanged; only `PATH` moved to the live one.

Why this exists (parent 2026-12-14 12:18, after the audit): the served centre said `not_appointed_yet` on the
Al Ahly x Petrol Asyut fixture while the FA's referees committee had published the crew the night before -
Ibrahim Mohamed in charge. The appointment was out and the card said it was not. The cause is the source, not the
parser: the lane reads the ysscores match page, that page carries no referee for the fixture, and the reason written
for the empty cell claimed a fact about the world ("not appointed") from a fact about one page ("this page has
none"). Two changes follow from that, and this file is the second one:

  * the empty cell now says `source_carried_nothing` - what was read, not what is true (settle_absent_reasons);
  * the FA's own announcement is read and applied here, which is a source that does print the crew, in Arabic, for
    every match of the matchday, the night before.

The page cannot be fetched by a script: efa.eg answers 403 with a Cloudflare interstitial to a plain HTTP client on
the article, on /wp-json, on /feed and on /sitemap, with a browser user agent, and through a rendering proxy as
well (measured 2026-12-14 12:18-12:19). So this module does not fetch. It applies a record that a reader with a
browser wrote into `data/efa_referee_crews.json`, the same split the venue and referee lane uses for its 365scores
reads: the lane that can reach the page writes the record, the lane that owns match_center.json applies it.

What a crew row is, one per fixture the announcement names:

    {"date_cairo": "2026-12-14", "home_ar": "سموحة", "away_ar": "الزمالك", "referee_ar": "محمد معروف",
     "source_url": "https://www.efa.eg/ar/...", "article_published_cairo": "2026-12-13T23:06:00+02:00"}

How a row is tied to a fixture, and when it refuses: the fixture's own date in Cairo must be the crew's date, the
competition must be an Egyptian one, and both team names must match - by the fold when the two spellings are the
same word, and otherwise when every word of the shorter name is in the longer one, because the FA writes «زد إف
سي» where the centre writes «زد» and «الأهلي» where the centre writes «الأهلي المصري». If more than one fixture on
that date matches, the row is ambiguous and nothing is written: a name on the wrong match is worse than an empty
cell, and `counts.ambiguous` says how many were left alone.

What it never does: write a Latin string into an Arabic field, replace a name that is already on the row, or
transliterate. A name is published only as the announcement printed it, with that page and that article's date
behind it.
"""
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATH = os.path.join(ROOT, 'data', 'youm7_referee_crews.json')
PATH_LABEL = 'data/youm7_referee_crews.json'
SCHEMA = 'referee-crews/1'
ARABIC_RE = re.compile(r'[\u0600-\u06ff]')


def _load_json(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def load(path=PATH):
    """The crew rows a reader recorded, and nothing else. A row without a name, a date or both teams is dropped."""
    doc = _load_json(path)
    rows = []
    rows_in = doc.get('crew') or doc.get('rows') or doc.get('reads') or []
    if isinstance(rows_in, dict):
        rows_in = list(rows_in.values())
    for r in rows_in:
        if not isinstance(r, dict):
            continue
        # a record carries the fixture's date when it knows it, and the day the story was printed when it does
        # not - `_crew_dates` is the one place that difference is resolved
        if r.get('match_key'):
            # a row read from the fixture's own page: it carries the key, and it may carry an honest
            # "the page was read and states no referee" instead of a name
            if r.get('referee_ar') and ARABIC_RE.search(str(r.get('referee_ar'))):
                rows.append(r)
            elif r.get('referee_carried_nothing'):
                rows.append(r)
            continue
        if not ((r.get('date_cairo') or r.get('article_date_cairo'))
                and r.get('home_ar') and r.get('away_ar') and r.get('referee_ar')):
            continue
        if not ARABIC_RE.search(str(r.get('referee_ar'))):
            continue
        rows.append(r)
    return rows


def _cairo_date(kickoff_utc):
    """The fixture's date in Cairo, which is the date the announcement is filed under."""
    s = str(kickoff_utc or '').strip()
    if not s:
        return None
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return dt.astimezone(ZoneInfo('Africa/Cairo')).strftime('%Y-%m-%d')
    except Exception:
        # a fixture with no usable kickoff is not matched rather than matched on a guessed date
        return None


def _words(name):
    """The name's words after the one Arabic fold, with the spaces kept - `ar.key` joins them, which would make
    «زد إف سي» a single word and hide the «زد» inside it."""
    folded = ar.fold(name or '', marks=ar.MARKS_FULL, keep='word')
    return [w for w in re.split(r'\s+', folded) if w]


def _same_club(a, b):
    """Two spellings of one club, decided by the fold and never by the eye.

    Same word first. Otherwise the shorter name's words must all appear in the longer one, which is how «زد» matches
    «زد إف سي» and «الأهلي» matches «الأهلي المصري». A single-letter overlap is not a match: every word of the
    shorter name has to be at least two characters, so «زد» is the shortest thing this accepts.
    """
    ka, kb = ar.key(a or ''), ar.key(b or '')
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    wa, wb = _words(a), _words(b)
    short, long_ = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    if not short or any(len(w) < 2 for w in short):
        return False
    return all(any(_bare(w) == _bare(v) for v in long_) for w in short)


def _bare(word):
    """A word without the weak letters that Arabic club spellings disagree about.

    «بتروجت» and «بتروجيت» are one club and no fold joins them, because the difference is a letter inside the
    word rather than a hamza or a ta marbuta. Dropping ي و ا (and their forms) before comparing is what makes the
    two one word; the date, the competition and the other team on the fixture are what keep this from joining two
    clubs that are genuinely different.
    """
    return re.sub(r'[\u0649\u064a\u0648\u0627\u0623\u0625\u0622]', '', word)


def _crew_dates(crew):
    """The fixture dates a crew row may be about.

    A record that states the fixture's date is taken at its word. A record that carries only the day the story was
    printed is about the match that day or the next one: a crew is announced the night before, which is why the
    article that named today's four referees is dated 2026-12-13.
    """
    if crew.get('date_cairo'):
        return {str(crew.get('date_cairo'))}
    printed = str(crew.get('article_date_cairo') or '')
    if not printed:
        return set()
    out = {printed}
    try:
        from datetime import date, timedelta
        y, m, d = (int(x) for x in printed.split('-'))
        out.add((date(y, m, d) + timedelta(days=1)).strftime('%Y-%m-%d'))
    except Exception:
        pass
    return out


def _is_egyptian(rec):
    return 'مصر' in str(rec.get('competition_ar') or '') or 'مصر' in str(rec.get('competition_full_ar') or '')


def match(rec, crews):
    """The one crew row this fixture's own facts select, or None when none or more than one does."""
    key = str(rec.get('match_key') or '')
    by_key = [c for c in crews if c.get('match_key') and str(c.get('match_key')) == key]
    if by_key:
        return by_key[0] if len(by_key) == 1 else None
    date = _cairo_date(rec.get('kickoff_utc')) or str(rec.get('date') or '')[:10]
    if not date or not _is_egyptian(rec):
        return None
    # the pair may be printed in either order: the announcement said «الزمالك وسموحة» for the fixture the centre
    # draws as «سموحة × الزمالك». Both names still have to match, so the order is not what identifies the fixture.
    hits = [c for c in crews
            if date in _crew_dates(c)
            and ((_same_club(rec.get('home_ar'), c.get('home_ar'))
                  and _same_club(rec.get('away_ar'), c.get('away_ar')))
                 or (_same_club(rec.get('home_ar'), c.get('away_ar'))
                     and _same_club(rec.get('away_ar'), c.get('home_ar'))))]
    if len(hits) == 1:
        return hits[0]
    return None


# The publication a record row came from, read off the page it names. A record that carries no `source` still
# carries the url it was read from, and the host in that url is evidence; a default is not.
_HOST_TOKENS = {'ysscores.com': 'ysscores', 'youm7.com': 'youm7.com', '365scores.com': '365scores',
                'filgoal.com': 'filgoal.com', 'kooora.com': 'kooora.com'}


def host_of(url):
    """The publication a url names, as the token a provenance uses. Empty when the url names none."""
    m = re.search(r'https?://([^/]+)/?', str(url or '').strip())
    if not m:
        return ''
    host = m.group(1).lower()
    if host.startswith('www.'):
        host = host[4:]
    return _HOST_TOKENS.get(host, host)


def repair_provenance_sources(rows, counts=None):
    """Correct the publication on every row that already carries a provenance, from the page it names.

    A name attributed to a page that never printed it is the same defect as a name nobody can check. On 2026-12-14
    twelve rows on match_center carried `source: youm7.com` beside a `source_url` on ysscores: the source had been
    defaulted by the code that filled them. The repair inside `apply` only reaches a row a crew record still matches,
    and those twelve have no record, so it never reached them. This pass is independent of any record: it walks every
    row, reads the host out of the row's own `source_url`, and writes it as the source. The name is not touched - only
    the attribution is corrected - and the old value is kept verbatim in `source_repaired_from`. A row with no
    `source_url` gets `null`: no url is no evidence, and a default is exactly how the wrong one got there.
    """
    fixed = 0
    counts = counts if counts is not None else {}
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        prov = rec.get('referee_ar_provenance')
        if not isinstance(prov, dict):
            continue
        current = prov.get('source')
        # Only a source that names a publication is repaired. `live_lane`, `match_details`, `venue_ref` and
        # `ysscores_ref` name the lane or the record a name came from, not a page, and rewriting those to a host
        # would delete the distinction they carry. Measured 2026-12-14 22:08Z: an unqualified pass rewrote 315 rows,
        # 303 of them lane labels that were right. A domain token (`youm7.com`) is the thing that can contradict the
        # page the row names, so a dot is the test.
        if current is None or '.' not in str(current):
            continue
        # a record file is not a publication: `data/referee_names_ar.json` carries a dot and was rewritten to a host by
        # the first version of this pass, which took 30 right rows with it. A host token is a host: no slash, no `.json`.
        cur = str(current)
        if '/' in cur or cur.endswith('.json'):
            continue
        new = host_of(prov.get('source_url')) or None
        if current == new:
            continue
        prov['source_repaired_from'] = current
        prov['source'] = new
        if new is None:
            prov['source_absent_reason'] = 'no_source_url'
            counts['repaired_to_null'] = counts.get('repaired_to_null', 0) + 1
        else:
            counts['repaired_to_host'] = counts.get('repaired_to_host', 0) + 1
        fixed += 1
    counts['repaired'] = fixed
    return fixed


def source_of(crew):
    stated = str((crew or {}).get('source') or '').strip()
    if stated:
        return stated
    m = re.search(r'https?://([^/]+)/?', str((crew or {}).get('source_url') or ''))
    if not m:
        return ''
    host = m.group(1).lower()
    if host.startswith('www.'):
        host = host[4:]
    return _HOST_TOKENS.get(host, host)


def apply(rec, crews, set_venue_name=None, counts=None, label=None):
    """Write the announced referee onto the row, with the announcement's page and date behind it.

    `set_venue_name` is the build's own writer, passed in so this module never owns a second way of putting a name
    on a row: it keeps the value it replaced, refuses a Latin string in an Arabic field, and lets the lane that
    gave a name replace its own older one. Fills an empty cell only.
    """
    crew = match(rec, crews or ())
    if not crew:
        return 0
    if counts is not None:
        counts['matched'] = counts.get('matched', 0) + 1
    if (rec.get('referee_ar') or '').strip():
        if counts is not None:
            counts['already_named'] = counts.get('already_named', 0) + 1
        # the name stays; the attribution is repaired when the record says the same name came from another page.
        # 2026-12-14: ten rows published a name with `youm7.com` behind it because the record that filled them
        # carried no `source` and the applier had a default. A name attributed to a page that never printed it is
        # the same defect as a name nobody can check, so the provenance is corrected even though the value is not.
        held = str(rec.get('referee_ar') or '').strip()
        if held == str(crew.get('referee_ar') or '').strip():
            prov = rec.get('referee_ar_provenance') or {}
            src = source_of(crew)
            if src and prov.get('source') != src:
                rec['referee_ar_provenance'] = {
                    'source': src, 'source_label': label or PATH_LABEL,
                    'source_url': crew.get('source_url'),
                    'read_at_utc': crew.get('read_at_utc') or crew.get('article_published_cairo'),
                    'source_repaired_from': prov.get('source'),
                }
                if counts is not None:
                    counts['provenance_repaired'] = counts.get('provenance_repaired', 0) + 1
                return 0
        return 0
    name = str(crew.get('referee_ar') or '').strip()
    if not name or not ARABIC_RE.search(name):
        # the page was read and states no referee. That is a different fact from "no source", and the row's reason
        # is rewritten to say it - with the read time, so a reader can see when somebody last looked.
        if crew.get('referee_carried_nothing') and not (rec.get('referee_ar') or '').strip():
            at = crew.get('read_at_utc')
            rec['referee_ar_absent'] = 'sources_read_none_named_one'
            rec['referee_ar_absent_reason'] = 'read_carried_nothing'
            rec['referee_ar_absent_note'] = (
                'the fixture\'s own page was read on %s (%s) and states no referee'
                % (at or 'an unrecorded time', crew.get('source_url') or 'no url'))
            rec['referee_ar_read_attempt'] = {'at': at, 'url': crew.get('source_url'),
                                              'outcome': 'read', 'lane': 'row_page_reads'}
            if counts is not None:
                counts['carried_nothing'] = counts.get('carried_nothing', 0) + 1
        return 0
    witness = {'source_url': crew.get('source_url'),
               'read_at_utc': crew.get('read_at_utc') or crew.get('article_published_cairo')}
    # the row says which publication printed it; the label says which record it was applied from. Neither is
    # guessed here, because a provenance that names the wrong file is worse than none.
    # the source is the publication the row was read from. It is never defaulted to whichever record happens to be
    # loaded first: on 2026-12-14 a record written by the row-page lane landed with `youm7.com` as its source
    # because the row carried no `source` and this line had a default. A name is published only when the record
    # says where it came from - otherwise the provenance is a guess wearing a source's clothes.
    source = source_of(crew)
    if not source:
        if counts is not None:
            counts['refused_no_source'] = counts.get('refused_no_source', 0) + 1
        return 0
    label = label or PATH_LABEL
    if set_venue_name is not None:
        wrote = set_venue_name(rec, 'referee_ar', name, source, label, witness=witness)
    else:
        rec['referee_ar'] = name
        rec['referee_ar_provenance'] = {'source': source, 'source_label': label,
                                        'source_url': witness.get('source_url'),
                                        'read_at_utc': witness.get('read_at_utc')}
        wrote = 1
    if wrote or (rec.get('referee_ar') or '').strip() == name:
        # the cell is no longer absent, so the reason for its absence goes with it. A row that keeps
        # `not_appointed_yet` beside a name is the defect this file exists to end.
        for k in ('referee_ar_absent', 'referee_ar_absent_reason', 'referee_source_absent'):
            rec.pop(k, None)
        if counts is not None:
            counts['filled'] = counts.get('filled', 0) + 1
    return wrote


def apply_all(rows, crews, set_venue_name=None, quiet=False, label=None):
    """Apply the record to every row, and print what it did by name so a build log is not silent about a miss."""
    counts = {'matched': 0, 'filled': 0, 'already_named': 0}
    dates = {}
    for rec in rows or ():
        if isinstance(rec, dict):
            d = _cairo_date(rec.get('kickoff_utc')) or str(rec.get('date') or '')[:10]
            if d:
                dates.setdefault(d, []).append(rec)
    filled = sum(apply(rec, crews, set_venue_name=set_venue_name, counts=counts, label=label)
                 for rec in (rows or ()) if isinstance(rec, dict))
    # a crew row that no fixture took is the number a reader asks for next: it is either a matchday not in the
    # centre yet or a name that did not find its match, and the two are told apart by the date being in the centre.
    taken = set()
    for rec in (rows or ()):
        if isinstance(rec, dict):
            c = match(rec, crews or ())
            if c is not None:
                taken.add(id(c))
    unmatched = [c for c in (crews or ()) if id(c) not in taken]
    if not quiet:
        print('efa crews: %d row(s) in the record · %d fixture(s) matched · %d filled · %d already had a name · '
              '%d crew row(s) no fixture took' % (len(crews or ()), counts['matched'], filled,
                                                  counts['already_named'], len(unmatched)))
    return filled


if __name__ == '__main__':
    argv = sys.argv[1:]
    doc = _load_json(PATH)
    crews = load()
    print('%s · schema %s · read %s · %d crew row(s)'
          % (os.path.relpath(PATH, ROOT), doc.get('schema'), doc.get('read_at_utc'), len(crews)))
    centre = _load_json(os.path.join(ROOT, 'match_center.json'))
    rows = centre.get('matches') or []
    if rows:
        apply_all(rows, crews)
        counts = {}
        repaired = repair_provenance_sources(rows, counts)
        print('provenance sources: %d row(s) repaired (%d to a host, %d to null) - the name is never changed here'
              % (repaired, counts.get('repaired_to_host', 0), counts.get('repaired_to_null', 0)))
        if repaired and '--write' in argv:
            # Owner 2026-12-15 (parent 00:17 Cairo): the file is written by the same writer the build uses, never by
            # json.dump. A repair that re-serialised the whole document would make every later diff unreadable and
            # would leave the feed's own markers (updated_at, last_read_at, content_updated_at) saying what this
            # script happened to print instead of what the build stamped.
            import feed_stamp
            centre['matches'] = rows
            changed, marker = feed_stamp.save_feed(os.path.join(ROOT, 'match_center.json'), centre)
            print('wrote match_center.json through feed_stamp.save_feed at %s (changed: %s)' % (marker, changed))
