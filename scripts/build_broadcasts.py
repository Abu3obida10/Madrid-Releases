#!/usr/bin/env python3
"""Add a deduped `broadcasts` array to every match_channels row.

Parent 2026-12-06 00:23Z: one match can air on several platforms and each platform has its own
commentator (MBC Shahid, StarzPlay, Shasha, STC, beIN...), so a single channel value per match is wrong.
`broadcasts` = [{platform, channel, commentator_ar}] is the full truth; the old single fields stay untouched
as the primary value the app already reads (and match_center.channel_ar remains the display field).

Rules taken from the parent's message:
  1. the array is the full truth; singles are not rewritten here (additive change only).
  2. no duplicates: the same platform + channel + commentator appears once. The user complained about
     "beIN 1" repeated, so dedupe is on the triple, and channel spellings are normalised for the comparison.

`platform` is taken from the pair when it carries one, otherwise from the file's own platform_aliases table
(channel name -> platform). Nothing is invented: a channel that matches no alias keeps platform null.

Usage: build_broadcasts.py [--write]     (default: report only)
"""
import json
import channel_display  # noqa: E402  one spelling per channel key
import feed_stamp
import os
import re
import sys

import name_match
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import person_name  # noqa: E402  one matcher for a person's name, shared with the centre and details lanes

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MC = os.path.join(ROOT_DIR, 'match_channels.json')
if not os.path.exists(MC):
    MC = '/downloads/match_channels.json'
ALIAS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'channel_alias_ar.json')


def channel_ids():
    """label -> channel/platform id, so 'بي إن سبورت 1' and 'beIN SPORTS 1' are one channel.

    Owner 2026-12-06: the same channel written in Arabic and English on one card is duplication, and a
    duplicated row on the screen is a hard rule broken. The id comes from channel_alias_ar.json, which
    already keeps the Turkish beIN feeds apart from the Qatari Xtra channels.
    """
    out = {}
    try:
        for a in json.load(open(ALIAS, encoding='utf-8'))['aliases']:
            lab = a.get('app_name')
            cid = a.get('channel_id') or a.get('platform_id')
            if lab and cid:
                out.setdefault(norm(lab), cid)
    except Exception:  # noqa: BLE001
        pass
    return out


def is_arabic(s):
    return any('\u0600' <= ch <= '\u06ff' for ch in (s or ''))


def norm(s):
    return ar.fold(s, form=None, letters=ar.LETTERS_NO_TA, keep=r'[^0-9a-z\u0600-\u06ff]+')


def short_source(v):
    """The machine-comparable key for a source string: 'btolat (list)' -> 'btolat', 'ysscores.com/ar/match/9' -> 'ysscores'.

    Owner 2026-12-07: the field is there to be compared, so it carries the short key. Nothing is lost by shortening
    it - the raw string stays in commentator_sources / commentator_evidence on the same pair. A string with no
    obvious short form (two sources in one label, or a name with no domain) is kept as it is rather than given an
    invented key.
    """
    raw = (v or '').strip()
    if not raw:
        return None
    m = re.match(r'^([a-z0-9][a-z0-9-]*)\.([a-z]{2,6})(?:\b|/)', raw, re.I)
    if m:
        return m.group(1).lower()
    s = raw.split('(')[0].split('/')[0].strip()
    if '+' in s or ',' in s:
        return raw
    s = s.strip(' .:,-_').lower()
    if not s or re.search(r'[\u0600-\u06ff]', s):
        return raw
    return s


def commentator_source_of(pair):
    """Which source supplied this pair's commentator name, read from provenance the pair already carries.

    Owner 2026-12-07: only 29 of 308 pairs said where the name came from, so a wrong name could not be traced
    back to the page that showed it. Two fields on the pair already record it and only those are read:
    `commentator_sources` (the sources the name was seen in) and `commentator_evidence` (source -> the name
    it showed, with url and read time). One recorded source is that source; several are left empty rather
    than picked between.

    `sources` and `source_label` are deliberately NOT read. They record where the row's channel came from, and
    on the pairs that carry both they name a different source than the commentator's own record does (a row
    whose sources are btolat carries a name read off the ysscores match page). Filling from them would invent
    provenance, which is the one thing this field must not do.
    """
    if not (pair.get('commentator') or '').strip():
        return None
    seen = pair.get('commentator_sources')
    if isinstance(seen, str):
        seen = [seen]
    seen = [s for s in (seen or []) if isinstance(s, str) and s.strip()]
    if len(seen) == 1:
        return seen[0].strip()
    if seen:
        return None
    ev = pair.get('commentator_evidence')
    if isinstance(ev, dict) and len(ev) == 1:
        only = next(iter(ev))
        if not (isinstance(only, str) and only.strip()):
            return None
        # the evidence has to show this pair's name: a source whose evidence carries a different name did
        # not supply it, and saying it did would be a wrong source rather than a missing one.
        shown = (ev[only] or {}).get('name') if isinstance(ev[only], dict) else None
        if shown and norm(shown) != norm(pair.get('commentator')):
            return None
        return only.strip()
    return None


def fill_commentator_sources(rows):
    """Write pairs[].commentator_source where the pair's own record names one source.

    Additive only: a pair that already carries a value keeps it (the lane that wrote it knew the page it
    read), the commentator itself is never touched here, and a pair with no single recorded source stays
    empty instead of being given a plausible one.
    """
    filled = 0
    for r in rows:
        for p in r.get('pairs') or []:
            if not isinstance(p, dict):
                continue
            cur = (p.get('commentator_source') or '').strip()
            if cur:
                # a pair that already names a source keeps naming it; only the key form is applied
                key = short_source(cur)
                if key and key != cur:
                    p['commentator_source'] = key
                continue
            key = short_source(commentator_source_of(p))
            if key:
                p['commentator_source'] = key
                filled += 1
    return filled


def build_platform_index(aliases, exact=None):
    """platform -> normalised alias tokens, longest first so 'starz play' wins over 'stc'-style overlaps.

    Owner 2026-12-09 (parent 00:41 EET): a platform whose numbered channels are channels in their own right (the
    Thmanyah network: «ثمانية» is the platform and the app, «ثمانية 2» and «ثمانية 3» are separate registry channels)
    cannot be named by a token that sits inside every sibling's name. Such a platform is listed under
    platform_aliases_exact and matched against the whole name only; it contributes no token to the index, so it can
    never claim «ثمانية 2». Every other platform keeps the token matching it has today - beIN, stc and Dubai are not
    touched, because their numbered channels are the platform's channels.
    """
    exact_only = set(exact or {})
    idx = []
    for platform, names in (aliases or {}).items():
        if platform in exact_only:
            continue
        toks = {norm(platform)} | {norm(n) for n in names}
        for t in toks:
            if t:
                idx.append((t, platform))
    idx.sort(key=lambda x: -len(x[0]))
    return idx


def platform_exact(channel, exact):
    """The platform of a name that is listed exactly under platform_aliases_exact, or None.

    Compared as whole words through name_match, not as folded strings: «ثمانية 2» and «ثمانية» are different names,
    and a comparison that drops the separator cannot say so.
    """
    want = name_match.words(channel)
    if not want:
        return None
    for platform, names in (exact or {}).items():
        for s in [platform] + list(names or []):
            if s and name_match.words(s) == want:
                return platform
    return None


def platform_of(channel, idx, exact=None):
    got = platform_exact(channel, exact)
    if got:
        return got
    n = norm(channel)
    if not n:
        return None
    for tok, platform in idx:
        if tok and tok in n:
            return platform
    return None


def choose_platform(stated, from_centre, inferred, carried):
    """(value, state): the pair's own field, then the centre, then the name (marked), then the published row.

    2026-12-16 (parent 23:00 EET): the order is the point. A source beats a read of the centre, a read of the centre
    beats a guess from the name, and a guess is never allowed to look like either: `inferred_from_name` travels with
    it. `carried` keeps the value the published file already shows for this channel.
    """
    if stated:
        return stated, ''
    if from_centre:
        return from_centre, 'centre'
    if inferred:
        return inferred, 'inferred_from_name'
    if carried:
        return carried, 'carried'
    return None, ''


def centre_platforms(path=None):
    """{(match_key, folded channel name): platform} from the centre - the source, not an inference.

    2026-12-16 (parent 23:00 EET): the pair's own field is the source. When it is silent the centre is asked for the
    same match and the same channel, because the centre states `channel_id` and `platform` together. Only when the
    centre is silent too does the name-derived value stay, and it is written with `platform_state:
    inferred_from_name` so a reader can tell a source from a guess.
    """
    path = path or os.path.join(ROOT_DIR, 'match_center.json')
    out = {}
    try:
        rows = json.load(open(path, encoding='utf-8')).get('matches') or []
    except Exception:  # noqa: BLE001 - no centre, no source: the pair and the name rule still run
        return out
    for r in rows:
        mk = r.get('match_key')
        for c in (r.get('channels') or []):
            plat = c.get('platform')
            if not plat:
                continue
            name = c.get('name') or ''
            if name:
                out.setdefault((mk, norm(name)), plat)
            if c.get('channel_id'):
                out.setdefault((mk, 'id:' + str(c['channel_id'])), plat)
    return out


def main():
    write = '--write' in sys.argv
    doc = json.load(open(MC))
    idx = build_platform_index(doc.get('platform_aliases'), doc.get('platform_aliases_exact'))
    _centre = centre_platforms()
    exact_plat = doc.get('platform_aliases_exact') or {}
    ids = channel_ids()
    rows = doc['matches']
    stats = {'rows': len(rows), 'with_broadcasts': 0, 'entries': 0, 'platform_from_centre': 0,
             'platform_inferred': 0, 'platform_null': 0, 'dupes_dropped': 0, 'multi_platform_rows': 0,
             'singles_filled': 0, 'merged_spellings': 0}
    # a platform the alias table cannot name is carried over from the published row for
    # the same channel instead of being written as null - the card prints this field.
    _prev_plat = {}
    try:
        for _m in (json.load(open(MC, encoding='utf-8')).get('matches') or []):
            for _b in (_m.get('broadcasts') or []):
                if _b.get('platform') and _b.get('channel'):
                    _prev_plat[(_m.get('match_key'), norm(_b['channel']))] = _b['platform']
    except Exception:  # noqa: BLE001
        _prev_plat = {}

    for r in rows:
        out, seen, by_id = [], set(), {}
        for p in (r.get('pairs') or []):
            ch = p.get('channel')
            com = p.get('commentator')
            if not ch and not com:
                continue
            _mk = r.get('match_key')
            # the name first, then the registry id the name folds to: the centre prints its own spelling of the
            # channel, so «MBC شاهد» and «إم بي سي شاهد رياضة» are one channel and must reach one platform.
            _from_centre = _centre.get((_mk, norm(ch)))
            if not _from_centre:
                _cid = ids.get(norm(ch))
                if _cid:
                    _from_centre = _centre.get((_mk, 'id:' + str(_cid)))
            plat, plat_state = choose_platform(p.get('platform'), _from_centre,
                                               platform_of(ch, idx, exact_plat),
                                               _prev_plat.get((_mk, norm(ch))))
            if plat_state == 'centre':
                stats['platform_from_centre'] += 1
            elif plat_state == 'inferred_from_name':
                stats['platform_inferred'] += 1
            elif plat_state == 'carried':
                stats['platform_carried'] = stats.get('platform_carried', 0) + 1
            key = (norm(plat), norm(ch), norm(com))
            if key in seen:
                stats['dupes_dropped'] += 1
                continue
            seen.add(key)
            # one channel under two spellings: same id, and no commentator lost. Two different
            # commentators on one channel is a disagreement, and both stay visible.
            cid = ids.get(norm(ch))
            base = (norm(plat), cid) if cid else None
            if base and base in by_id:
                cur = out[by_id[base]]
                # 2026-12-16 (parent 09:52 Cairo): a commentator's name is a person's name, so the question "are
                # these one man" goes to the one matcher. This compared the two spellings through this module's
                # own fold, which is how one man became two names on one card and one on the other.
                same = (not cur['commentator_ar'] or not com
                        or person_name.same_name(cur['commentator_ar'], com))
                if same:
                    if not cur['commentator_ar'] and com:
                        cur['commentator_ar'] = com
                    if is_arabic(ch) and not is_arabic(cur['channel']):
                        cur['channel'] = ch
                    stats['merged_spellings'] = stats.get('merged_spellings', 0) + 1
                    continue
            if base:
                by_id[base] = len(out)
            if not plat:
                stats['platform_null'] += 1
            # the card reads these four fields, so the entry is built with all of them and
            # platform is carried over from the pair as it is, never re-derived to null.
            _entry = {'platform': plat, 'channel': ch, 'commentator_ar': com,
                      'channel_kind': p.get('channel_kind'),
                      'broadcast_scope': p.get('broadcast_scope'),
                      'region': p.get('region')}
            if plat_state:
                _entry['platform_state'] = plat_state
            out.append(_entry)
        r['broadcasts'] = out
        # Parent 2026-12-06 02:27Z: the single fields are the primary value the design promised, so fill them
        # from the first broadcast; leave them null only when the row has no pair at all. match_center.channel_ar
        # stays the worker's field - this only makes the two agree (they already did on 145/145 rows).
        if out and not r.get('channel'):
            r['channel'] = out[0]['channel']
            r['commentator_ar'] = out[0]['commentator_ar']
        if out:
            stats['singles_filled'] += 1
            stats['with_broadcasts'] += 1
            stats['entries'] += len(out)
            if len({norm(b['platform']) for b in out if b['platform']}) > 1:
                stats['multi_platform_rows'] += 1
    # every pair that can say where its commentator name came from says it, and a pair that
    # cannot says nothing. Runs before the write so the field reaches match_channels.json with the pairs.
    stats['commentator_source_filled'] = fill_commentator_sources(rows)
    # the size of the gap stays visible: a pair that carries a name and no source is honest, not finished
    stats['commentator_source_empty'] = sum(
        1 for r in rows for p in r.get('pairs') or []
        if isinstance(p, dict) and (p.get('commentator') or '').strip()
        and not (p.get('commentator_source') or '').strip())
    # 2026-12-07: nothing carrying a source name sits in a file the worker serves. The card is not
    # the only reader, so the two note fields leave match_channels.json for a sidecar under pipeline/ (not
    # served) instead of relying on the card not to print them.
    notes = {}
    side = os.path.join(ROOT_DIR, 'pipeline', 'channels_notes.json')
    try:
        notes = json.load(open(side, encoding='utf-8')).get('matches') or {}
    except Exception:  # noqa: BLE001
        notes = {}
    moved = 0

    # the note is what the card shows, and it was being moved off the row into a
    # sidecar the worker never serves - a sentence written for the screen that reached nothing. The three
    # served sentences carry no source name, so they stay on the row; every other note is still moved, which
    # is what the rule below is actually protecting.
    import re as _re

    def strip(node, path, got):
        """Every copy, not just the row: merged_duplicates carry their own note, and one of those named a source.

        A note with no Latin letters in it is a sentence written for the card and stays; anything else is a
        diagnostic that names a source or a URL and still leaves for the sidecar.
        """
        if isinstance(node, dict):
            for f in ('channel_note', 'commentator_note'):
                if f == 'channel_note' and not _re.search(r'[A-Za-z]', str(node.get(f) or '')):
                    continue
                v = node.pop(f, None)
                if v:
                    got[path + f] = v
            for k, v in node.items():
                strip(v, path + str(k) + '.', got)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                strip(v, path + str(i) + '.', got)

    for r in rows:
        got = {}
        strip(r, '', got)
        if got:
            notes[r.get('match_key') or ''] = got
            moved += 1
    stats['notes_moved'] = moved
    doc['broadcasts_rule'] = ('broadcasts = every platform/channel/commentator pair known for this match, '
                              'deduped on (platform, channel, commentator). The single channel/commentator_ar '
                              'fields stay as the primary value for the app; platform is null when no alias '
                              'in platform_aliases names it.')
    if write:
        # null-guard: a publish may never carry more empty platforms than the file it replaces.
        try:
            _prev = json.load(open(MC, encoding='utf-8'))
            _prev_null = sum(1 for _m in (_prev.get('matches') or [])
                             for _b in (_m.get('broadcasts') or []) if not _b.get('platform'))
        except Exception:  # noqa: BLE001
            _prev = None
            _prev_null = None
        # 2026-12-07 19:35: the alias table is not the only place the file already knows a platform.
        # channel_merge.py has carried a platform from the published row for the same channel since this morning,
        # matched on match_key+name first and name alone second; this build only ever asked the aliases, so a
        # channel the published file already places could come out null here and push the guard below over its
        # limit. Same carry-forward, same order of preference, and the guard keeps its full strength: it still
        # refuses the day a platform the file carries really disappears.
        # Measured 2026-12-07 19:35 on main: it carried 0 and changed no number, because the build had already
        # fallen from 92 nulls to 79 (the file carried 109). It is a net for the next time a channel loses its
        # alias, not the explanation of the 92.
        if _prev is not None:
            _prev_plat = {}
            for _m in (_prev.get('matches') or []):
                for _b in (_m.get('broadcasts') or []):
                    if _b.get('platform') and _b.get('channel'):
                        _prev_plat.setdefault((_m.get('match_key'), norm(_b['channel'])), _b['platform'])
                        _prev_plat.setdefault((None, norm(_b['channel'])), _b['platform'])
            carried = 0
            for _m in (doc.get('matches') or []):
                for _b in (_m.get('broadcasts') or []):
                    if not _b.get('platform') and _b.get('channel'):
                        got = (_prev_plat.get((_m.get('match_key'), norm(_b['channel'])))
                               or _prev_plat.get((None, norm(_b['channel']))))
                        if got:
                            _b['platform'] = got
                            carried += 1
            stats['platform_carried_from_file'] = carried
        # parent instructed, 2026-12-15: an empty `platform` is three different facts, and the registry already
        # says which one this is through `channel_kind`. A platform with no transponder is not a missing frequency
        # - the screen prints «التردد غير متاح» for it today, and the user goes looking for a transponder that does
        # not exist. Only the kinds that sit on a satellite can be missing one.
        _kinds = ('app', 'tv', 'both', 'discovered', 'terrestrial')
        _null_by_kind = {}
        for _m in (doc.get('matches') or []):
            for _b in (_m.get('broadcasts') or []):
                if not _b.get('platform'):
                    _k = str(_b.get('channel_kind') or '').strip().lower() or 'unknown'
                    _null_by_kind[_k] = _null_by_kind.get(_k, 0) + 1
        _new_null = sum(v for k, v in _null_by_kind.items() if k in ('tv', 'both', 'discovered', 'unknown'))
        print('platform null by kind: %s (a platform needs none; tv/both/discovered do)'
              % json.dumps(_null_by_kind, ensure_ascii=False, sort_keys=True))
        if _prev_null is not None and _new_null > _prev_null:
            print('REFUSED: platform null would grow %d -> %d on the kinds that carry one (%s). Fix the build, '
                  'do not publish.' % (_prev_null, _new_null, ', '.join(sorted(_null_by_kind))))
            return 1
        # Pipeline parent 2026-12-11: the registry publishes one key and one display name per channel, but this file
        # still carried the same channel under two spellings (2 keys, one of them a casing difference alone).
        # The rule lives in channel_display.py; it runs on the rows this lane is about to write, so the next
        # build cannot put the second spelling back, and it reports what it rewrote instead of changing quietly.
        stats['channel_spellings'] = channel_display.one_spelling(rows)
        feed_stamp.save_feed(MC, doc, scope={'merged': False, 'by': 'build_broadcasts'})
        os.makedirs(os.path.dirname(side), exist_ok=True)
        json.dump({'schema': 'channels-notes/1',
                   'updated_at': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime()),
                   'note': ('diagnostics kept out of the served match_channels.json: a client that reads the '
                            'file directly must not be able to print a note, and some notes named a source'),
                   'matches': notes}, open(side, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', MC, 'and', side)
    print(' '.join('%s=%s' % (k, v) for k, v in stats.items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
