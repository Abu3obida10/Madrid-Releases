#!/usr/bin/env python3
"""fixture_layer.json -> new rows in match_channels.json. Append only, never overwrite, never re-key.

Owner 2026-12-07: the forward horizon thins because nothing in the repo creates a fixture - every builder enriches a row
that already exists. The matcher lane's layer carries fixtures a forward walk found and the centre does not hold. They are
appended HERE, inside the one process that writes match_channels.json, because a fixture is born in this file and the
existing projection carries it into the centre. Appending straight into the centre would create rows that no channel,
commentator or lineup fill can ever reach.

The rules, in code rather than in prose:
  append only     a row whose key is already in the file is skipped, never merged into an existing row
  re-key a move   the SAME id pair under a DIFFERENT time is a correction, not a new fixture: the existing row takes
                  the new key, its kickoff and canon move with it, and the retired key is kept in legacy_keys. Owner
                  2026-12-07: four round-13 fixtures sat at 15:00Z where every source said 18:00Z, and appending the
                  correction beside them would have published two rows for one fixture. A count that rises by more
                  than the genuinely new fixtures means this path did not run.
  never invent    an existing row is not otherwise touched: no name, channel, id or country is written from the layer
  fail closed     one invalid row refuses the WHOLE layer and appends nothing: a half-merged layer is worse than none
  key shape       <utc date>|<utc HH:MM>|ys:<home id>|ys:<away id>, and the key's date and time must equal the row's own
                  kickoff_utc. The key time is UTC, not Cairo: a Cairo key is two hours wrong on every row, which is the
                  trap the matcher lane caught in its own dry run.
  country         a side carries a country with its provenance, or a stated reason it has none. observed needs a basis,
                  supplied needs "competition declaration ..." or "national team ...", not_judged needs a stated basis
                  (a continental competition does not judge a country: that is a fact, not a gap). Only a side with no
                  country AND no state refuses the layer - a missing country is never filled in to get past a gate.

ZONE TRAP, for a future run: the ysscores competition page prints kickoffs in US Pacific while its fixtures listing prints
Riyadh. Same site, two templates, two zones, eleven hours apart. The matcher lane took team ids from that page and no
times at all. Any future code that takes a kickoff from a ysscores template without checking it against a row whose
kickoff is already known will be eleven hours out, and the key it writes will be wrong in a way no key-shape check can
catch.

KICKOFF DRIFT, for a future run: 25 of the first layer's 47 rows are single_source for their kickoff. If a second source
later moves one of those kickoffs, the key moves with it. A later key mismatch on one of those rows is a CORRECTION, not
a duplicate - do not "fix" it by keeping both.
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAYER = os.path.join(ROOT, 'fixture_layer.json')
KEY = re.compile(r'^(\d{4}-\d{2}-\d{2})\|(\d{2}:\d{2})\|ys:(\d+)\|ys:(\d+)$')
ISO = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')
COUNTRY_BASES = ('competition declaration', 'national team')
ADDED_BY = 'fixture_layer.json - the forward walker carried this fixture and the channel file did not'


def validate(layer, feed):
    """Everything that refuses the whole layer. Skips (key already present) are not problems."""
    problems = []
    if str(layer.get('schema')) != 'fixture-layer/1':
        problems.append('schema is %r, not fixture-layer/1' % layer.get('schema'))
    seen = set()
    for i, r in enumerate(layer.get('rows') or []):
        k = str(r.get('match_key') or '')
        m = KEY.match(k)
        if not m:
            problems.append('row %d: key is not the id-pair shape: %r' % (i, k))
            continue
        if k in seen:
            problems.append('row %d: duplicate key in the layer: %s' % (i, k))
        seen.add(k)
        ko = str(r.get('kickoff_utc') or '')
        if not ISO.match(ko):
            problems.append('row %d: kickoff_utc is not a UTC instant: %r' % (i, ko))
            continue
        if m.group(1) != ko[:10] or m.group(2) != ko[11:16]:
            problems.append('row %d: key time %s|%s disagrees with kickoff_utc %s' % (i, m.group(1), m.group(2), ko))
        if (m.group(3), m.group(4)) != (str(r.get('home_team_id')), str(r.get('away_team_id'))):
            problems.append('row %d: key ids disagree with the row ids' % i)
        if not str(r.get('home_ar') or '').strip() or not str(r.get('away_ar') or '').strip():
            problems.append('row %d: a club name is missing' % i)
        if str(r.get('status') or '') == 'postponed':
            problems.append('row %d: a postponed row is not appended' % i)
        for side in ('home', 'away'):
            cs = (r.get('country_source') or {}).get(side) or {}
            country = str(cs.get('country') or '').strip()
            status = str(cs.get('status') or '')
            basis = str(cs.get('basis') or '').strip()
            if country:
                # Owner 2026-12-08: 'national_team' is a third kind of country on a side, and a deliberate one. In a
                # competition declared sides=national_teams the side is the country, so the day listing writes the
                # name it printed rather than looking one up. It is never used for a club: an unresolved club is
                # still refused, and the competition has to declare it.
                if status not in ('observed', 'supplied', 'national_team'):
                    problems.append('row %d: %s country %r has status %r' % (i, side, country, status))
                elif status == 'supplied' and not basis.startswith(COUNTRY_BASES):
                    problems.append('row %d: %s country is supplied with basis %r' % (i, side, basis[:40]))
                elif not basis:
                    problems.append('row %d: %s country has no basis' % (i, side))
            elif status != 'not_judged' or not basis:
                problems.append('row %d: %s side carries no country and no stated reason' % (i, side))
    return problems


def to_row(r):
    """A match_channels row in the shape the fixtures created before this one take."""
    single = str(r.get('kickoff_state')) == 'single_source'
    ko = str(r['kickoff_utc'])
    return {
        'match_key': r['match_key'], 'date': r['date'], 'kickoff_utc': ko, 'kickoff_gmt': ko[11:16],
        'competition': r.get('competition_ar'),
        'home': r['home_ar'], 'away': r['away_ar'],
        'home_name_ar': r['home_ar'], 'away_name_ar': r['away_ar'],
        # match_channels' own status vocabulary for a kickoff: 'confirmed' or 'single-source'. 'two-source' was a
        # word this lane invented, so the row now says what every other row in the file says, and the layer's own
        # label rides in kickoff_state for the centre to read.
        'status': 'single-source' if single else 'confirmed',
        'status_ar': 'الموعد من مصدر واحد' if single else 'الموعد مؤكد من مصدرين',
        'state_default': 'not_started', 'pairs': [], 'broadcasts': [], 'channel_state': 'not_yet',
        'channel_kind': None,
        # Owner 2026-12-08: the canon states the kickoff the row publishes. Stripping the Z made appended rows
        # disagree with their own kickoff_utc and the canon-time guard refuses that; the Z stays.
        'canon': '%s|ys:%s|ys:%s' % (ko, r['home_team_id'], r['away_team_id']),
        # Owner 2026-12-09: the correction branch may move a kickoff only by bringing the reading that states it,
        # so the reading has to survive to_row() or the gate refuses every move it is supposed to allow.
        'kickoff_sources': [x for x in (r.get('kickoff_sources') or []) if isinstance(x, dict)] or None,
        'kickoff_state': r.get('kickoff_state'), 'country_source': r.get('country_source'),
        'fixture_layer_source': r.get('source'),
        # a layer that carries its own provenance names its own file; the forward walk's rows keep the default
        'added_by': r.get('added_by') or ADDED_BY,
    }


def id_pair(match_key):
    m = KEY.match(str(match_key or ''))
    return (m.group(3), m.group(4)) if m else (None, None)


# the fields a correction carries: the time it moves to, and the provenance of that time
CORRECTION_FIELDS = ('date', 'kickoff_utc', 'canon', 'status', 'status_ar', 'kickoff_state',
                     'kickoff_source', 'country_source', 'fixture_layer_source')


def merge(feed, layer):
    """Append the layer's new rows to feed in place, and re-key a row whose time it corrects."""
    out = {'appended': 0, 'skipped': 0, 'rekeyed': 0, 'retired': 0, 'refused': len(layer.get('refused') or []), 'problems': []}
    out['problems'] = validate(layer, feed)
    if out['problems']:
        return out
    have = {m.get('match_key') for m in feed.get('matches') or []}
    by_pair = {}
    moved_away = set()
    for m in feed.get('matches') or []:
        by_pair.setdefault(id_pair(m.get('match_key')), m)
        for k in m.get('legacy_keys') or []:
            moved_away.add(k)
        for j in m.get('rejected_legacy_keys') or []:
            if isinstance(j, dict) and j.get('key'):
                moved_away.add(j['key'])
        if m.get('rekeyed_from'):
            moved_away.add(m['rekeyed_from'])
    for r in layer.get('rows') or []:
        k = r.get('match_key')
        if k in have:
            out['skipped'] += 1
            continue
        if k in moved_away:
            # owner 2026-12-07: a key a row has been moved away from is not a new fixture. Without this a
            # resurfaced seed re-opens the duplicate the re-key path closed, which is the whole bug.
            out['retired'] += 1
            continue
        pair = id_pair(k)
        old = by_pair.get(pair) if pair[0] else None
        if old is not None:
            # the same fixture under a different time: a correction, not a second fixture
            retired = old.get('match_key')
            was = old.get('kickoff_utc')
            # Owner 2026-12-09 (parent 08:09): canon and kickoff_utc are one source of truth for one fact. A row
            # publishing 18:00Z in canon and nothing in kickoff_utc says two things at once, and the app reads
            # kickoff_utc - so it shows midnight while the file also claims 18:00. Such a row is not re-keyed at all.
            canon_time = str(old.get('canon') or '').split('|')[0]
            if canon_time and canon_time != str(was or ''):
                out['refused'] += 1
                out.setdefault('refusals', []).append(
                    '%s: the row says %s in kickoff_utc and %s in canon; one row cannot publish two times'
                    % (k, was, canon_time))
                continue
            new = to_row(r)
            want = new.get('kickoff_utc')
            # Owner 2026-12-09 (parent): a published time that none of the row's own kickoff_sources[] states is a
            # time with no evidence - and this branch was the writer that moved the time and left the sources behind,
            # so the row said two things at once. The layer may move the time only by bringing the reading with it:
            # url, read_at_utc and value_utc, in the same operation. The time and its evidence move together or
            # neither moves; a move with no reading is refused and the row keeps the time it published.
            # Owner 2026-12-09 (parent 08:09): a move to no time at all is still a move. The gate refused a
            # different time and let the time be removed, which is how a published 18:00 became null with the canon
            # still saying 18:00. Removing a published time needs its own reading, and the layer does not carry one.
            if was and not want:
                out['refused'] += 1
                out.setdefault('refusals', []).append(
                    '%s: the layer would move the published time %s to no time at all; a removal is not a correction'
                    % (k, was))
                continue
            if want and want != was:
                sources = [s for s in (old.get('kickoff_sources') or []) if isinstance(s, dict)]
                backed = any(s.get('value_utc') == want for s in sources)
                if not backed:
                    full = [s for s in (new.get('kickoff_sources') or [])
                            if isinstance(s, dict) and s.get('url') and s.get('read_at_utc')
                            and s.get('value_utc') == want]
                    if full:
                        old['kickoff_sources'] = full[:1] + sources
                        backed = True
                if not backed:
                    out['refused'] += 1
                    out.setdefault('refusals', []).append(
                        '%s: the layer says %s and no reading on the row states it; the time and its evidence move '
                        'together or neither moves' % (k, want))
                    continue
            # legacy_keys promises every key in it names the same kickoff as the row (tests/test_legacy_key_kickoff).
            # A retired key that names a different time is not a legacy key: it goes where a moved key belongs.
            legacy = list(old.get('legacy_keys') or [])
            if retired not in legacy and was == (want or was):
                legacy.append(retired)
                old['legacy_keys'] = legacy
            elif retired and retired != k:
                rejected = list(old.get('rejected_legacy_keys') or [])
                if not any(isinstance(j, dict) and j.get('key') == retired for j in rejected):
                    rejected.append({'key': retired,
                                     'why': 'retired by a correction to %s; the old key names the old time'
                                            % str(want or k)})
                old['rejected_legacy_keys'] = rejected
            for f in CORRECTION_FIELDS:
                if new.get(f) is not None:
                    old[f] = new[f]
            old['match_key'] = k
            # a field that points at the key it sits on carries no information and cannot be followed
            if retired and retired != k:
                old['rekeyed_from'] = retired
            else:
                old.pop('rekeyed_from', None)
            have.add(k)
            have.discard(retired)
            by_pair[pair] = old
            out['rekeyed'] += 1
            continue
        feed['matches'].append(to_row(r))
        have.add(k)
        by_pair[pair] = feed['matches'][-1]
        out['appended'] += 1
    return out


def merge_from_repo(feed, path=None):
    """Read fixture_layer.json if it is there. An absent layer is a quiet cycle, not a failure."""
    p = path or LAYER
    if not os.path.exists(p):
        return {'appended': 0, 'skipped': 0, 'refused': 0, 'problems': [], 'absent': True}
    with open(p, encoding='utf-8') as f:
        return merge(feed, json.load(f))


if __name__ == '__main__':
    with open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8') as f:
        feed = json.load(f)
    res = merge_from_repo(feed)
    print(json.dumps({k: res[k] for k in ('appended', 'skipped', 'refused', 'absent') if k in res}, indent=1))
    for p in res['problems'][:10]:
        print('  !', p)
    raise SystemExit(1 if res['problems'] else 0)
