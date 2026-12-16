"""Fixtures that left expected_lineups.json because they aged out of the keep window.

Parent 2026-12-16 18:06 (Cairo). A fixture older than the keep window is dropped from the file, and
the content guard in push.sh refuses a removal that no `removed:` line declares - which is the guard
doing its job. The removal is the clock, so the commit message has to name it, and it has to name the
rows and nothing wider: `removed:` is per file and per key, so a row that left for any other reason -
the source stopped covering it, it never mapped - still stops the push.

Prints the keys comma separated, on one line - the guard's own format: `removed: <path> <key>[, <key>]`.
A space separated list parses as one key that matches nothing, which is how the first attempt at this
was refused with the two rows declared and unrecognised. Prints nothing when no row aged out.

    python3 scripts/aged_out_lineups.py --base-ref origin/main --hours 24
"""
import argparse
import datetime as dt
import json
import subprocess


def keys_of(doc):
    out = {}
    for f in (doc.get('fixtures') or []):
        k = f.get('match_key')
        if k:
            out[k] = str(f.get('kickoff_utc') or '')
    return out


def aged_out(before, after, now, hours):
    gone = []
    for k, kick in keys_of(before).items():
        if k in keys_of(after):
            continue
        try:
            t = dt.datetime.fromisoformat(kick.replace('Z', '+00:00'))
        except Exception:
            continue
        if (now - t) > dt.timedelta(hours=hours):
            gone.append(k)
    return sorted(gone)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-ref', default='origin/main')
    ap.add_argument('--local', default='expected_lineups.json')
    ap.add_argument('--hours', type=int, default=24)
    a = ap.parse_args()
    shown = subprocess.run(['git', 'show', a.base_ref + ':expected_lineups.json'],
                           capture_output=True, text=True)
    if shown.returncode != 0:
        print('')
        return
    before = json.loads(shown.stdout or '{}')
    after = json.load(open(a.local, encoding='utf-8'))
    print(', '.join(aged_out(before, after, dt.datetime.now(dt.timezone.utc), a.hours)))


if __name__ == '__main__':
    main()
