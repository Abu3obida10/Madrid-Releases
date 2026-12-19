#!/usr/bin/env python3
"""Check every crest the app is handed: is it a live, square, real image?

Owner 2026-12-06 04:10Z, after a card showed Burnley's crest as a white blurry square. The question is whether the
file is bad or the app is: this reads each URL with the app's own User-Agent (ArdaTV/3), then checks the bytes -
HTTP status, size, PNG signature, and the real pixel dimensions from the header. A crest that fails any check is
listed, and the caller decides whether to null it; nothing is rewritten here.
"""
import argparse
import concurrent.futures
import json
import struct
import subprocess
import sys

# 2026-12-19 (via parent): these were two absolute paths under /downloads, which is a folder on one machine and
# nowhere on a runner. The tool then died in json.load with a traceback, which reads as "the audit failed" - the
# worst of both answers: it looks like a verdict and it never measured anything. The paths are arguments now, the
# defaults stay where they were, and a missing input is exit 3.
CH = '/downloads/match_channels.json'
OUT = '/downloads/crest_audit.json'
UA = 'ArdaTV/3'


def fetch(url):
    p = subprocess.run(['curl', '-sS', '-A', UA, '--max-time', '15', '-o', '-', '-w', '\n%{http_code}',
                        url], capture_output=True)
    raw = p.stdout
    nl = raw.rfind(b'\n')
    code = raw[nl + 1:].decode('ascii', 'ignore').strip() if nl >= 0 else ''
    body = raw[:nl] if nl >= 0 else b''
    info = {'url': url, 'http': code, 'bytes': len(body), 'png': body[:8] == b'\x89PNG\r\n\x1a\n',
            'jpeg': body[:3] == b'\xff\xd8\xff', 'w': None, 'h': None}
    if info['png'] and len(body) > 24:
        w, h = struct.unpack('>II', body[16:24])
        info['w'], info['h'] = w, h
    return info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--channels', default=CH, help='the channels file to audit (default %s)' % CH)
    ap.add_argument('--out', default=OUT, help='where the audit report goes (default %s)' % OUT)
    args = ap.parse_args(argv)
    try:
        ch = json.load(open(args.channels, encoding='utf-8'))['matches']
    except (OSError, ValueError, KeyError) as exc:
        # The input is the instrument here: without it nothing was measured, and that is not a finding about a
        # crest. Exit 3, and the caller decides.
        print('NOT MEASURED: %s: %s - nothing was audited' % (args.channels, exc))
        return 3
    urls = sorted({m[s] for m in ch for s in ('home_crest', 'away_crest') if m.get(s)})
    print('auditing %d distinct crest url(s) with User-Agent %s' % (len(urls), UA))
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        for info in ex.map(fetch, urls):
            rows.append(info)
    bad = [r for r in rows if r['http'] != '200' or not (r['png'] or r['jpeg'])]
    tiny = [r for r in rows if r['bytes'] < 1024]
    nonsquare = [r for r in rows if r['png'] and r['w'] and r['h'] and r['w'] != r['h']]
    dims = {}
    for r in rows:
        if r['w']:
            dims['%dx%d' % (r['w'], r['h'])] = dims.get('%dx%d' % (r['w'], r['h']), 0) + 1
    json.dump({'audited_at': __import__('datetime').datetime.now(__import__('datetime').timezone.utc)
               .strftime('%Y-%m-%dT%H:%M:%SZ'), 'user_agent': UA, 'count': len(rows),
               'bad': bad, 'tiny': tiny, 'nonsquare': nonsquare, 'dims': dims, 'all': rows},
              open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('live 200 + real image: %d/%d' % (len(rows) - len(bad), len(rows)))
    print('bad:', len(bad), bad[:3])
    print('under 1KB:', len(tiny))
    print('not square:', len(nonsquare), [('%s %dx%d' % (r['url'][-40:], r['w'], r['h'])) for r in nonsquare[:3]])
    print('dimensions:', sorted(dims.items(), key=lambda x: -x[1])[:6])
    return 0


if __name__ == '__main__':
    sys.exit(main())
