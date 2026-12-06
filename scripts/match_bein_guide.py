#!/usr/bin/env python3
"""Matches the beIN TV guide capture to our fixtures on competition + kickoff time, never on the name.

The guide prints English titles and the site's own clock; our fixtures are Arabic with a UTC kickoff. So: fix the clock
offset from fixtures whose kickoff we already know, then accept a pair only when the competition maps and the times agree
within TOLERANCE. Anything else is left unmatched rather than guessed.

Usage: match_bein_guide.py [--offset-hours N]
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TOLERANCE = dt.timedelta(minutes=5)

# beIN's competition wording -> the names our fixtures use
COMP = {
    'English Premier League': ['الدوري الإنجليزي'],
    'English League - Championship': ['دوري الدرجة الأولى الإنجليزي', 'الدوري الإنجليزي | الدرجة الأولى'],
    'Spanish League - Primera División': ['الدوري الإسباني'],
    'French League - Ligue 1': ['الدوري الفرنسي'],
    'UEFA Champions League': ['دوري أبطال أوروبا', 'دوري الأبطال'],
    'UEFA Europa League': ['الدوري الأوروبي'],
    'CAF Champions league': ['دوري أبطال أفريقيا', 'دوري أبطال إفريقيا'],
    'CAF Super Cup': ['كأس السوبر الأفريقي', 'السوبر الأفريقي'],
    'Copa Libertadores': ['كوبا ليبرتادوريس'],
}


def load(p):
    return json.load(open(os.path.join(ROOT, p), encoding='utf8'))


def parse(s):
    return dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%S')


def best_offset(guide, matches):
    """The whole-hour offset that explains the most guide/fixture pairs on the same competition."""
    votes = {}
    for r in guide:
        comps = COMP.get(r['cat'])
        if not comps:
            continue
        g = parse(r['s'])
        for m in matches:
            if m.get('competition') not in comps or not m.get('kickoff_utc'):
                continue
            k = parse(m['kickoff_utc'][:19])
            d = round((g - k).total_seconds() / 3600)
            if -6 <= d <= 6:
                votes[d] = votes.get(d, 0) + 1
    return (max(votes, key=votes.get) if votes else None), votes


def main():
    guide = load('pipeline/bein_tv_guide.json')['rows']
    data = load('match_channels.json')
    matches = data['matches']
    off, votes = best_offset(guide, matches)
    if off is None:
        sys.exit('no offset could be derived: nothing to match against')
    print('offset hours: %+d  votes: %s' % (off, dict(sorted(votes.items(), key=lambda x: -x[1]))))
    rows, unmatched, ambig = [], 0, 0
    for r in guide:
        comps = COMP.get(r['cat'])
        if not comps:
            continue
        g = parse(r['s']) - dt.timedelta(hours=off)
        hits = [m for m in matches if m.get('competition') in comps and m.get('kickoff_utc')
                and abs(parse(m['kickoff_utc'][:19]) - g) <= TOLERANCE]
        if not hits:
            unmatched += 1
            continue
        if len(hits) > 1:
            ambig += 1
            continue
        m = hits[0]
        rows.append({'match_key': m.get('match_key'), 'kickoff_utc': m['kickoff_utc'],
                     'competition': m.get('competition'), 'home_ar': m.get('home_name_ar'),
                     'away_ar': m.get('away_name_ar'), 'channel': r['ch'], 'channel_code': r['code'],
                     'guide_start': r['s'], 'guide_title': r['t'], 'competition_guide': r['cat']})
    # the guide lists programme slots, not kickoffs: a row can start up to ~45 min before the whistle. Counted here,
    # not accepted, because the strict rule is the one in force.
    relaxed = 0
    for r in guide:
        comps = COMP.get(r['cat'])
        if not comps:
            continue
        g = parse(r['s']) - dt.timedelta(hours=off)
        if len([m for m in matches if m.get('competition') in comps and m.get('kickoff_utc')
                and dt.timedelta(minutes=-45) <= parse(m['kickoff_utc'][:19]) - g <= TOLERANCE]) == 1:
            relaxed += 1
    out = {'schema': 'bein-guide-matches/1', 'source': 'bein_tv_guide',
           'source_url': 'https://www.beinsports.com/api/opta/tv-event',
           'fetched_at_utc': load('pipeline/bein_tv_guide.json')['fetched_at_utc'],
           'offset_hours': off, 'tolerance_minutes': 5,
           'rule': ('a guide row is attached to a fixture only when the competition maps and the kickoff agrees within '
                    '5 minutes at the derived offset; nothing is attached by name'),
           'counts': {'guide_football_rows': len(guide), 'matched': len(rows), 'unmatched': unmatched,
                      'ambiguous': ambig, 'would_match_slot_window_45min': relaxed},
           'rows': rows}
    json.dump(out, open(os.path.join(ROOT, 'pipeline/bein_guide_matches.json'), 'w', encoding='utf8'),
              ensure_ascii=False, indent=1)
    print(json.dumps(out['counts']))
    for r in rows[:8]:
        print(' ', r['kickoff_utc'], r['competition'], r['home_ar'], '-', r['away_ar'], '->', r['channel'], r['channel_code'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
