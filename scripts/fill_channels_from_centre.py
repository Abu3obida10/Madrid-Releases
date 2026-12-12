#!/usr/bin/env python3
"""Add the fixtures match_center has and match_channels does not.

Owner 2026-12-06 04:03Z: the projection ran one way only (channels -> centre), so a fixture that came in from the
live lane and never reached the channels file stayed invisible to the app. This adds the missing ones, under rules:

  1. never touch an existing row - a match_channels row is left exactly as it is
  2. identity is the two clubs plus the date, never the match_key (a kickoff correction moves the key)
  3. every added row carries origin=centre_fill, so each cycle can say how many rows came from here
  4. a fixture with no channel is still added, with empty broadcasts: showing up beats being correct-but-absent
  5. after adding, identities must equal rows and must have grown by exactly the number added, or nothing is written

Club identity follows team_identity.same_team: source ids when both sides have one, then a contained name when the
name is not ambiguous, and a name alone never. The first version compared normalized names for equality and reported
seven fixtures missing that were in the file under a longer name (شالكه x دورتموند vs شالكه x بوروسيا دورتموند).
"""
import json
import feed_stamp
import sys

import match_identity as M
import team_identity as T

CH = '/downloads/match_channels.json'
CT = '/downloads/match_center.json'
CANON = '/downloads/team_canon.json'
MAX_ADD = 200


def side_cid(name_ar, team_id):
    """The source team id when the centre has one, else a name placeholder. An id is never derived from a name."""
    if team_id:
        return 'ys:%s' % team_id
    return 'n:%s' % T.norm(name_ar)


def _canon_id(part):
    """The number in a canon slot, when the slot names a source. `n:` is a name placeholder, never an id."""
    bits = str(part or '').split(':', 1)
    return bits[1] if len(bits) == 2 and bits[0] in ('ys', 'fm') else ''


def side_ids(m):
    """(home_id, away_id) as the row carries them: canon positions first, then explicit id fields.

    Owner 2026-12-09 (parent 10:32): the canon id was read only when its prefix was `ys:`, so a row whose canon says
    `fm:` over the centre's own numbers carried no id at all and the match fell back to names - `ويلييتي سبورت`
    against `ويليتي` - and the filler added a second row for a fixture the file already held:
    `2026-12-06|16:00|fm:1799393|fm:101668` beside `2026-12-06|16:00|ys:1799393|ys:101668`. The prefix says which
    source wrote the key, not which source the number belongs to. A number that really is the other source's simply
    does not equal the centre's, and the name decides, exactly as before.
    """
    c = (m.get('canon') or '').split('|')
    h = _canon_id(c[1]) if len(c) == 3 else ''
    a = _canon_id(c[2]) if len(c) == 3 else ''
    return (h or str(m.get('home_team_id') or ''), a or str(m.get('away_team_id') or ''))


KICKOFF_WORDS = {
    'corroborated': ('confirmed', 'الموعد مؤكد من مصدرين'),
    'single_source': ('single_source', 'الموعد من مصدر واحد'),
    'recorded': ('single_source', 'الموعد من مصدر واحد'),
    'corrected': ('single_source', 'الموعد من مصدر واحد'),
}
NO_READ_WORDS = ('no-source', 'الوقت مبدئي')


def kickoff_label(r):
    """The kickoff label the added row may carry, taken from what the centre row can prove.

    Owner 2026-12-11: this wrote `status: single-source` beside `status_ar: None` - a corroboration claim with no
    words, for a time the row took from the centre's own projection, which is not a read of any page. Two rows in
    the served file carried exactly that shape. A row that names no read cannot claim a source: it says `no-source`
    and uses the words the channels file already uses for a published time with no recorded source.
    """
    return KICKOFF_WORDS.get(str(r.get('kickoff_state') or ''), NO_READ_WORDS)


def from_centre(r):
    kick = r.get('kickoff_utc') or ''
    status, status_ar = kickoff_label(r)
    date = kick[:10] or (r.get('date') or '')
    hc = side_cid(r.get('home_ar'), r.get('home_team_id'))
    ac = side_cid(r.get('away_ar'), r.get('away_team_id'))
    hhmm = kick[11:16] if len(kick) >= 16 else ''
    broadcasts = []
    if r.get('channel_ar'):
        broadcasts.append({'channel': r.get('channel_ar'), 'source': 'match_center'})
    return {
        'date': date,
        'kickoff_gmt': hhmm,
        'kickoff_utc': kick,
        'competition': r.get('competition_ar'),
        'home': r.get('home_ar'),
        'away': r.get('away_ar'),
        'home_name_ar': r.get('home_ar'),
        'away_name_ar': r.get('away_ar'),
        'home_aliases': [r.get('home_ar')] if r.get('home_ar') else [],
        'away_aliases': [r.get('away_ar')] if r.get('away_ar') else [],
        'pairs': [],
        'broadcasts': broadcasts,
        'channel_state': 'announced' if broadcasts else 'not_yet',
        'channel_note': 'from match_center' if broadcasts else 'match_center sees no channel yet',
        'kickoff_source': 'match_center',
        # Pipeline parent 2026-12-10 (0226): this wrote a map of source name -> the time it stated into
        # kickoff_sources, which every reader takes for a list of reads and every `isinstance(x, dict)` filter
        # therefore skipped. The map keeps its own name; the field holds the reads.
        'kickoff_source_times': {'match_center': kick} if kick else {},
        'kickoff_time_sources': status,
        'status_ar': status_ar,
        # a row filled from the projection says so where the user-facing label would otherwise leave a gap
        'status_note_ar': None if status != NO_READ_WORDS[0] else
        'الوقت جاي من إسقاط المركز، ومفيش قراية صفحة وراه، فالليبل بيقول مبدئي',
        # owner 2026-12-07: a row that exists because a centre row did carries its provenance from the start,
        # so a reader never sees a provenance field that is filled on some rows and null on others
        'state_default': 'seeded_from_channel',
        'match_state': None,
        # one identity for every lane: scripts/match_identity.py writes both strings
        'canon': M.canon_key(kick, hc, ac),
        'match_key': M.match_key(date, hhmm, hc, ac),
        'legacy_keys': [],
        'home_crest': None,
        'away_crest': None,
        # Owner 2026-12-09 08:03 (parent): this row is built from the centre and names no source, so it cannot say
        # anything about the commentator. It used to write `not_announced_yet` unconditionally - a state with no
        # read behind it - and 86 of the 108 unbacked states on the 05:49Z centre came from exactly this line.
        # A state is written only by a lane that read a page; this one reads none, so it writes none.
        'commentator_state': None,
        'commentator_note': None,
        'origin': 'centre_fill',
        'origin_source': 'match_center',
        'canon_unresolved': bool(hc.startswith('n:') or ac.startswith('n:')),
    }


def main():
    doc = json.load(open(CH, encoding='utf-8'))
    rows = doc.get('matches') or []
    centre = json.load(open(CT, encoding='utf-8')).get('matches') or []
    try:
        ambiguous = T.ambiguous_names(json.load(open(CANON, encoding='utf-8')).get('teams'))
    except FileNotFoundError:
        ambiguous = set()
    by_date = {}
    for m in rows:
        by_date.setdefault(m.get('date') or (m.get('kickoff_utc') or '')[:10], []).append(m)
    before_rows = len(rows)
    before_ids = len({(min(T.norm(m.get('home_name_ar')), T.norm(m.get('away_name_ar'))),
                       max(T.norm(m.get('home_name_ar')), T.norm(m.get('away_name_ar'))),
                       m.get('date') or (m.get('kickoff_utc') or '')[:10]) for m in rows})
    added, skipped = [], []
    for r in centre:
        # the kick-off is the canonical time; a centre row whose `date` field disagrees with it is a centre bug and
        # is skipped, not turned into a second fixture (Olympiacos x AEK arrived dated 12-05 with a 12-23 kick-off)
        date = (r.get('kickoff_utc') or '')[:10] or (r.get('date') or '')
        if (r.get('date') or '') and date and r.get('date') != date:
            skipped.append((r.get('home_ar'), r.get('away_ar'), r.get('date'), r.get('kickoff_utc')))
            continue
        if not T.norm(r.get('home_ar')) or not T.norm(r.get('away_ar')):
            continue
        found = False
        for m in by_date.get(date, []):
            mh, ma = side_ids(m)
            home = T.same_team(r.get('home_ar'), r.get('home_team_id'), m.get('home_name_ar'), mh, ambiguous)
            away = T.same_team(r.get('away_ar'), r.get('away_team_id'), m.get('away_name_ar'), ma, ambiguous)
            # the fixture exists either way round: a row whose canon sides are reversed still holds this match
            rev_home = T.same_team(r.get('home_ar'), r.get('home_team_id'), m.get('away_name_ar'), ma, ambiguous)
            rev_away = T.same_team(r.get('away_ar'), r.get('away_team_id'), m.get('home_name_ar'), mh, ambiguous)
            if (home and away) or (rev_home and rev_away):
                found = True
                break
        if found:
            continue
        added.append(from_centre(r))
        if len(added) >= MAX_ADD:
            break
    for s in skipped:
        print('   ! skipped (centre date disagrees with its own kick-off): %s x %s date=%s kickoff=%s' % s)
    if not added:
        print('fill_channels_from_centre: nothing to add (%d rows, %d identities)' % (before_rows, before_ids))
        return 0
    rows.extend(added)
    after_ids = len({(min(T.norm(m.get('home_name_ar')), T.norm(m.get('away_name_ar'))),
                      max(T.norm(m.get('home_name_ar')), T.norm(m.get('away_name_ar'))),
                      m.get('date') or (m.get('kickoff_utc') or '')[:10]) for m in rows})
    if after_ids != before_ids + len(added) or after_ids != len(rows):
        print('REFUSED: identities %d -> %d with %d row(s) added (%d rows now). Nothing written.'
              % (before_ids, after_ids, len(added), len(rows)))
        return 1
    doc['matches'] = rows
    changed, stamp = feed_stamp.save_feed(CH, doc, scope={'merged': False, 'by': 'fill_channels_from_centre'})
    print('fill_channels_from_centre: %d row(s) added | identities %d -> %d | rows %d -> %d'
          % (len(added), before_ids, after_ids, before_rows, len(rows)))
    for x in added:
        print('   + %s x %s %s | channel %s' % (x['home_name_ar'], x['away_name_ar'], x['kickoff_utc'],
                                                (x['broadcasts'][0]['channel'] if x['broadcasts'] else '-')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
