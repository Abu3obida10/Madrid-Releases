"""health/match_scorers_status.json: a scorers run that failed says why, in a file.

Owner 2026-12-15 (parent 18:53 Cairo): run 81 spent 21 minutes and its only annotation was "Process completed with
exit code 1" - the step's own trap message never reached the run summary, so a red lane said nothing. This writes the
same shape `health/news_status.json` uses, on every run including a failed one:

    last_attempt_utc · last_success_utc · ok · reason · items · step · built_from_sha

`last_success_utc` only moves on a run that published; a failed attempt keeps the previous value, so the gap is the
evidence rather than the report.
"""
import argparse
import datetime as dt
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'health', 'match_scorers_status.json')
SCHEMA = 'match-scorers-status/1'


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00', 'Z')


def _count(path=os.path.join(ROOT, 'match_scorers.json')):
    try:
        with io.open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    for key in ('matches', 'rows', 'scorers'):
        if isinstance(doc.get(key), (list, dict)):
            return len(doc[key])
    return None


def _sha():
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True,
                              check=False).stdout.strip() or None
    except OSError:
        return None


def build(previous=None, ok=False, reason='', step=None, items=None, now=None):
    previous = previous or {}
    return {'schema': SCHEMA,
            'note': 'written by scripts/write_match_scorers_status.py on every run, including a failed one; '
                    'last_success_utc only moves on a run that published',
            'last_attempt_utc': now or _now(),
            'last_success_utc': (now or _now()) if ok else previous.get('last_success_utc'),
            'ok': bool(ok),
            'reason': reason or ('published' if ok else 'unknown'),
            'step': step,
            'items': items if items is not None else previous.get('items'),
            'built_from_sha': _sha()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--ok', action='store_true')
    ap.add_argument('--reason', default='')
    ap.add_argument('--step', default=None)
    ap.add_argument('--items', type=int, default=None)
    ap.add_argument('--reason-file', default=None, help='a file a failing step wrote its reason into')
    ap.add_argument('--path', default=PATH)
    a = ap.parse_args(argv)
    previous = {}
    if os.path.exists(a.path):
        try:
            previous = json.load(io.open(a.path, encoding='utf-8'))
        except (OSError, ValueError):
            previous = {}
    reason = a.reason
    if not reason and a.reason_file and os.path.exists(a.reason_file):
        reason = (io.open(a.reason_file, encoding='utf-8').read().strip() or '')[:400]
    if not reason:
        reason = 'published' if a.ok else 'no reason recorded by the step'
    doc = build(previous, ok=a.ok, reason=reason, step=a.step,
                items=a.items if a.items is not None else _count())
    if a.write:
        os.makedirs(os.path.dirname(a.path), exist_ok=True)
        with io.open(a.path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
    print(json.dumps({k: doc[k] for k in ('ok', 'reason', 'last_attempt_utc', 'last_success_utc', 'items')},
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
