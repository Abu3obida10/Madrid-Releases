#!/usr/bin/env python3
"""Refuse an expected_lineups.json build that carries fewer XIs than the one it would replace.

2026-12-08 (parent): refresh-lineups built this file every hour and never committed it, so the served copy stood at
the 2026-12-07 20:41Z merge. Committing the build is only safe when an empty or thinner build cannot replace a good
file (a run log read "standard lineups: 0" the same hour), so the commit is gated here.

A fixture "has an XI" when either side lists starters. The comparison is made on the fixtures still in the window:
a published fixture whose kickoff was more than 3 hours ago has rolled out and is exempt, and nothing else is.
  * the built file must have at least as many fixtures with an XI as the published file has in-window;
  * a published in-window fixture with an XI that is still in the built file must still have one.
Exit 0: commit the build. Exit 1: keep the published file, and say which fixtures and why.
Usage: guard_expected_lineups.py --built expected_lineups.json --published /tmp/published.json [--now ISO]
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone

GRACE = timedelta(hours=3)


def has_xi(fx):
    return any(len((fx.get(side) or {}).get('starters') or []) for side in ('home', 'away'))


def parse(ts):
    try:
        return datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def judge(built, published, now):
    """(ok, reasons). Both arguments are the parsed documents."""
    b = {x.get('match_key'): x for x in (built or {}).get('fixtures') or [] if isinstance(x, dict)}
    live = []
    for x in (published or {}).get('fixtures') or []:
        if not isinstance(x, dict) or not has_xi(x):
            continue
        k = parse(x.get('kickoff_utc'))
        if k is not None and k < now - GRACE:
            continue
        live.append(x)
    reasons = []
    built_xi = sum(1 for x in b.values() if has_xi(x))
    if built_xi < len(live):
        reasons.append('built has %d fixtures with an XI, published has %d still in the window' % (built_xi, len(live)))
    for x in live:
        k = x.get('match_key')
        if k in b and not has_xi(b[k]):
            reasons.append('%s had an XI and the build has none' % k)
    return (not reasons), reasons


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--built', required=True)
    ap.add_argument('--published', required=True)
    ap.add_argument('--now')
    a = ap.parse_args()
    now = parse(a.now) if a.now else datetime.now(timezone.utc)
    try:
        built = json.load(open(a.built, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('guard: built file unreadable (%s)' % e)
        return 1
    try:
        published = json.load(open(a.published, encoding='utf-8'))
    except (OSError, ValueError):
        published = {}  # nothing published yet: nothing to protect
    ok, reasons = judge(built, published, now)
    for r in reasons[:10]:
        print('guard: ' + r)
    print('guard: expected_lineups %s' % ('passes' if ok else 'REFUSED, the published file stays'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
