#!/usr/bin/env python3
"""The verified-pair file is read in production and nothing in the repo writes it: judge its age instead.

Owner 2026-12-10 (parent): `scripts/lineup_alias_evidence.json` is read by `unmapped_coverage.classify` and by
`build_expected_lineups`, and no script in this repo produces it - the lane found the pairs, wrote them to /tmp and
a person copied them in. A file a person copies by hand is a file whose age nobody watches: it can sit at five
pairs for a month while every lane reports green, because nothing reads the date on it.

The file already dates every pair (`verified_at`), so the guard is the missing half: it reads those dates and
fails when the newest pair is older than MAX_AGE_DAYS, when a pair carries no date, when a date is in the future,
or when the document's own `verified_at` disagrees with the newest pair. It also prints what the evidence actually
explained in the published file, because a guard that passes by comparing nothing reads exactly like a clean one.

usage: lineup_alias_evidence_guard.py [--max-age-days N] [--json]
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EVIDENCE = os.path.join(HERE, 'lineup_alias_evidence.json')
PUBLISHED = os.path.join(ROOT, 'expected_lineups.json')
MAX_AGE_DAYS = 14
FIELDS = ('home_ar', 'away_ar', 'source_home_ar', 'source_away_ar')


def _day(text):
    try:
        return dt.date.fromisoformat(str(text)[:10])
    except (TypeError, ValueError):
        return None


def check(evidence_path=EVIDENCE, published_path=PUBLISHED, max_age_days=MAX_AGE_DAYS, today=None):
    """(problems, facts). An empty problem list is the pass; facts are what it measured."""
    today = today or dt.date.today()
    try:
        with open(evidence_path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        print("WARN lineup_alias_evidence_guard: an input could not be read; nothing measured here, and the run continues")
        return ['the evidence file cannot be read: %s' % e], {}
    pairs = doc.get('pairs') or []
    problems, dates = [], []
    for i, p in enumerate(pairs):
        missing = [f for f in FIELDS if not p.get(f)]
        if missing:
            problems.append('pair %d is missing %s' % (i, ', '.join(missing)))
        day = _day(p.get('verified_at'))
        if day is None:
            problems.append('pair %d (%s × %s) carries no verified_at' % (i, p.get('home_ar'), p.get('away_ar')))
            continue
        if day > today:
            problems.append('pair %d is dated in the future (%s)' % (i, day))
        dates.append(day)
    newest = max(dates) if dates else None
    doc_day = _day(doc.get('verified_at'))
    if doc_day is None:
        problems.append('the document carries no verified_at')
    elif newest and doc_day != newest:
        problems.append('the document says verified_at %s and its newest pair says %s' % (doc_day, newest))
    age = (today - newest).days if newest else None
    if age is None:
        problems.append('no pair in the file carries a usable date, so its age cannot be known')
    elif age > max_age_days:
        problems.append('the newest verified pair is %d days old (limit %d): nothing in the repo writes this file, '
                        'so its age is the only thing that says whether it is still true' % (age, max_age_days))
    # what the evidence actually did in the published file: a pass that explained nothing is worth a line
    explained = 0
    try:
        with open(published_path, encoding='utf-8') as f:
            pub = json.load(f)
        explained = sum(1 for fx in pub.get('fixtures') or []
                        if str(fx.get('resolved_by') or '') == 'verified_pair_in_listing')
        unmapped = len(pub.get('unmapped') or [])
    except (OSError, ValueError):
        unmapped = None
    facts = {'pairs': len(pairs), 'newest_verified_at': str(newest) if newest else None, 'age_days': age,
             'doc_verified_at': str(doc_day) if doc_day else None,
             'fixtures_resolved_by_a_verified_pair': explained, 'unmapped_rows_published': unmapped}
    return problems, facts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--max-age-days', type=int, default=MAX_AGE_DAYS)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    problems, facts = check(max_age_days=a.max_age_days)
    if a.json:
        print(json.dumps({'ok': not problems, 'problems': problems, 'facts': facts}, ensure_ascii=False, indent=1))
    else:
        print('lineup_alias_evidence: %s pair(s) | newest %s (%s day(s) old) | fixtures it resolved in the published '
              'file: %s | unmapped rows published: %s'
              % (facts.get('pairs'), facts.get('newest_verified_at'), facts.get('age_days'),
                 facts.get('fixtures_resolved_by_a_verified_pair'), facts.get('unmapped_rows_published')))
        for p in problems:
            print('FAIL: %s' % p)
    return 0 if not problems else 1


if __name__ == '__main__':
    sys.exit(main())
