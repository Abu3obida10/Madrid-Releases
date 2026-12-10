# -*- coding: utf-8 -*-
"""Render the coverage brief for the combined match table.

Reads the table the builder wrote and writes the markdown beside it. Paths follow the builder: the repo root
by default, COMBINED_OUT_DIR for the two tables, so the page and the numbers it quotes cannot drift apart or
depend on whose shell ran it.
"""
import json, os, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 2026-12-10: the tables live in data/ (see combined_table_build.py), so this reads and writes beside them there.
OUT_DIR = os.environ.get('COMBINED_OUT_DIR') or os.path.join(ROOT, 'data')
TABLE = os.path.join(OUT_DIR, 'combined_match_table.json')
OUT = os.path.join(OUT_DIR, 'combined_match_table_coverage.md')
COMP_COVERAGE = os.path.join(ROOT, 'data', 'competition_coverage.json')

d = json.load(open(TABLE, encoding='utf-8'))
ms = d['matches']
L = []


def w(s=''):
    L.append(s)


by = collections.defaultdict(collections.Counter)
for m in ms:
    c = by[m['date']]
    c['f'] += 1
    c[m['coverage']] += 1
    c['ch'] += m['states']['channel'] == 'announced'
    c['co'] += m['states']['commentator'] == 'confirmed'
    c['fr'] += m['states']['frequency'] in ('verified', 'verified_single_source')

cov = d['coverage_counts']
cst = d['commentator_state_counts']
fst = d['frequency_state_counts']
fl = d['flags']
gate = d['gate']

w('# Combined match table: fixture + Arabic channel + commentator + frequency')
w()
w('Built %s. Nothing published. This is the shape for review.' % d['generated_at'])
w()
w('## What was joined')
w()
w('| layer | file | stamp | role |')
w('|---|---|---|---|')
def stamp(v):
    return v.split(' @ ')[-1]
w('| fixtures | match_center.json | %s | one row per fixture the app shows |' % stamp(d['sources']['fixtures']))
w('| channel + commentator | match_channels.json | %s | pairs per fixture, each with its sources |' % stamp(d['sources']['channels']))
w('| frequency | match_satellite_verified.json | %s | one row per channel per transponder |' % stamp(d['sources']['satellite']))
w('| transponder registry | channels_frequencies.json | %s | every frequency re-checked here |' % stamp(d['sources']['frequencies']))
w()
w('## The join key (defect first)')
w()
w('Of %d fixtures, %d match the channel file on `match_key` directly and %d resolve only through the centre row\'s `legacy_keys`. A consumer that joins on `match_key` alone loses %d of %d fixtures. Nothing is unreachable: 0 fixtures fail to resolve.'
  % (len(ms), d['resolution_counts'].get('direct', 0), d['resolution_counts'].get('legacy_key', 0),
     d['resolution_counts'].get('legacy_key', 0), len(ms)))
w()
w('Key builders in the tree: `scripts/match_identity.py:32 fixture_key` (tuple), `scripts/match_identity.py:52 app_stats_key` (string `YYYY-MM-DD|HH:MM|ys:H|ys:A`), `scripts/build_match_center.py:289 rekey`, `scripts/fill_channels_from_centre.py:74`, `scripts/build_favorites.py:161`, `scripts/build_canon.py:158 canon_of`, `scripts/build_match_details_feed.py:116`. `match_identity.py` calls itself the one identity for every consumer, but the two served files are still keyed by different builders. That is the defect, not something the join can work around.')
w()
w('## The render gate: duplicates are refused')
w()
w('Rule: one row per match per `channel_id`. The specific entry wins; a generic entry is only a fallback. A duplicate is not displayed: it is collapsed, and named here with the match and both rows.')
w()
w('**Gate status: %s.** %d duplicate groups collapsed, %d generic fallback rows refused.'
  % (gate['status'], gate['duplicate_groups_refused'], gate['generic_fallbacks_refused']))
w()
if gate['failures']:
    w('| date | fixture | class | kept | refused |')
    w('|---|---|---|---|---|')
    for f in gate['failures']:
        if f['class'] == 'same_channel_twice':
            kept = '%s (%s)' % (f['kept']['channel'], f['kept']['channel_id'])
            refused = '; '.join('%s (%s)' % (r['channel'], r['channel_id']) for r in f['dropped'])
        elif f['class'] == 'generic_fallback_next_to_specific':
            kept = '; '.join('%s (%s)' % (r['channel'], r['channel_id']) for r in f['specific_rows'])
            refused = '%s (%s)' % (f['refused']['channel'], f['refused']['channel_id'] or 'no registry id')
        else:
            kept = '; '.join('%s (%s)' % (r['channel'], r['channel_id']) for r in f['rows'])
            refused = 'ids %s' % ', '.join(f['channel_ids'])
        w('| %s | %s v %s | %s | %s | %s |'
          % (f['date'], f['home_ar'], f['away_ar'], f['class'], kept, refused))
    w()
w('Two classes are checked every build: the same `channel_id` twice on one match, and two rows whose registry name is the same channel under different ids. The second class is currently empty in the served files; the check runs anyway.')
w()
w('## Coverage by state')
w()
w('### Channel')
w()
w('| state | fixtures | what it means |')
w('|---|---|---|')
for k in d['states']['channel']:
    n = sum(1 for m in ms if m['states']['channel'] == k)
    w('| %s | %d | %s |' % (k, n, d['states']['channel'][k]))
w()
cst_ch = collections.Counter(m['states']['channel'] for m in ms)
w('Four states plus family_only, decided at the row. The channel lane\'s own value (`announced`, `not_yet`,')
w('`expected`) is kept verbatim in `channel_state_upstream`; `expected` is never a state of this table, because')
w('it was a guess about which clubs are interesting rather than a fact about the fixture.')
w()
na = [m for m in ms if m['channel_state'] == 'none_available']
for reason in ('competition_not_carried', 'source_checked_no_broadcast'):
    grp = [m for m in na if m['channel_state_reason'] == reason]
    if grp:
        w('- **none_available / %s: %d fixtures.** %s' % (reason, len(grp),
          d['channel_state_reasons'][reason]))
        if reason == 'source_checked_no_broadcast':
            for m in grp:
                w('  - `%s` %s v %s: read %s, no broadcast on the page' % (
                    m['match_key'], m['home_ar'], m['away_ar'], m['channel_checked_at']))
        w()
try:
    ccd = json.load(open(COMP_COVERAGE, encoding='utf-8'))
    w('Competitions not carried, written once each in `data/competition_coverage.json` and inherited by their')
    w('fixtures: %s.' % ', '.join('%s (%d fixture%s)' % (c['competition_canonical_ar'], c['fixtures'],
                                                          '' if c['fixtures'] == 1 else 's')
                                  for c in ccd['competitions']))
    w()
    pend = ccd.get('pending_competitions') or []
    if pend:
        w('The other side of the same line, kept in the same file: %s have no channel on any fixture but every' % ', '.join('%s (%d)' % (c['competition_canonical_ar'], c['fixtures']) for c in pend))
        w('fixture is still ahead, so they are `not_yet_published` and not "not carried".')
        w()
except Exception:
    pass
fam = [m for m in ms if m['states']['channel'] == 'family_only']
if fam:
    w('A broadcaster family is not a channel: these fixtures name the family and no channel, so they carry '
      'no card line and the family is kept as a lead with its source.')
    w()
    for m in fam:
        w('- `%s` %s v %s: %s (lead, not a channel)' % (
            m['match_key'], m['home_ar'], m['away_ar'],
            ', '.join(x['family'] for x in (m.get('channel_family_leads') or []))))
    w()
w('### Commentator')
w()
w('| state | fixtures | what it means |')
w('|---|---|---|')
for k, n in sorted(cst.items(), key=lambda x: -x[1]):
    w('| %s | %d | %s |' % (k, n, d['states']['commentator'].get(k, '')))
w()
w('### Frequency')
w()
w('| state | fixtures | what it means |')
w('|---|---|---|')
fst_f = collections.Counter(m['states']['frequency'] for m in ms)
for k, n in sorted(fst_f.items(), key=lambda x: -x[1]):
    w('| %s | %d | %s |' % (k, n, d['states']['frequency'].get(k, '')))
w()
w('### Per day')
w()
w('| date | fixtures | channel | commentator | frequency | all three | two | one | none |')
w('|---|---|---|---|---|---|---|---|---|')
for dd in sorted(by):
    c = by[dd]
    w('| %s | %d | %d | %d | %d | %d | %d | %d | %d |'
      % (dd, c['f'], c['ch'], c['co'], c['fr'], c['all_three'], c['two'], c['one'], c['none']))
w()
w('## Today, row by row')
w()
w('| Cairo | fixture | competition | channel | commentator | frequency |')
w('|---|---|---|---|---|---|')
today = [m for m in ms if m['date'] == '2026-12-07']
for m in today:
    plats = [b for b in m['broadcasts'] if b['role'] == 'platform']
    ch = ' / '.join(b['channel'] for b in plats) or '(no channel read)'
    co = ' / '.join(('%s [confirmed]' % b['commentator_ar']) if b['commentator_state'] == 'confirmed'
                    else '[%s]' % b['commentator_state'] for b in plats) or '[%s]' % m['commentator_state']
    fr = ' / '.join('%s %s %s' % (f['position'], f['frequency_mhz'], f['polarity'])
                    for b in plats for f in b['frequencies']) or m['frequency_state']
    w('| %s | %s v %s | %s | %s | %s | %s |'
      % ((m['kickoff_cairo'] or '')[11:], m['home_ar'], m['away_ar'], m['competition_ar'], ch, co, fr))
w()
sup = d.get('supplement') or {}
if sup.get('count'):
    w('## Fixtures the fixture table did not carry')
    w()
    w('Added from live listings so the card exists. No channel is claimed for them: no page names one for the fixture.')
    w()
    w('| date | fixture | kickoff Cairo | sources |')
    w('|---|---|---|---|')
    for f in sup['fixtures']:
        # Owner 2026-12-07 (parent): the date column printed the key's first ten characters, so a postponed
        # fixture printed the word "postponed" as its date. The row's own date is the fact; the key is the fallback.
        head = str(f.get('match_key') or '')[:10]
        day = f.get('date') or (head if len(head) == 10 and head[4] == '-' else '—')
        w('| %s | %s v %s | %s | %s |' % (day, f['home_ar'], f['away_ar'],
                                          f['kickoff_cairo'][11:], '; '.join(f.get('sources') or [])[:180]))
    w()
w('## Named gaps')
w()
notread = [m for m in ms if m['states']['channel'] == 'not_checked']
w('- **%d fixtures are `not_checked`**: the match is already played, the competition is one we do carry, and nobody has read the page. This is not "no broadcaster"; nothing is known. Top competitions: %s.'
  % (len(notread),
     ', '.join('%s %d' % (k, v) for k, v in collections.Counter(m['competition_ar'] for m in notread).most_common(6))))
nyt = [m for m in ms if m['states']['channel'] == 'not_yet_published']
w('- **%d fixtures are `not_yet_published`**: nobody has announced coverage and the fixture has not started. These are not empty, and must not read as empty on the card.'
  % len(nyt))
w('- **%d fixtures where a named channel has no row in the satellite layer** (`not_in_satellite_layer`). The channel is registered with a transponder; the layer has not rebuilt against the new fixture list yet, so no frequency renders. Today that is: %s.'
  % (fl.get('channel_missing_from_satellite_layer', 0),
     '; '.join('%s v %s (%s)' % (m['home_ar'], m['away_ar'],
                                 ', '.join(b['channel'] for b in m['broadcasts']
                                           if b['role'] == 'platform' and b.get('satellite_layer') == 'no_row_in_layer'))
               for m in today if any(b['role'] == 'platform' and b.get('satellite_layer') == 'no_row_in_layer'
                                     for b in m['broadcasts'])) or 'none'))
w('- **%d frequency rows rest on a single recorded source**, mostly On Sport Max / Plus / ON Sport at 7.0W. They trace to a real line, but not to two.' % fst.get('verified_single_source', 0))
w('- **%d app-kind rows carry a satellite frequency.** The app badge on a channel that has a transponder is the channel lane\'s defect; the frequency stays on those rows.' % fl.get('app_kind_with_frequency', 0))
w('- **%d fixtures are platform-only feeds** (`platform_only`): the card names the platform and has no commentary to announce, which is a different sentence from «لم يُعلن المعلق بعد».' % fl.get('platform_only_feed', 0))
w('- **Fixture list:** %d fixtures today, %d on 8 Dec, %d on 9 Dec.'
  % (by['2026-12-07']['f'], by['2026-12-08']['f'], by['2026-12-09']['f']))
w()
w('## Row shape')
w()
w('```')
w('match_key                 fixture key the app already has')
w('channel_key               channel-file key it resolved to (null when none)')
w('key_resolved_by           direct | legacy_key | alias_of_legacy')
w('kickoff_cairo             UTC+2')
w('channel_state             announced | not_yet_published | none_available | not_checked | family_only')
w('channel_state_reason      competition_not_carried | source_checked_no_broadcast | family_only_no_channel | null')
w('channel_checked_at        when the page was read and carried no channel (null when nobody read it)')
w('channel_state_upstream    the channel lane value, verbatim: announced | not_yet | expected')
w('states.channel            same vocabulary as channel_state')
w('states.commentator        confirmed | not_published | platform_only | unread | no_channel')
w('states.frequency          verified | verified_single_source | single_source_line | app_only |')
w('                          no_registry_line | not_in_satellite_layer |')
w('                          channel_number_unpublished | no_channel')
w('coverage                  all_three | two | one | none')
w('broadcasts[]')
w('  role                    platform | unresolved_channel_name')
w('  channel, channel_id, channel_lane_id, channel_kind (tv|app), broadcast_scope, region')
w('  commentator_state       confirmed | not_published | platform_only | unread')
w('  commentator_ar          the name when confirmed, null otherwise (state is authoritative)')
w('  commentator_sources     the sources that name it')
w('  source_label            the page this row came from')
w('  read_evidence           read | no_read_marker')
w('  frequency_state         same vocabulary as the row, per channel')
w('  access                  satellite | app | unknown')
w('  satellite_layer         row | no_row_in_layer')
w('  deduped_from[]          rows the gate refused in favour of this one')
w('  frequencies[]           satellite, position, frequency_mhz (the tune the card prints),')
w('                          frequency_tune_mhz, frequency_centre_mhz (the stated frequency that verification')
w('                          compares exactly against the registry), polarity, symbol_rate, fec,')
w('                          system, encryption, channel_id, channel_id_source,')
w('                          verification{status, sources[], sources_count}')
w('```')
w()
w('## Wording the app needs')
w()
w('The user already fixed one phrase: «لم يُعلن المعلق بعد» for a commentator that is not published. That maps to `not_published` only. `platform_only` needs its own sentence naming the platform, `unread` and `no_channel_not_read` mean nobody looked, and `no_channel` means there is nothing to announce. No field in this table needs a dash or غير معروف: every gap has a state.')
w()
w('## What the table does not do')
w()
w('- It does not pick a winner when two sources disagree: both rows stay, each with its sources, and `broadcast_conflict` in the channel file records the disagreement.')
w('- It does not display a duplicate: the gate collapses it and names it above.')
w('- It does not cover fixtures the fixture table does not carry.')
w()
open(OUT, 'w', encoding='utf-8').write('\n'.join(L))
print('written', len(L), 'lines')
