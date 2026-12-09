#!/usr/bin/env python3
"""Re-read the two sources for every stat row that says `conflict`, and settle what the sources settle.

Owner 2026-12-09 (parent 11:16): «إشارة الشك ما تتمسحش بمقارنة، تتمسح بقراية جديدة من المصدر». The 60 conflict rows in
match_stats.json were all read on 2026-12-04; this reads the same two pages again, with the same parsers the build
uses, and then puts each row in one of three states:

  verified  the two sources now print the same number
  near      they differ by no more than the tolerance for that kind of field - a rounding, not a disagreement
  conflict  they still differ by more, and the row keeps saying so

`tolerance_for(field)` is the one place the tolerance lives: a percentage tolerates one point, a count tolerates one
unit, anything else tolerates nothing until its shape is known. A field nobody classified gets zero, on purpose.

Read-only by default: prints the counts and the rows it would move. `--write` applies the state changes and the new
read times; it never deletes a value and never turns a conflict into a verified without a fresh read behind it.
"""
import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_match_stats as B  # noqa: E402

PERCENT_FIELDS = {'possession', 'pass_accuracy', 'duels_won_pct', 'aerial_duels_pct'}
COUNT_FIELDS = {'shots', 'shots_on_target', 'shots_off_target', 'shots_blocked', 'corners', 'offsides', 'fouls',
                'yellow_cards', 'red_cards', 'keeper_saves', 'passes', 'accurate_passes', 'tackles', 'interceptions'}
MAX_MOVED = 200
# Owner 2026-12-09 (parent 11:24): FotMob and ysscores count these two differently (FotMob 16-20 shots, ysscores 7-7
# on the same match), so a fresh read cannot settle them and no tolerance applies. They stay `conflict` whatever the
# two numbers are, with both values in sources[]; the counter in health.json shows them, it does not fix them.
NEVER_SETTLE = {'shots', 'shots_off_target'}


def tolerance_for(field):
    """How far apart two sources may be and still be describing the same fact.

    Owner 2026-12-09 (parent 11:16): a percentage tolerates one point (60% against 61% is rounding), a count tolerates
    one unit (26 shots against 25 is a different definition of a shot, not a lie). Everything else tolerates nothing
    until its shape is known - a new field defaults to zero rather than to a guess.
    """
    key = str(field or '')
    if key in PERCENT_FIELDS or key.endswith('_pct'):
        return 1
    if key in COUNT_FIELDS:
        return 1
    return 0


def _num(value):
    """The number a source printed, or None. '61%' -> 61, '26' -> 26, '244 (81%)' -> 244."""
    if value is None:
        return None
    m = re.search(r'-?\d+(?:\.\d+)?', str(value))
    return float(m.group(0)) if m else None


def classify(fotmob_pair, ys_pair, field):
    """'verified', 'near' or 'conflict' for one stat row, from the two fresh readings.

    Both sides of the stat are compared, not just the home one: a row whose home numbers agree and whose away numbers
    are four apart is a disagreement, and reading one side would have called it settled.
    """
    if field in NEVER_SETTLE:
        return 'conflict'
    try:
        fh, fa = _num(fotmob_pair[0]), _num(fotmob_pair[1])
        yh, ya = _num(ys_pair[0]), _num(ys_pair[1])
    except (TypeError, IndexError, KeyError):
        return 'conflict'
    if None in (fh, fa, yh, ya):
        return 'conflict'
    if fh == yh and fa == ya:
        return 'verified'
    tol = tolerance_for(field)
    if abs(fh - yh) <= tol and abs(fa - ya) <= tol:
        return 'near'
    return 'conflict'


def _read(fetch, url, sleep, tries=3):
    """The page, or None. A 429 is a request that was too fast, not a page that is gone: wait and ask again."""
    if not url:
        return None
    for attempt in range(tries):
        body, err = fetch(url)
        if body:
            return body
        if '429' in str(err or '') or '403' in str(err or ''):
            time.sleep(sleep * (attempt + 2) * 3)
            continue
        return None
    return None


def reread(doc, fetch=None, sleep=0.3, limit=None, tries=3, offset=0):
    fetch = fetch or (lambda url: B.fetch(url))
    moved = {'verified': [], 'near': [], 'conflict': [], 'unread': []}
    done = 0
    blocked_streak = 0
    for m in doc.get('matches') or []:
        for s in m.get('stats') or []:
            if s.get('status') != 'conflict':
                continue
            if offset and done < offset:
                done += 1
                continue
            if limit is not None and done >= limit:
                return moved
            done += 1
            srcs = {x.get('source'): x for x in (s.get('sources') or [])}
            fm, ys = srcs.get('FotMob') or {}, srcs.get('YSscores') or {}
            # Owner 2026-12-09 (parent 11:24): ysscores is the host that throttles, fotmob is not, so the slow
            # spacing is spent where it is needed. Three 429s in a row stop the run: a permanent block on this IP
            # costs the whole feed, which is worth more than a stats table.
            fm_body = _read(fetch, fm.get('url'), sleep / 10.0, tries)
            ys_body = _read(fetch, ys.get('url'), sleep, tries)
            blocked_streak = blocked_streak + 1 if (ys.get('url') and not ys_body) else 0
            if blocked_streak >= 3:
                moved['unread'].append({'match_key': m.get('match_key'), 'stat': s.get('key'),
                                        'why': 'stopped after 3 pages in a row would not load'})
                return moved
            fresh_fm = (B.parse_fotmob(fm_body)['values'] if fm_body else {}).get(s.get('key'))
            fresh_ys = (B.parse_ys_stats(ys_body) if ys_body else {}).get(s.get('key'))
            if not fresh_fm or not fresh_ys:
                # Owner 2026-12-09 (parent 11:19): a page that would not load is not a disagreement. It is a row
                # nobody read, and it says so, so the conflict count stays a count of conflicts.
                moved['unread'].append({'match_key': m.get('match_key'), 'stat': s.get('key'),
                                        'why': 'a source could not be read again'})
                continue
            verdict = classify(fresh_fm, fresh_ys, s.get('key'))
            moved[verdict].append({'match_key': m.get('match_key'), 'stat': s.get('key'),
                                   'was': [s.get('home'), s.get('away')],
                                   'fotmob': list(fresh_fm), 'ysscores': list(fresh_ys),
                                   'tolerance': tolerance_for(s.get('key'))})
    return moved


def apply_states(doc, moved, now):
    """Put the new state on the rows a fresh read settled, and leave every other row exactly as it was.

    A row that stays a conflict is not touched at all: its old reading is still the last reading, and rewriting it
    with a fresh number nobody settled would replace evidence with a newer confusion.
    """
    wanted = {}
    for verdict in ('verified', 'near'):
        for x in moved.get(verdict) or []:
            wanted[(x['match_key'], x['stat'])] = (verdict, x)
    # Owner 2026-12-09 (parent 11:20): `unread` is a result of an attempt, not a state of the row. The row keeps
    # saying `conflict` - a page that would not load settles nothing - and the reason goes on the source it was
    # trying to read, beside the reading that is already there.
    unread = {(x['match_key'], x['stat']): x for x in moved.get('unread') or []}
    touched = 0
    for m in doc.get('matches') or []:
        for s in m.get('stats') or []:
            miss = unread.get((m.get('match_key'), s.get('key')))
            if miss:
                for src in s.get('sources') or []:
                    src['reread_at'] = now
                    src['reread_error'] = miss.get('why') or 'the page could not be read again'
                continue
            hit = wanted.get((m.get('match_key'), s.get('key')))
            if not hit:
                continue
            verdict, x = hit
            s['status'] = verdict
            s['reread'] = {'at': now, 'fotmob': list(x['fotmob']), 'ysscores': list(x['ysscores']),
                           'tolerance': x['tolerance'],
                           'why': ('the two sources print the same number' if verdict == 'verified'
                                   else 'the two sources differ by no more than %s, which is rounding, not a '
                                        'disagreement' % x['tolerance'])}
            touched += 1
    return touched


def _now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--stats', default=os.path.join(os.path.dirname(HERE), 'match_stats.json'))
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--dump', default='')
    ap.add_argument('--tries', type=int, default=3)
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--sleep', type=float, default=0.3)
    a = ap.parse_args(argv)
    doc = json.load(open(a.stats, encoding='utf-8'))
    moved = reread(doc, limit=a.limit, tries=a.tries, offset=a.offset, sleep=a.sleep)
    if a.dump:
        json.dump(moved, open(a.dump, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('dumped %s' % a.dump)
    total = sum(len(v) for v in moved.values())
    print('reread: %d row(s) read again | verified %d | near %d | still conflict %d | unread %d'
          % (total, len(moved['verified']), len(moved['near']), len(moved['conflict']), len(moved['unread'])))
    for k in ('verified', 'near'):
        for x in moved[k][:10]:
            print('   %-9s %s %s | was %s | now %s vs %s | tol %s'
                  % (k, x['match_key'], x['stat'], x['was'], x['fotmob'], x['ysscores'], x['tolerance']))
    for x in moved['unread'][:5]:
        print('   unread    %s %s | %s' % (x.get('match_key'), x.get('stat'), x.get('why')))
    for x in moved['conflict'][:10]:
        print('   conflict  %s %s | %s' % (x.get('match_key'), x.get('stat'), x.get('why') or
                                           ('now %s vs %s' % (x.get('fotmob'), x.get('ysscores')))))
    if not a.write:
        print('dry run: nothing written')
        return 0
    if total > MAX_MOVED:
        print('REFUSED: %d row(s) is more than this tool was written for. Nothing written.' % total)
        return 1
    apply_states(doc, moved, now=_now())
    with open(a.stats, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('written %s' % a.stats)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
