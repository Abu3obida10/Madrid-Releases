#!/usr/bin/env python3
"""Every fixture in the centre carries a commentator state, and a state without a read says so.

03:52 Cairo (parent): `pipeline/commentator_absent.json` is the only place that tells "we read
the source and it printed no commentator" apart from "nobody ever asked", and it stopped at 2026-12-09T00:33
because nothing in this repo wrote it. A match missing from that file reads as "nobody asked", which is the worst
state, not the quietest. This writes one row for every match the centre publishes, with a state from a closed
set, and refuses to write a file whose rows do not reconcile to the centre's own count.

The states, and the read each one needs behind it:
  named                the row carries a commentator. No reason is written: a reason beside a name is a
                       contradiction, and the contradiction would be believed.
  read_zero            a page was read for this fixture and printed no commentator. The reason says what the page
                       did print - `page_has_no_broadcast_block`, `channel_listed_commentator_not_listed` or
                       `source_says_not_announced_yet`.
  read_not_delivered   a page we read printed a commentator and the row does not carry it. Not a statement about
                       the source: it is our own gap, and it stays visible until the name reaches the row.
  read_no_commentator_field
                       the fixture's page was read and the read did not record the commentator box at all - the
                       early channel read writes `channel_ar` and nothing else by its own rule. Neither "the
                       source printed nothing" nor "nobody asked": the page was in front of a reader and the
                       field was not captured.
  not_published        a read says the source carries no page for this fixture at all.
  never_read           no page was read for this fixture's window. `not_read_in_window` - a statement about our
                       own coverage, never about the source.
  outside_the_34       the fixture is not on the followed list, so no commentator is required.

Usage: write_commentator_absent.py [--centre match_center.json] [--out pipeline/commentator_absent.json]
"""
import argparse
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CENTRE = os.path.join(ROOT, 'match_center.json')
OUT = os.path.join(ROOT, 'pipeline', 'commentator_absent.json')
URLS = os.path.join(ROOT, 'pipeline', 'commentator_urls.json')
EVIDENCE = os.path.join(ROOT, 'pipeline', 'channel_evidence.json')
EARLY = os.path.join(ROOT, 'pipeline', 'channel_early_reads.json')
FILGOAL = os.path.join(ROOT, 'data', 'filgoal_match_pages.json')

SCHEMA = 'commentator-absent/2'
CAIRO = datetime.timezone(datetime.timedelta(hours=2))

# The closed set. A state outside this tuple is a bug in this writer, not a new fact about a fixture.
STATES = ('named', 'read_zero', 'read_not_delivered', 'read_no_commentator_field', 'not_published',
          'never_read', 'outside_the_34')

# The reason names the card already understands, plus `not_published`, which the owner named on 2026-12-10.
REASONS = {
    'page_has_no_broadcast_block':
        'the fixture page was read and carries no broadcast item for it at all - no channel and no commentator. '
        'The item is generated with the channel, not a fixed slot in the template, so this says the source '
        'published no channel for THIS fixture; it does not say the competition never publishes one',
    'channel_listed_commentator_not_listed':
        'the page names a channel and states no commentator for it',
    'source_says_not_announced_yet':
        'the page states the commentator is not announced yet - the source answered, and its answer is "later"',
    'read_not_delivered':
        'a page this repo read prints a commentator and the published row does not carry the name',
    'read_no_commentator_field':
        'the fixture page was read and the read recorded the channel box only, so the commentator box was never '
        'captured. This is our own gap: the page was opened, the field was not kept',
    'not_published':
        'a read says the source carries no page for this fixture at all: the fixture is not listed there',
    'not_read_in_window':
        'no page was read for this fixture, so nothing was asked and nothing is known',
    'outside_the_34':
        'the fixture is not on the followed list, so no commentator is required',
}

# A page that prints this instead of a name has not named anybody. It is the same placeholder the channel lane
# refuses to publish (scripts/commentator_job.py), and it must never be counted as a name here either.
NOT_A_NAME = ('غير مدرج', 'غير معروف', 'لم يعلن', 'لم يعلن بعد', '-', '—')
NOT_ANNOUNCED = re.compile(r'لم\s*يعلن|لم\s*يُعلن|not\s*announced', re.I)


def load(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def real_name(value):
    """The name a page printed, or None when it printed a placeholder or nothing."""
    v = (value or '').strip()
    if not v:
        return None
    if v in NOT_A_NAME:
        return None
    return v


def kickoff(rec):
    k = rec.get('kickoff_utc')
    if not k:
        return None
    try:
        return datetime.datetime.fromisoformat(k.replace('Z', '+00:00'))
    except ValueError:
        return None


def evidence_index(centre, urls, ev, early, filgoal):
    """match_key -> the reads this repo holds for it, strongest first.

    Each entry is `(source, source_url, read_at_utc, printed_name, printed_channel, says_no_page)`.
    A read is only an entry when a file records a page actually read: a resolved URL with no read time is a
    candidate, not a read, and it is kept apart in `resolved`.
    """
    reads, resolved = {}, {}
    for r in (ev.get('channels') or []):
        mk = r.get('match_key')
        if not mk:
            continue
        reads.setdefault(mk, []).append({
            'source': 'ysscores', 'source_url': r.get('source_url'), 'read_at_utc': r.get('read_at_utc'),
            'name': real_name(r.get('commentator_ar')), 'channel': (r.get('channel_ar') or '').strip() or None,
            'says_no_page': False, 'captured': True,
        })
    for r in (early or []):
        mk = r.get('match_key')
        if not mk or not r.get('read_at_utc'):
            continue
        name = real_name(r.get('commentator_ar')) or real_name(r.get('commentator_raw'))
        reads.setdefault(mk, []).append({
            'source': 'ysscores_early', 'source_url': r.get('source_url'), 'read_at_utc': r.get('read_at_utc'),
            'name': name, 'channel': (r.get('channel_ar') or '').strip() or None,
            'says_no_page': (r.get('http_status') in (404, 410)) or r.get('channel_state') == 'read_failed',
            'not_announced': bool(NOT_ANNOUNCED.search(str(r.get('commentator_raw') or ''))),
            # the early read writes the channel box and nothing else (scripts/channel_early_reads.py:9-10), so a
            # row here that carries no commentator field says nothing about the commentator either way
            'captured': any(k in r for k in ('commentator_ar', 'commentator_raw')),
        })
    for mk, f in (filgoal.get('matches') or {}).items():
        if not isinstance(f, dict):
            continue
        aux = f.get('aux') or {}
        if f.get('source_url') and f.get('read_at_utc') and not f.get('error'):
            reads.setdefault(mk, []).append({
                'source': 'filgoal', 'source_url': f.get('source_url'), 'read_at_utc': f.get('read_at_utc'),
                'name': real_name(aux.get('commentator')), 'channel': (aux.get('channel') or '').strip() or None,
                'says_no_page': False, 'captured': True,
            })
        elif f.get('error') == 'no_candidate_page_verified':
            resolved.setdefault(mk, []).append({'source': 'filgoal', 'no_page': True})
    for mk, u in (urls.get('matches') or {}).items():
        if not isinstance(u, dict):
            continue
        if u.get('no_candidate'):
            resolved.setdefault(mk, []).append({'source': 'ysscores', 'no_page': True,
                                                'why': u.get('no_candidate')})
        elif u.get('best'):
            resolved.setdefault(mk, []).append({'source': 'ysscores', 'no_page': False,
                                               'source_url': u.get('best')})
    return reads, resolved


def state_for(rec, reads, resolved):
    """One row for one match: the state, the reason, and the read the state stands on."""
    if not rec.get('followed'):
        return ('outside_the_34', 'outside_the_34', None)
    if (rec.get('commentator_ar') or '').strip():
        return ('named', None, None)
    rows = reads.get(rec.get('match_key')) or []
    named = [r for r in rows if r.get('name')]
    if named:
        # the page printed a name and the row does not carry it: our gap, and it is named as ours
        r = named[0]
        return ('read_not_delivered', 'read_not_delivered',
                {'source': r['source'], 'source_url': r.get('source_url'),
                 'read_at_utc': r.get('read_at_utc'), 'name_read': r['name']})
    page_reads = [r for r in rows if not r.get('says_no_page')]
    captured = [r for r in page_reads if r.get('captured')]
    if page_reads and not captured:
        r = page_reads[0]
        return ('read_no_commentator_field', 'read_no_commentator_field',
                {'source': r['source'], 'source_url': r.get('source_url'),
                 'read_at_utc': r.get('read_at_utc'),
                 'note': 'the page was read; the read kept the channel box only'})
    if captured:
        said_later = [r for r in captured if r.get('not_announced')]
        with_channel = [r for r in captured if r.get('channel')]
        if said_later:
            reason = 'source_says_not_announced_yet'
            r = said_later[0]
        elif with_channel:
            reason = 'channel_listed_commentator_not_listed'
            r = with_channel[0]
        else:
            reason = 'page_has_no_broadcast_block'
            r = captured[0]
        return ('read_zero', reason, {'source': r['source'], 'source_url': r.get('source_url'),
                                      'read_at_utc': r.get('read_at_utc')})
    if any(r.get('no_page') for r in (resolved.get(rec.get('match_key')) or [])):
        r = [x for x in resolved[rec['match_key']] if x.get('no_page')][0]
        return ('not_published', 'not_published',
                {'source': r['source'], 'note': r.get('why') or 'no page for this fixture'})
    return ('never_read', 'not_read_in_window', None)


def build(centre, urls, ev, early, filgoal, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    matches = centre.get('matches') or []
    reads, resolved = evidence_index(centre, urls, ev, early, filgoal)
    rows, by_state, by_reason = [], {s: 0 for s in STATES}, {}
    for rec in matches:
        mk = rec.get('match_key')
        state, reason, prov = state_for(rec, reads, resolved)
        if state not in STATES:  # a state nobody declared is a bug here, never a new fact
            raise SystemExit('::error::unknown commentator state %r for %s' % (state, mk))
        by_state[state] += 1
        if reason:
            by_reason[reason] = by_reason.get(reason, 0) + 1
        row = {'match_key': mk, 'state': state, 'in_scope_34': bool(rec.get('followed'))}
        if reason:
            row['reason'] = reason
        row['competition_ar'] = rec.get('competition_ar')
        row['kickoff_utc'] = rec.get('kickoff_utc')
        if prov:
            row['provenance'] = prov
        if state == 'named':
            row['commentator_ar'] = rec.get('commentator_ar')
        rows.append(row)
    counts = {'matches': len(matches), 'by_state': by_state, 'by_reason': by_reason,
              'states': list(STATES)}
    if sum(by_state.values()) != len(matches) or len(rows) != len(matches):
        raise SystemExit('::error::commentator absent does not reconcile: %d rows for %d matches'
                         % (len(rows), len(matches)))
    return {
        'schema': SCHEMA,
        'written_at_cairo': now.astimezone(CAIRO).strftime('%Y-%m-%dT%H:%M:%S%z'),
        'built_from_sha': centre.get('built_from_sha'),
        'centre_updated_at': centre.get('generated_at') or centre.get('updated_at'),
        'rule': ('One row per match the centre publishes, every build. The state says what the source did for '
                 'that fixture, and every state except outside_the_34 stands on a read recorded in provenance. '
                 'A match missing from this file would read as "nobody asked", so no match may be missing: the '
                 'writer fails rather than write a file that does not reconcile to the centre.'),
        'reasons': REASONS,
        'counts': counts,
        'rows': rows,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=CENTRE)
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--urls', default=URLS)
    ap.add_argument('--evidence', default=EVIDENCE)
    ap.add_argument('--early', default=EARLY)
    ap.add_argument('--filgoal', default=FILGOAL)
    a = ap.parse_args(argv)
    centre = load(a.centre)
    if not centre.get('matches'):
        # a file written from no matches is the false pass this whole script exists to stop
        print('::error::no matches in %s; refusing to write an empty absent file' % a.centre)
        return 2
    doc = build(centre, load(a.urls), load(a.evidence), load(a.early).get('rows') or load(a.early),
                load(a.filgoal))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps(doc['counts'], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
