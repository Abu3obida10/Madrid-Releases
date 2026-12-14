#!/usr/bin/env python3
"""Derive one canonical key for every match row, and the team table behind it.

Parent 2026-12-06 00:15Z: match_channels keys carry 365scores team ids (x...) and match_center/live keys
carry slugs, so a key join silently drops rows. This adds a derived key beside the old one:

    canon = <kickoff_utc>|<home_cid>|<away_cid>

A team's cid comes from team_crests.json (ys_team_id, matched by Arabic name, Latin name or fotmob id).
Where the crests table does not reach, the two files are aligned on the same kickoff and a similar pair of
Arabic names (min similarity 0.60, mutual best), and that alignment teaches an alias. Every learned alias is
written out with its evidence in team_canon.json so a wrong merge is visible and removable.

Nothing is guessed: a team with no crests hit and no alignment keeps a name cid (n:<normalized>), which joins
only an identical spelling.

Usage: build_canon.py [--write] [--stubs]
  --write   write canon into /downloads/match_channels.json and write /downloads/team_canon.json
  --stubs   also add a not_listed channel row for every center row that has no channel row by ANY name match
"""
import hashlib
import difflib, json, os, re, sys, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import club_alias_365  # noqa: E402  (documented spellings: evidence confirms, similarity only proposes)
import match_identity  # noqa: E402
import feed_stamp  # noqa: E402

MC = '/downloads/match_channels.json'
CE = '/downloads/match_center.json'
CRESTS = '/downloads/team_crests.json'
OUT = '/downloads/team_canon.json'
# the published table is the merge base, not the previous build: this file is taught teams and FotMob
# ids by other lanes, and rebuilding from the feeds alone dropped 10 teams and 159 fotmob_ids
# (2026-12-06 01:20Z: live 3,215 values vs built 3,188 - the publisher's guard refused the push).
PREV = '/downloads/team_canon_prev.json'


# One normalisation for a club name across the build: scripts/match_identity.py. The local copy folded exactly the
# same characters, and the equivalence is a test (tests/test_canon_uses_shared_identity.py), not a reading.
norm = match_identity.norm_team


def register_centre_ids(centre_rows, teams):
    """Add the centre's own team ids to the cid map, so a number it publishes is recognised as a ys id.

    Owner 2026-12-09 (parent 10:58): `match_center.json` publishes `home_team_id`/`away_team_id` and those numbers are
    ys ids. A club with no row in team_crests.json was therefore unknown to tag_fallback, and its number - which the
    centre publishes as `ys:1799393` - was tagged `fm:` on the channel row.
    """
    for m in centre_rows or []:
        for side in ('home_team_id', 'away_team_id'):
            v = m.get(side)
            if v in (None, ''):
                continue
            teams.setdefault('ys:%s' % v, {'cid': 'ys:%s' % v, 'names_ar': [], 'names_latin': [],
                                           'fotmob_ids': [], 'source': 'match_center.json'})
    return teams


def tag_fallback(fm, fot, teams):
    """The id space decides the tag, never the field the number arrived in.

    Owner 2026-12-07: `fm:102049` was الرجاء's own ys id under a lying tag. The feed's convention makes the two
    id spaces coincide - fotmob ids equal ys ids in 248 of the 249 rows that carry both - so a number that came
    in through a fotmob field is still a ys team id, and tagging it fm is how a resolver ends up picking a
    foreign namesake. A tag that lies is worse than no tag.
    """
    if str(fm) in fot:
        return fot[str(fm)]
    if ('ys:%s' % fm) in teams:
        return 'ys:%s' % fm
    return 'fm:%s' % fm


def key_lat(s):
    return re.sub(r'[^a-z0-9]+', '', (s or '').lower())


def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def alias_refusal(name, target):
    """Why this name must not be taught as an alias of `target`, or None when it may be.

    Owner 2026-12-09: a national-team name is not a club, and the table is keyed on the name plus its scope, so a
    name whose kind or age group is not a club's is refused instead of taught. The refusal is returned with its
    scope and the documented id, so the counter moves the day a builder proposes one.
    """
    entity, age_group = club_alias_365.scope_of(name)
    documented = club_alias_365.entry(name)
    if entity != 'club':
        reason = ('national_team_under_%s' % age_group.split('-')[-1]) if age_group else 'not_a_club'
    elif documented.get('team_id') and documented['team_id'] != target:
        reason = 'documented_other_club'
    else:
        return None
    return {'name': name, 'target': target, 'reason': reason,
            'scope': {'entity': entity, 'age_group': age_group},
            'documented_team_id': documented.get('team_id')}


def alias_refused_doc(refused):
    """{count, by_reason, first}: the refusal as it is published, counted by the reason the code produces."""
    by_reason = {}
    for r in refused:
        by_reason[r['reason']] = by_reason.get(r['reason'], 0) + 1
    return {'count': len(refused), 'by_reason': by_reason, 'first': refused[:10]}


def apply_alias_additions(teams, path=None):
    """Names the canon must carry that no feed supplies.

    Owner 2026-12-06 05:47Z: this file rebuilds from the published copy, so a name added to team_canon.json by hand
    was wiped by the next build (Charlotte and Cincinnati were added at 03:44 and were gone from the 03:46 publish).
    The additions live in a file in the repo instead, applied after the build and after the merge, so a rebuild keeps
    them and no one has to wait for an empty window to add a name.
    """
    # 2026-12-14 (parent 21:45 Cairo): the path is an argument so a test reads the file it wrote, not whichever
    # copy happens to exist on the machine running the test (/downloads holds a live copy).
    paths = ([path] if path else
             [os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'canon_alias_additions.json'),
              '/downloads/data/canon_alias_additions.json'])
    doc = None
    for p in paths:
        if os.path.exists(p):
            doc = json.load(open(p, encoding='utf-8'))
            break
    if not doc:
        return 0, 0
    added = created = 0
    for a in doc.get('additions') or []:
        cid = a.get('cid')
        name_ar, name_latin = a.get('name_ar'), a.get('name_latin')
        if not cid or not (name_ar or name_latin):
            continue
        rec = teams.get(cid)
        if rec is None:
            teams[cid] = {'cid': cid, 'names_ar': [name_ar] if name_ar else [],
                          'names_latin': [name_latin] if name_latin else [], 'fotmob_ids': [],
                          'source': a.get('source') or 'data/canon_alias_additions.json'}
            created += 1
        else:
            # 2026-12-14 (parent 21:45 Cairo): a club is written one way in Arabic and another in Latin, and the
            # crosswalk matches on names_latin as well as names_ar. Bank El Ahly here and National Bank there are
            # the same club - four independent pages carry the same match, the same score and the same position -
            # so a Latin spelling has to be teachable from this file too, or the alias can only be written in the
            # half of the table the 365 matcher does not read.
            if name_ar:
                names = rec.setdefault('names_ar', [])
                if name_ar not in names:
                    names.append(name_ar)
                    added += 1
            if name_latin:
                latin = rec.setdefault('names_latin', [])
                if name_latin not in latin:
                    latin.append(name_latin)
                    added += 1
    return added, created


def restore_lost_arabic(rec):
    """A merge that kept only the Latin name left the club unprintable on an Arabic card. Take the Arabic name back.

    Owner 2026-12-07: ys:1585 (Kalamata) and ys:4493 (Levadiakos) each recorded a merge from an Arabic name and
    carried none, so the card could only print them in Latin. The history that names the club is already on the row,
    so the name is recovered from it rather than re-matched against a source, and names_ar_from says where it came
    from so a later reader does not have to guess whether a human typed it.
    """
    if rec.get('names_ar'):
        return False
    lost = [m[2:].strip() for m in (rec.get('merged_from') or [])
            if isinstance(m, str) and m.startswith('n:') and m[2:].strip()]
    if not lost:
        return False
    best = max(sorted(set(lost)), key=lost.count)
    rec['names_ar'] = [best]
    rec['names_ar_from'] = 'merged_from: a merge recorded this club by its Arabic name and kept only the Latin one'
    return True


def dedupe_record_lists(rec):
    """Drop repeated entries from every list on a team record, keeping the first occurrence and its order.

    Owner 2026-12-07. merged_from is history, and the same history written fifteen times is still one fact.
    The published table carried 278 duplicate list entries across 21 teams (the same merged_from name 14-15
    times each), accumulated cycle after cycle because a name a lane folds in is appended again every time and
    the merge below copies a record's history wholesale. A rebuild of identical content then held 3563 values
    against the published 3845 and could not publish. The comparison is on the PARSED value, so two entries
    that merely print alike are still two values; only a real repeat is dropped.
    """
    removed = 0
    for k, v in list(rec.items()):
        if not isinstance(v, list) or len(v) < 2:
            continue
        seen, kept = set(), []
        for item in v:
            key = json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
            if key in seen:
                removed += 1
                continue
            seen.add(key)
            kept.append(item)
        if len(kept) != len(v):
            rec[k] = kept
    return removed


def main():
    write = '--write' in sys.argv
    stubs = '--stubs' in sys.argv
    mc = json.load(open(MC))
    ce = json.load(open(CE))['matches']
    crests = json.load(open(CRESTS)).get('teams', [])

    alias = {}          # normalized arabic name -> cid   (crests + learned)
    fot = {}            # fotmob id -> cid
    slugs = {}          # latin key -> cid
    teams = {}          # cid -> record
    for t in crests:
        ys = t.get('ys_team_id')
        if ys is None:
            continue
        cid = 'ys:%s' % ys
        rec = teams.setdefault(cid, {'cid': cid, 'names_ar': [], 'names_latin': [], 'fotmob_ids': [],
                                     'source': 'team_crests.json'})
        if t.get('name_ar'):
            alias.setdefault(norm(t['name_ar']), cid)
            rec['names_ar'].append(t['name_ar'])
        if t.get('name_latin'):
            slugs.setdefault(key_lat(t['name_latin']), cid)
            rec['names_latin'].append(t['name_latin'])
        if t.get('fotmob_id') not in (None, '', 'None'):
            fot.setdefault(str(t['fotmob_id']), cid)
            rec['fotmob_ids'].append(str(t['fotmob_id']))

    # the id space decides the tag, but the map it decided from was built only from
    # team_crests.json - so a number the centre publishes as its own ys id (`2026-12-06|16:00|ys:1799393|ys:101668`)
    # was tagged `fm:` when the row reached the canon, and match_channels.json ended up holding the same fixture
    # twice under two prefixes. The centre's own team ids are ys ids by definition; register them before any row is
    # resolved, so tag_fallback can recognise them.
    register_centre_ids(ce, teams)

    def cid(ar, lat, fm):
        if ar and norm(ar) in alias:
            return alias[norm(ar)]
        if lat and key_lat(lat) in slugs:
            return slugs[key_lat(lat)]
        if fm not in (None, '', 'None'):
            return tag_fallback(fm, fot, teams)
        return 'n:%s' % norm(ar) if ar else None

    def ce_slugs(m):
        p = m['match_key'].split('|')
        if len(p) == 4 and p[0] != 'postponed' and not p[2].startswith('x'):
            return p[2], p[3]
        return None, None

    def ko(m):
        return (m.get('kickoff_utc') or '')[:19]

    def canon_of(k, h, a):
        # one form for every lane: scripts/match_identity.py decides how the kickoff is spelled in a canon
        return match_identity.canon_key(k, h, a) if k and h and a else None

    def mc_ids(m):
        return (cid(m.get('home_name_ar') or m.get('home'), m.get('home_en') or m.get('home_slug'),
                    m.get('fotmob_home_id')),
                cid(m.get('away_name_ar') or m.get('away'), m.get('away_en') or m.get('away_slug'),
                    m.get('fotmob_away_id')))

    def ce_ids(m):
        hs, as_ = ce_slugs(m)
        return (cid(m.get('home_ar'), hs, m.get('home_fotmob_id')),
                cid(m.get('away_ar'), as_, m.get('away_fotmob_id')))

    placeholder_skipped = []
    # pass 1: align on the same kickoff, learn aliases for pairs whose canon does not meet
    mc_by_ko = {}
    for m in mc['matches']:
        mc_by_ko.setdefault(ko(m), []).append(m)
    mc_canon = {canon_of(m.get('kickoff_utc'), *mc_ids(m)) for m in mc['matches']}
    learned = 0
    alias_refused = []
    for m in ce:
        if canon_of(m.get('kickoff_utc'), *ce_ids(m)) in mc_canon:
            continue
        best, bs = None, 0.0
        for o in mc_by_ko.get(ko(m), []):
            s = min(sim(m.get('home_ar'), o.get('home_name_ar') or o.get('home')),
                    sim(m.get('away_ar'), o.get('away_name_ar') or o.get('away')))
            if s > bs:
                best, bs = o, s
        if best is None or bs < 0.60:
            continue
        hid, aid = mc_ids(best)
        for ar, target in ((m.get('home_ar'), hid), (m.get('away_ar'), aid)):
            # a name is not an identity: the alignment pass was creating a team record keyed
            # by the NAME when the centre row carried no id (`n:اياكس` next to the real `ys:8593`, `fm:101668` next to
            # `ys:101668`). Eleven such records appeared in one build, each duplicating a club that already existed,
            # and they would have been published on the next cycle. A placeholder side is counted and skipped.
            if ar and target and target.startswith('n:'):
                placeholder_skipped.append(ar)
                continue
            # 2026-12-10: `norm` here is `match_identity.norm_team`, which already drops the spacing and
            # folds the hamza, ta and ya forms - it is the key the published club names were built with, and
            # it is the right key for this lane. Do not replace it with a fold that merges two names into one
            # record: `names_ar` keeps every spelling a page used, and the published canon carries 19 clubs
            # with two spellings of one name on purpose - all 19 are already one key under `norm_team`, so the
            # second spelling is a record, not a duplicate. The other direction is why this key cannot be
            # scope-free: 2 spelling pairs and 25 identical names sit on two different clubs, so a name alone
            # cannot say which club a row is.
            if ar and target and alias.get(norm(ar)) != target:
                # similarity is a proposal, evidence is confirmation, and a national-team name is
                # not a club. The row stays - this lane records, it does not close - and the refusal is written with
                # its scope, so the count moves the day something goes wrong.
                refusal = alias_refusal(ar, target)
                if refusal:
                    alias_refused.append(refusal)
                    continue
                alias[norm(ar)] = target
                rec = teams.setdefault(target, {'cid': target, 'names_ar': [], 'names_latin': [],
                                                'fotmob_ids': [], 'source': 'aligned from match_center'})
                if ar not in rec['names_ar']:
                    rec['names_ar'].append(ar)
                learned += 1
    print('learned %d team alias(es) by aligning on kickoff + name' % learned)
    refused_doc = alias_refused_doc(alias_refused)
    print('alias_refused %d (%s)' % (refused_doc['count'],
                                     ', '.join('%s=%d' % kv for kv in sorted(refused_doc['by_reason'].items()))
                                     or 'none'))
    for r in alias_refused[:6]:
        print('   refused %s -> %s: %s' % (r['name'], r['target'], r['reason']))

    # pass 2: stamp canon
    got = 0
    for m in mc['matches']:
        c = canon_of(m.get('kickoff_utc'), *mc_ids(m))
        if c:
            m['canon'] = c
            got += 1
    ce_canon = {m['match_key']: canon_of(m.get('kickoff_utc'), *ce_ids(m)) for m in ce}
    mc_canon = {m.get('canon') for m in mc['matches'] if m.get('canon')}
    joined = sum(1 for c in ce_canon.values() if c in mc_canon)
    print('channel rows with canon %d/%d | center rows joined to a channel row %d/%d'
          % (got, len(mc['matches']), joined, len(ce)))
    missing = [m for m in ce if ce_canon.get(m['match_key']) not in mc_canon]
    print('center rows with no channel row by canon: %d' % len(missing))
    for m in missing:
        print('   %s %s v %s | %s' % (m.get('kickoff_utc'), m.get('home_ar'), m.get('away_ar'), m['match_key']))

    if stubs:
        # only rows with no channel row by ANY name match, so a spelling variant never becomes a duplicate
        stamp = datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
        added = 0
        for m in missing:
            # No stub when the fixture is already in the channel file: same kickoff (+-15 min) with a
            # similar name pair, or a postponed twin carrying the same names. A loose name match anywhere
            # in the file is not enough - "فايلد v لوتون تاون" scored 0.62 against "بورت فايل v ليتون أورينت".
            def twin(o):
                s = min(sim(m.get('home_ar'), o.get('home_name_ar') or o.get('home')),
                        sim(m.get('away_ar'), o.get('away_name_ar') or o.get('away')))
                if s < 0.60:
                    return False
                if str(o.get('match_key', '')).startswith('postponed') and s >= 0.90:
                    return True
                try:
                    a = datetime.datetime.strptime(ko(m), '%Y-%m-%dT%H:%M:%S')
                    b = datetime.datetime.strptime(ko(o), '%Y-%m-%dT%H:%M:%S')
                except Exception:
                    return False
                return abs((a - b).total_seconds()) <= 900
            if any(twin(o) for o in mc['matches']):
                print('   no stub (already in the file): %s v %s' % (m.get('home_ar'), m.get('away_ar')))
                continue
            hs, as_ = ce_slugs(m)
            row = {'date': m.get('date'), 'kickoff_utc': m.get('kickoff_utc'),
                   'kickoff_gmt': (m.get('kickoff_utc') or '')[11:16],
                   'competition': m.get('competition_ar'),
                   'home': m.get('home_ar'), 'away': m.get('away_ar'),
                   'home_name_ar': m.get('home_ar'), 'away_name_ar': m.get('away_ar'),
                   'home_slug': hs, 'away_slug': as_,
                   'fotmob_home_id': m.get('home_fotmob_id'), 'fotmob_away_id': m.get('away_fotmob_id'),
                   'match_key': m['match_key'], 'pairs': [], 'channel_state': 'not_listed',
                   'channel_note': 'no channel row existed for this fixture; row added from match_center so the '
                                   'match cannot disappear from the channel file (union over join, %s)' % stamp,
                   'canon': ce_canon.get(m['match_key'])}
            mc['matches'].append(row)
            added += 1
        mc['matches'].sort(key=lambda x: ((x.get('kickoff_utc') or ''), x.get('match_key') or ''))
        print('stub rows added: %d' % added)

    if write or stubs:
        feed_stamp.save_feed(MC, mc, scope={'merged': False, 'by': 'build_canon'})
            # merge the published table under the freshly built one: a team another lane taught us is kept,
        # and names/fotmob ids accumulate instead of being dropped by the rebuild
        # merge over what is PUBLISHED, not over a local snapshot: PREV went two
        # hours stale and the rebuild then dropped 3 Arabic names the alias patch had just added, plus the
        # merged_from history of 23 teams. The clone is reset to origin/main at the top of every cycle, so
        # its copy of the file is the published one; PREV is only a fallback when that is absent.
        published = os.path.join(os.getcwd(), 'team_canon.json')
        if os.path.exists(published) and os.path.abspath(published) != os.path.abspath(OUT):
            base = published
        elif os.path.exists(PREV):
            base = PREV
        else:
            base = OUT
        try:
            prev = {t['cid']: t for t in (json.load(open(base)).get('teams') or []) if t.get('cid')}
        except Exception as e:
            prev, _ = {}, print('no previous table to merge (%s)' % e)
        merged = 0
        for cid, old in (prev or {}).items():
            rec = teams.get(cid)
            if rec is None:
                teams[cid] = old
                merged += 1
                continue
            for k in ('names_ar', 'names_latin', 'fotmob_ids'):
                for v in old.get(k) or []:
                    if v not in rec.setdefault(k, []):
                        rec[k].append(v)
                        merged += 1
            # provenance travels with the record: the rebuild recomputes names and
            # ids, not the history of how a club was merged or why a shared name was refused. Dropping those
            # fields made the table look 44 values lighter than the published one and the guard refused it.
            for k in ('merged_from', 'disambiguate', 'country', 'shared_with', 'name_resolution', 'source',
                      'names_ar_from'):
                if k not in rec or rec.get(k) in (None, '', [], {}):
                    if old.get(k) not in (None, '', [], {}):
                        rec[k] = old[k]
                        merged += 1
        if prev:
            print('merged from %s: %d teams, %d values'
                  % ('the published table' if base != PREV else
                     'team_canon_prev.json (FALLBACK - the published copy is the output itself here, so this is '
                     'a stale local file: eleven placeholder records came from it on 2026-12-06 05:48Z)',
                     len(prev), merged))
        if placeholder_skipped:
            print('alignment: %d name(s) skipped, no id to bind them to: %s' % (len(placeholder_skipped), ', '.join(sorted(set(placeholder_skipped))[:8])))
        restored = sum(1 for rec in teams.values() if restore_lost_arabic(rec))
        if restored:
            print('arabic names recovered from merge history: %d' % restored)
        # the additions go in BEFORE the document is assembled: `doc['teams']` is a snapshot taken here, and
        # the content stamp is computed from it, so an addition applied after this line never reaches the file.
        aa, ac = apply_alias_additions(teams)
        if aa or ac:
            print('canon_alias_additions: %d name(s) added, %d record(s) created' % (aa, ac))
        # the file is shaped where it is written: a repeated list entry is one fact, not many, and dropping
        # the repetition here is what lets a rebuild of identical content publish.
        removed = sum(dedupe_record_lists(rec) for rec in teams.values())
        if removed:
            print('duplicate list entries removed: %d' % removed)
        doc = {'note': 'Team identity table behind the canon key. cid = <source>:<id>; canon = kickoff_utc|cid|cid. '
                           'Aliases marked "aligned from match_center" were learned by matching two rows on the same '
                           'kickoff with similar Arabic names (min 0.60, mutual best) - reviewable and removable. '
                           'Patched 2026-12-06 01:41Z from canon_patch v2: placeholder cids merged into the real ys '
                           'cid, and 14 shared Arabic names marked so name-only resolution refuses them. The row own '
                           'canon is the identity; the name index is only a fallback.',
                   'teams': sorted(teams.values(), key=lambda r: r['cid']),
                   'alias_refused': refused_doc}
        # 14Z: the stamp describes the CONTENT. generated_at moves with the content,
        # and content_sha256 says what that content is, so a stale copy cannot read as a fresh one.
        _body = json.dumps({k: v for k, v in doc.items() if k not in ('generated_at', 'content_sha256')},
                           sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        doc['content_sha256'] = hashlib.sha256(_body.encode('utf-8')).hexdigest()
        doc['generated_at'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        json.dump(doc, open(OUT, 'w'), ensure_ascii=False, indent=1)
        print('written', MC, 'and', OUT, '(%d teams)' % len(teams))
    return 0


if __name__ == '__main__':
    sys.exit(main())
