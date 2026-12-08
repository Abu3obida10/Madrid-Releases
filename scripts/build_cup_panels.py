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
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'cup_panels.json')
OUT = os.path.join(ROOT, 'cup_panels_rendered.json')
BRACKETS = ('https://webws.365scores.com/web/brackets/?appTypeId=5&langId=27&timezoneName=Africa/Cairo'
            '&userCountryId=21&competitions=%s')
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'


def fetch(url):
    r = urllib.request.Request(url, headers={'User-Agent': UA})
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


def panel(c, cache):
    p = {'name_ar': c['name_ar'], 'competition_id': c.get('competition_id')}
    if c.get('conflict'):
        p['banner_ar'] = c.get('conflict_note_ar')
    sc, as_ = c.get('scorers') or {}, c.get('assists') or {}
    if sc.get('available'):
        p['scorers'] = {'title_ar': 'الهدافين', 'rows': sc.get('rows'), 'sample': sc.get('sample')}
    else:
        p['scorers'] = {'title_ar': 'الهدافين', 'sentence_ar': sc.get('reason_ar')}
    if as_.get('available'):
        p['assists'] = {'title_ar': 'صناعة الأهداف', 'subtitle_ar': 'ترتيب المسابقة، مش تمرير لكل هدف',
                        'rows': as_.get('rows'), 'sample': as_.get('sample')}
    else:
        p['assists'] = {'title_ar': 'صناعة الأهداف', 'sentence_ar': (c.get('bracket') or {}).get('reason_ar')}
    br = c.get('bracket') or {}
    if br.get('available') and c.get('competition_id'):
        cid = c['competition_id']
        if cid not in cache:
            cache[cid] = fetch(BRACKETS % cid)
        rounds = ties(cache[cid], cid, c['name_ar'])
        if rounds:
            p['bracket'] = {'title_ar': 'مسار البطولة', 'rounds': rounds,
                            'games': sum(len(t['games']) for r in rounds for t in r['ties'])}
        else:
            p['bracket'] = {'title_ar': 'مسار البطولة', 'sentence_ar': 'المصدر قال إن المسار موجود لكن مارجعش، '
                                                                       'وده عطل في القراءة مش غياب للمسار'}
            p['bracket_failure'] = True
    else:
        p['bracket'] = {'title_ar': 'مسار البطولة', 'sentence_ar': br.get('reason_ar')}
    if not any(k in p for k in ('scorers',)) and not p.get('bracket', {}).get('rounds'):
        p['sentence_ar'] = (c.get('scorers') or {}).get('reason_ar')
    return p


def build(src=None):
    src = src or json.load(open(SRC, encoding='utf-8'))
    cache, out = {}, []
    for c in src['competitions']:
        out.append(panel(c, cache))
    return {'schema': 1, 'note': 'One panel set per competition where a league table is not the right panel. A '
                                 'stated absence beats a blank; a bracket is drawn only where the source says it has '
                                 'one, and is joined on competitorId.', 'panels': out}


def main():
    doc = build()
    if '--write' in sys.argv:
        json.dump(doc, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', OUT)
    for p in doc['panels']:
        b = p.get('bracket') or {}
        print('%-30s scorers=%-3s assists=%-3s bracket=%s%s' % (
            p['name_ar'], (p.get('scorers') or {}).get('rows', '-'), (p.get('assists') or {}).get('rows', '-'),
            b.get('games', b.get('sentence_ar', '-')), ' CONFLICT' if p.get('banner_ar') else ''))


if __name__ == '__main__':
    main()
