#!/usr/bin/env python3
"""A per-source, per-fixture ledger of when each source FIRST produced a full XI.

Why: main wants to know after a week whether SofaScore is systematically earlier than
365scores, not just whether it happened once. The only way to answer that is to keep the
first sighting per source, never overwrite it, and keep the kickoff alongside so lead
times can be computed later.

Sources of truth, merged, earliest wins:
  /tmp/lineup_polls.jsonl    365scores, one row per 15-minute poll
  /tmp/ss_arrivals.jsonl     SofaScore, one line per side added by the overlay

Writes /tmp/source_first_seen.json:
  {match_key: {"kickoff_utc": ..., "365scores": iso|null, "sofascore": iso|null}}
"""
import json, os, datetime

POLLS = '/tmp/lineup_polls.jsonl'
SS = '/tmp/ss_arrivals.jsonl'
OUT = '/tmp/source_first_seen.json'


def load_out():
    try:
        return json.load(open(OUT))
    except Exception:
        return {}


def keep_earliest(rec, src, ts):
    cur = rec.get(src)
    if ts and (cur is None or ts < cur):
        rec[src] = ts


def main():
    out = load_out()

    if os.path.exists(POLLS):
        polls = sorted((json.loads(l) for l in open(POLLS) if l.strip()), key=lambda p: p['ts'])
        for p in polls:
            for k, r in p['rows'].items():
                if r.get('state') != 'both':
                    continue
                rec = out.setdefault(k, {'kickoff_utc': r.get('ko'), '365scores': None, 'sofascore': None})
                if not rec.get('kickoff_utc'):
                    rec['kickoff_utc'] = r.get('ko')
                keep_earliest(rec, '365scores', p['ts'])

    if os.path.exists(SS):
        for line in open(SS):
            if not line.strip():
                continue
            row = json.loads(line)
            k = row.get('match_key')
            if not k:
                continue
            rec = out.setdefault(k, {'kickoff_utc': row.get('kickoff_utc'), '365scores': None, 'sofascore': None})
            if not rec.get('kickoff_utc'):
                rec['kickoff_utc'] = row.get('kickoff_utc')
            keep_earliest(rec, 'sofascore', row.get('read_at'))

    # the comparison lives in the same ledger: a formation disagreement is evidence about the
    # sources, not about this fixture, and it belongs next to the first-seen times
    try:
        cmp = json.load(open('/tmp/ss_compare.json'))
    except Exception:
        cmp = {}
    for rec in cmp.get('compared') or []:
        k = rec.get('match_key')
        if not k:
            continue
        entry = out.setdefault(k, {'kickoff_utc': None, '365scores': None, 'sofascore': None})
        entry['compare'] = {'agree': {s: v['agree'] for s, v in (rec.get('sides') or {}).items()},
                            'formations': rec.get('formations') or {},
                            'flagged': rec.get('worst', 11) < 9}

    json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=1, sort_keys=True)

    both = [k for k, v in out.items() if v.get('365scores') and v.get('sofascore')]
    print('ledger: %d fixtures, %d with both sources' % (len(out), len(both)))
    for k in both:
        v = out[k]
        ko = datetime.datetime.fromisoformat(v['kickoff_utc'].replace('Z', '+00:00'))
        def lead(ts):
            t = datetime.datetime.fromisoformat(ts.replace('Z', '+00:00'))
            return round((ko - t).total_seconds() / 60)
        print('  %-40s 365 %5dm before | sofa %5dm before' % (k[:40], lead(v['365scores']), lead(v['sofascore'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
