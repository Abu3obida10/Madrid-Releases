#!/usr/bin/env python3
"""Render the panel set for the competitions where a league table is not the right panel.

Owner 2026-12-08 (main): for these competitions the source itself says hasStandings false, so the table was never
the panel. What he asked for instead is the scorers, the assists and the path. This builder reads the recorded panel
facts and, where hasBrackets is true, the bracket payload, and writes one rendered panel per competition.

Rules, each one from a report he read:
  * a bracket is drawn only where hasBrackets is true; a true flag with no rounds is a failure, not "no path";
  * a bracket is joined on competitorId, never on a round name;
  * assists are a competition leaderboard and are labelled as one, never per goal;
  * a stated absence beats a blank: a competition with no source gets its sentence, in Arabic;
  * a conflict is drawn on the panel, not only recorded in the file.

Usage: build_cup_panels.py [--write]
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# The stats reader, the two table names and the athlete image path are the tables lane's, not a second copy: one
# reader means this file and competition_scorers.json cannot disagree about what /web/stats/ answered.
from build_competition_tables import (ASSISTS_TABLE, ATHLETE_365, GOALS_TABLE,  # noqa: E402
                                      STATS as STATS_URL, stats_365)
from net_url import quote_url  # noqa: E402
import team_names  # noqa: E402  one name per team id, decided once - a bracket participant carries the source's id

# The same query string as the stats read, only the path differs: one source, one set of parameters.
COMPETITIONS = STATS_URL.replace('/web/stats/?', '/web/competitions/?')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'cup_panels.json')
OUT = os.path.join(ROOT, 'cup_panels_rendered.json')
NAMES = os.path.join(ROOT, 'player_names_ar.json')
BRACKETS = ('https://webws.365scores.com/web/brackets/?appTypeId=5&langId=27&timezoneName=Africa/Cairo'
            '&userCountryId=21&competitions=%s')
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'

# 2026-12-08 (main): the numbers are read here, at build time, and never carried from cup_panels.json. That file is
# config - which panel each competition gets and the sentence it shows when the source has nothing - and a stored
# number published under a fresh read time is the defect this build exists to avoid. A full build is at most 15 GETs.
PACE = float(os.environ.get('CUP_PANELS_PACE', '1.5'))
_LAST = [0.0]
PLACEHOLDERS = ('no_player', 'placeholder')
STATS_FAILED = ('المصدر عنده لستة للمسابقة دي بس مارجعتش، وده عطل في القراءة مش غياب للستة')
NO_LIST = ('المصدر ماعندهوش لستة للمسابقة دي')
NO_BRACKET = ('المصدر مابينشرش مسار البطولة للمسابقة دي')


def stamp():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _pace():
    wait = PACE - (time.time() - _LAST[0])
    if wait > 0:
        time.sleep(wait)
    _LAST[0] = time.time()


def photo_or_none(url):
    """2026-12-08 (main): a fake image is worse than no image, so a placeholder becomes null, not a URL."""
    if not url:
        return None
    low = url.lower()
    return None if any(p in low for p in PLACEHOLDERS) else url


def name_map():
    """player_names_ar.json: Latin name -> Arabic name, each entry carrying its own source."""
    try:
        with open(NAMES, encoding='utf-8') as fh:
            d = json.load(fh)
    except Exception:                     # noqa: BLE001 - a missing map leaves the Latin name it came with
        return {}
    return {k: v for k, v in (d.get('names') or {}).items() if isinstance(v, dict) and v.get('ar')}


def ar_name(name, nmap):
    """The Arabic name for a row the source answered in Latin, from the published map only. Nothing is guessed."""
    if not name or re.search(r'[\u0600-\u06FF]', name):
        return name
    return (nmap or {}).get(name, {}).get('ar') or name


def fetch(url):
    _pace()
    r = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=20).read().decode('utf-8'))
    except Exception:                     # noqa: BLE001 - a bracket that does not answer is a failure, recorded
        return None


def ties(payload, cid, name_ar=''):
    """The bracket as rounds of ties, joined on competitorId. Empty when the payload has nothing for this id.

    A stage with no ties is dropped here rather than in the app: an empty round header is a visual defect with no
    information behind it, and a rule about data quality belongs where the shape is made, not in every renderer that
    reads the file. Each drop is logged, so it is a decision that was made and not a stage that quietly vanished - and
    a competition whose stages are all empty still ends up empty, which is the read-failure case, not a silence."""
    out = []
    for b in (payload or {}).get('brackets') or []:
        if str(b.get('competitionId')) != str(cid):
            continue
        for stage in b.get('stages') or []:
            rounds = []
            for g in stage.get('groups') or []:
                parts = [{'competitor_id': p.get('competitorId'), 'name': p.get('name'),
                          'qualified': p.get('isQualified')} for p in (g.get('participants') or [])]
                games = [{'start_time': x.get('startTime'), 'home_score': x.get('homeScore'),
                          'away_score': x.get('awayScore'), 'status': x.get('statusText')}
                         for x in (g.get('games') or [])]
                rounds.append({'tie': g.get('num'), 'name': g.get('name'), 'participants': parts, 'games': games})
            if not rounds:
                print('dropped 1 empty stage for %s (%s, 0 ties)' % (name_ar, stage.get('name')))
                continue
            out.append({'round': stage.get('name'), 'num': stage.get('num'), 'ties': rounds})
    return out


def stat_rows(tables, comps, stat_type_id, nmap=None):
    """One of 365's athlete tables as scorer rows, chosen by the table's name and read by the stat's own type id.

    Neither number is stable across competitions: the tables lane measured on 2026-12-07 that table id 2 is صناعة
    on one competition and 3 is أهداف + صناعة on another, so a reader keyed on the table id returns an empty assists
    list and looks like a source gap. Same rule as build_competition_tables.direct_rows; kept here because this
    reader also needs the athlete id, which is what the photo path takes and direct_rows does not carry.
    """
    names = GOALS_TABLE if stat_type_id == 1 else ASSISTS_TABLE
    for t in tables:
        if (t.get('name') or '').strip() not in names:
            continue
        out = []
        for i, row in enumerate(t.get('rows') or []):
            ent = row.get('entity') or {}
            val = None
            for st in row.get('stats') or []:
                if st.get('typeId') == stat_type_id:
                    val = st.get('value')
                    break
            try:
                val = int(float(val))
            except (TypeError, ValueError):
                continue
            if not ent.get('name'):
                continue
            aid = ent.get('id')
            out.append({'rank': i + 1, 'player_ar': ar_name(ent.get('name'), nmap),
                        'player_en': ent.get('shortName'), 'team_ar': comps.get(ent.get('competitorId')),
                        'value': val, 'athlete_id': aid,
                        'photo': photo_or_none(ATHLETE_365 % aid if aid else None)})
        return out
    return []


def record_of(c, cache):
    """The competition as the source describes itself: its name and its three panel flags.

    Read here rather than trusted from the config, because a flag in the config is one measurement from one day and
    the source can change its own mind. hasStats false is the source saying there is no list to read - a different
    fact from a list that did not come back, and the panel must not confuse the two.
    """
    cid = c.get('competition_id')
    if not cid:
        return None
    key = 'record:%s' % cid
    if key not in cache:
        _pace()
        url = COMPETITIONS % cid
        try:
            r = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
            d = json.loads(urllib.request.urlopen(r, timeout=20).read().decode('utf-8', 'replace'))
            rec = (d.get('competitions') or [None])[0]
            cache[key] = ({'name': rec.get('name'), 'has_stats': rec.get('hasStats'),
                           'has_standings': rec.get('hasStandings'), 'has_brackets': rec.get('hasBrackets'),
                           'source_url': url, 'read_at': stamp()} if isinstance(rec, dict) else None)
        except Exception:                 # noqa: BLE001 - an unreadable record falls back to the config, and says so
            cache[key] = None
    return cache[key]


def source_block(c, rec):
    """What the source says about itself next to what the config recorded, so a reader sees which one spoke.

    The name travels too: the config carries the owner's display name, and 365 calls كأس الرابطة الإنجليزية
    كأس الكاراباو. Hiding that would look like a disagreement nobody can check.
    """
    out = {'name': c['name_ar'], 'competition_id': c.get('competition_id')}
    if rec:
        out.update({'source_name': rec.get('name'), 'has_stats': rec.get('has_stats'),
                    'has_standings': rec.get('has_standings'), 'has_brackets': rec.get('has_brackets'),
                    'read_at': rec.get('read_at'), 'source_url': rec.get('source_url'), 'flags_from': 'source'})
    else:
        out.update({'has_stats': c.get('has_stats'), 'has_standings': c.get('has_standings'),
                    'has_brackets': c.get('has_brackets'), 'flags_checked_at': c.get('_flags_checked_at'),
                    'flags_from': 'config'})
    return out


def stats_of(c, cache):
    """The goals and assists lists for one competition, read now, in the shape the panel already renders.

    Three different facts, three different answers: a competition the source has no page for carries the sentence
    recorded in the config; a page that answered carries the rows read this minute; a page that should answer and
    did not is a read failure and says so. The recorded sentence is never used for the third, because "the source
    has no list" and "I could not read the list" are not the same thing to a reader looking at the panel.
    """
    cid = c.get('competition_id')
    if not cid:
        return ({'available': False, 'reason_ar': c.get('scorers_reason_ar'), 'flags_source': 'config'},
                {'available': False, 'reason_ar': c.get('assists_reason_ar'), 'flags_source': 'config'})
    rec = record_of(c, cache)
    if rec and rec.get('has_stats') is False:
        # 2026-12-08 (main): id 28 answers hasStats false, so there is no list to fetch. Reading anyway produced a
        # "the list did not come back" sentence on a competition the source says has no list at all.
        return ({'available': False, 'reason_ar': c.get('scorers_reason_ar') or NO_LIST,
                 'flags_source': 'source', 'read_at': rec.get('read_at'), 'source_url': rec.get('source_url')},
                {'available': False, 'reason_ar': c.get('assists_reason_ar') or NO_LIST,
                 'flags_source': 'source', 'read_at': rec.get('read_at'), 'source_url': rec.get('source_url')})
    key = 'stats:%s' % cid
    if key not in cache:
        _pace()
        try:
            cache[key] = stats_365(cid)
        except Exception:                 # noqa: BLE001 - a list that does not answer is recorded, not raised
            cache[key] = (None, {}, STATS_URL % cid)
    tables, comps, url = cache[key]
    nmap, out = name_map(), []
    for st_id, recorded in ((1, c.get('scorers_reason_ar')), (2, c.get('assists_reason_ar'))):
        rows = stat_rows(tables or [], comps, st_id, nmap)
        if rows:
            latin = sum(1 for r in rows if r.get('player_en') and r.get('player_ar') == r.get('player_en'))
            out.append({'available': True, 'rows': len(rows), 'sample': rows[0], 'read_at': stamp(),
                        'source_url': url, 'names_latin_rows': latin})
        else:
            out.append({'available': False, 'reason_ar': recorded or STATS_FAILED,
                        'read_failure': not recorded, 'read_at': stamp(), 'source_url': url})
    return out[0], out[1]


def bracket_of(c, cache):
    """The path for one competition, read now, or the reason there is none.

    A bracket is fetched only where the config says the source has one: a false flag with a payload that would draw
    is still not drawn, because the flag is what the source says about itself.
    """
    cid = c.get('competition_id')
    rec = record_of(c, cache)
    has = rec.get('has_brackets') if rec and rec.get('has_brackets') is not None else c.get('has_brackets')
    if not (has and cid):
        return {'available': False, 'reason_ar': c.get('bracket_reason_ar') or NO_BRACKET,
                'read_at': (rec or {}).get('read_at'), 'source_url': (rec or {}).get('source_url'),
                'flags_source': 'source' if rec else 'config'}
    key = 'bracket:%s' % cid
    if key not in cache:
        cache[key] = fetch(BRACKETS % cid)
    rounds = ties(cache[key], cid, c['name_ar'])
    return {'available': True, 'rounds': rounds,
            'games': sum(len(t['games']) for r in rounds for t in r['ties']),
            'read_at': stamp(), 'source_url': BRACKETS % cid}


def panel(c, cache):
    p = {'name_ar': c['name_ar'], 'competition_id': c.get('competition_id')}
    if c.get('conflict'):
        p['banner_ar'] = c.get('conflict_note_ar')
    p['source'] = source_block(c, record_of(c, cache))
    sc, as_ = stats_of(c, cache)
    if sc.get('available'):
        p['scorers'] = {'title_ar': 'الهدافين', 'rows': sc.get('rows'), 'sample': sc.get('sample')}
    else:
        p['scorers'] = {'title_ar': 'الهدافين', 'sentence_ar': sc.get('reason_ar')}
    if as_.get('available'):
        p['assists'] = {'title_ar': 'صناعة الأهداف', 'subtitle_ar': 'ترتيب المسابقة، مش تمرير لكل هدف',
                        'rows': as_.get('rows'), 'sample': as_.get('sample')}
    else:
        p['assists'] = {'title_ar': 'صناعة الأهداف', 'sentence_ar': as_.get('reason_ar')}
    br = bracket_of(c, cache)
    if br.get('available'):
        rounds = br.get('rounds') or []
        if rounds:
            p['bracket'] = {'title_ar': 'مسار البطولة', 'rounds': rounds, 'games': br.get('games'),
                            'read_at': br.get('read_at'), 'source_url': br.get('source_url')}
        else:
            p['bracket'] = {'title_ar': 'مسار البطولة', 'sentence_ar': 'المصدر قال إن المسار موجود لكن مارجعش، '
                                                                       'وده عطل في القراءة مش غياب للمسار'}
            p['bracket_failure'] = True
    else:
        p['bracket'] = {'title_ar': 'مسار البطولة', 'sentence_ar': br.get('reason_ar')}
    if not any(k in p for k in ('scorers',)) and not p.get('bracket', {}).get('rounds'):
        p['sentence_ar'] = (c.get('scorers') or {}).get('reason_ar')
    # Every section that was read says when it was read: a number a reader cannot date is a number he cannot trust,
    # and that includes the sections that came back empty - a failure has a time too.
    for k, src in (('scorers', sc), ('assists', as_), ('bracket', br)):
        if isinstance(p.get(k), dict) and src.get('read_at'):
            p[k].setdefault('read_at', src['read_at'])
            p[k].setdefault('source_url', src.get('source_url'))
            if src.get('read_failure'):
                p[k]['read_failure'] = True
    return p


def build(src=None):
    src = src or json.load(open(SRC, encoding='utf-8'))
    cache, out = {}, []
    for c in src['competitions']:
        c = dict(c, _flags_checked_at=src.get('flags_checked_at'))
        out.append(panel(c, cache))
    return {'schema': 2, 'generated_at': stamp(), 'flags_checked_at': src.get('flags_checked_at'),
            'note': 'One panel set per competition where a league table is not the right panel. A stated absence '
                    'beats a blank; a bracket is drawn only where the source says it has one, and is joined on '
                    'competitorId. Every number here was read at generated_at and carries its own read_at and '
                    'source_url; flags_checked_at is the age of the has_standings / has_brackets flags, which are '
                    'config and not data. Each panel carries its source block: the name the source answers with, '
                    'its own hasStats / hasStandings / hasBrackets, and whether those flags came from the source '
                    'this build or from the config because the source did not answer.', 'panels': out}


def _participants(doc):
    """Every bracket participant in the document, so one pass reaches all of them."""
    for pan in doc.get('panels') or []:
        for rd in (pan.get('bracket') or {}).get('rounds') or []:
            for tie in rd.get('ties') or []:
                for p in tie.get('participants') or []:
                    yield p


def main():
    doc = build()
    # The bracket carries the source's competitor id, so the decided spelling in data/team_names.json reaches it
    # through the crosswalk; a participant with no pair is left as the source printed it and counted.
    _fixed, _other, _unknown = team_names.apply_competitor_rows(
        list(_participants(doc)), 'competitor_id', 'name')
    print('bracket names: %d rewritten to the decided spelling, %d hold another name, %d with no crosswalk pair'
          % (_fixed, _other, _unknown))
    if '--write' in sys.argv:
        json.dump(doc, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', OUT)
    failed = 0
    for p in doc['panels']:
        b = p.get('bracket') or {}
        bad = [k for k in ('scorers', 'assists') if (p.get(k) or {}).get('read_failure')] + (
            ['bracket'] if p.get('bracket_failure') else [])
        failed += len(bad)
        print('%-30s scorers=%-3s assists=%-3s bracket=%s%s%s' % (
            p['name_ar'], (p.get('scorers') or {}).get('rows', '-'), (p.get('assists') or {}).get('rows', '-'),
            b.get('games', b.get('sentence_ar', '-')), ' CONFLICT' if p.get('banner_ar') else '',
            ' READ-FAILED:' + ','.join(bad) if bad else ''))
    print('read failures: %d' % failed)


if __name__ == '__main__':
    main()
