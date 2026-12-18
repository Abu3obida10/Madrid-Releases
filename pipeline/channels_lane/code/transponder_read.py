"""Re-read the transponder sources, on a four-hour clock.

2026-12-12 (parent): the witness age limit is six hours and the match pages are read every thirty minutes, so a
transponder source that is read once leaves every witness stale by morning and the satellite guard refuses the
build. Four hours keeps the witnesses inside the limit with real reads, not with a stamp: the transponder data does
not change every half hour, and the limit stays where it is.

Writes /downloads/pipeline/feed/transponder_reads.json with the stamp of the last real read, so a cycle can ask
"is it due" instead of re-reading fourteen pages every thirty minutes.
"""
import json, os, re, subprocess, sys, datetime, urllib.request

STATE = os.environ.get('TRANSPONDER_READS_STATE') or '/downloads/pipeline/feed/transponder_reads.json'
KOF = '/tmp/feed/kof_transponders.json'
POS = ['16.0E','13.0E','36.0E','0.8W','42.0E','19.2E','26.0E','7.0W','8.0W','52.5E','21.6E','30.0W','39.0E','5.0W']
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'
HOURS = 4


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def due():
    try:
        st = json.load(open(STATE))
    except Exception:
        return True, None
    at = st.get('read_at')
    try:
        t = datetime.datetime.fromisoformat(str(at).replace('Z', '+00:00'))
    except Exception:
        return True, at
    return (now() - t).total_seconds() >= HOURS * 3600, at


def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=30).read().decode('utf-8', 'replace')


def main(force=False):
    is_due, last = due()
    if not (is_due or force):
        print(json.dumps({'due': False, 'last_read_at': last, 'next_due_in_h': round(HOURS - (now() - datetime.datetime.fromisoformat(last.replace('Z', '+00:00'))).total_seconds() / 3600, 2)}, ensure_ascii=False))
        return 0
    rows, positions = [], {}
    for p in POS:
        try:
            h = fetch('https://en.kingofsat.net/freqs.php?pos=%s&standard=All' % p)
        except Exception as e:  # noqa: BLE001
            positions[p] = 'error: %s' % type(e).__name__
            continue
        n = 0
        for m in re.finditer(r'<tr data-frequency-id="\d+" class="frequency-row">(.*?)</tr>', h, re.S):
            b = m.group(1)
            sat = re.search(r'<a class="bld">([^<]+)</a>', b)
            fq = re.search(r'<td class="n?bld">([\d.]+)\s*([HVLR])</td>', b)
            sr = re.findall(r'<a class="bld">(\d{4,5})</a>', b)
            fec = re.findall(r'<a class="bld">(\d/\d)</a>', b)
            if not (fq and sr):
                continue
            rows.append({'position': p, 'satellite': (sat.group(1).strip() if sat else ''), 'frequency_mhz': float(fq.group(1)),
                         'polarity': fq.group(2), 'symbol_rate': int(sr[0]), 'fec': (fec[0] if fec else None)})
            n += 1
        positions[p] = n
    json.dump(rows, open(KOF, 'w'), indent=0)
    stamp = now().strftime('%Y-%m-%dT%H:%M:%SZ')
    # bein + thmanyah are read with curl: they answer a plain GET
    for name, url, out in (('bein', 'https://www.bein.com/en/frequencies/', '/tmp/feed/bein_freq.html'),
                           ('thmanyah', 'https://ask.thmanyah.com/en/what-are-the-thamanyah-satellite-channels', '/tmp/feed/thmanyah.html')):
        r = subprocess.run(['curl', '-sL', '-o', out, '-w', '%{http_code}', '--max-time', '40', '-A', UA, url], capture_output=True, text=True)
        positions[name] = r.stdout.strip()
    json.dump({'read_at': stamp, 'kingofsat_rows': len(rows), 'positions': positions,
               'lyngsat': 'read in the browser when a 7W line needs it (curl gets 403)'},
              open(STATE, 'w'), ensure_ascii=False, indent=1)
    print(json.dumps({'due': True, 'read_at': stamp, 'kingofsat_rows': len(rows), 'positions': positions}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main('--force' in sys.argv[1:]))
