# -*- coding: utf-8 -*-
"""Publish the card the reader just wrote to the private route, and prove it landed.

Why this exists
---------------
`scripts/read_livefeed_card.py --write` measures the source and writes
`pipeline/channels_lane/state/livefeed.json`; until 2026-12-18 the lane then published nothing, so a run that read
18 matches left every reader - the app included - with the card from 2026-12-16. This step is the publish: one POST
to the worker's private route, and a failure that names itself when the acknowledgment does not match what was sent.

What it refuses to do
---------------------
* It never treats a 2xx as success on its own: the acknowledgment must carry `ok: true`, a `generation`, and counts
  equal to the counts of the payload that was sent. A body that says `ok` but counts 0 rows is a failed publish.
* It never hides a rejection. A 409 (`match_count_drop`, `row_drop_over_10pct`) is printed with the worker's
  `kept_generation` and `kept_counts` and exits non-zero: a short snapshot must not replace a full one, and the run
  must say so rather than pass quietly.
* It never invents a name. A row the name map does not know keeps `channel: null` and `channel_name_unresolved: true`;
  the count of those rows is sent, acknowledged and printed.

Usage
-----
    python3 scripts/publish_livefeed_snapshot.py                 # publish and verify
    python3 scripts/publish_livefeed_snapshot.py --dry-run       # print what would be sent, send nothing
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARD = os.path.join(ROOT, 'pipeline', 'channels_lane', 'state', 'livefeed.json')
URL = 'https://madrid-live-feed.mostafahassan1582000.workers.dev/v1/livefeed/schedule'


def counts(matches):
    """The same five numbers the worker counts, counted the same way, from the payload about to be sent."""
    rows = unresolved = beam = 0
    ids = set()
    for m in matches:
        for c in (m.get('channels') or []):
            rows += 1
            if c.get('channel_name_unresolved'):
                unresolved += 1
            if c.get('beam') is True:
                beam += 1
            ident = c.get('channel') or c.get('channel_token')
            if ident:
                ids.add(ident)
    return {'matches': len(matches), 'rows': rows, 'unresolved': unresolved, 'beam': beam, 'channels': len(ids)}


def post(url, body, key, timeout=45):
    cmd = ['curl', '-sS', '--max-time', str(timeout), '-X', 'POST',
           '-H', 'content-type: application/json', '-H', 'x-publish-key: ' + key,
           '--data-binary', '@-', '-w', '\n%{http_code}', url]
    r = subprocess.run(cmd, input=body, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError('curl failed: %s' % (r.stderr or r.returncode))
    text, _, code = r.stdout.rpartition('\n')
    return text, code.strip()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--url', default=URL)
    args = ap.parse_args(argv)

    key = os.environ.get('LIVEFEED_PUBLISH_KEY') or ''
    try:
        doc = json.load(open(CARD, encoding='utf-8')).get('structured') or {}
    except Exception as exc:                                     # noqa: BLE001 - a missing card is a loud failure
        print(json.dumps({'publish_failed': 'no card to publish: %s' % exc, 'published': False}, ensure_ascii=False))
        return 2

    matches = doc.get('matches') or []
    if not matches:
        print(json.dumps({'publish_failed': 'the card carries no match', 'published': False}, ensure_ascii=False))
        return 2
    card_date = matches[0].get('server_date')
    sent = counts(matches)
    payload = {'card_date': card_date, 'read_at': doc.get('read_at'),
               'payload_sha256': doc.get('payload_sha256'), 'source': 'https://live-feed.net/tv-guide',
               'matches': matches}
    body = json.dumps(payload, ensure_ascii=False)
    if args.dry_run:
        print(json.dumps({'would_send_bytes': len(body), 'card_date': card_date, 'counts': sent,
                          'payload_sha256': doc.get('payload_sha256'), 'key_present': bool(key),
                          'published': False}, ensure_ascii=False))
        return 0
    if not key:
        print(json.dumps({'publish_failed': 'LIVEFEED_PUBLISH_KEY is not set', 'published': False}, ensure_ascii=False))
        return 2

    try:
        text, code = post(args.url, body, key)
    except Exception as exc:                                     # noqa: BLE001 - a failed post is a failed publish
        print(json.dumps({'publish_failed': str(exc), 'published': False}, ensure_ascii=False))
        return 2
    try:
        ack = json.loads(text)
    except Exception:                                            # noqa: BLE001
        print(json.dumps({'publish_failed': 'the worker answered %s with no JSON' % code,
                          'body': text[:400], 'published': False}, ensure_ascii=False))
        return 2

    if code != '200' or ack.get('ok') is not True:
        # 2026-12-19 (main 15:52 Cairo): this printed error/kept_*/offered_* and dropped everything else the worker
        # said. A 409 guard_error carries its reason in `detail`, and a rule refusal carries `rule` - both were thrown
        # away, so three runs read as "kept_generation: null" (a missing field, printed as null) instead of naming the
        # exception. The whole acknowledgment is printed now; a refusal that cannot name itself is not a report.
        out = {'publish_failed': 'the worker refused the snapshot', 'status': code,
               'error': ack.get('error'), 'rule': ack.get('rule'), 'detail': ack.get('detail'),
               'kept_generation': ack.get('kept_generation'), 'kept_card_date': ack.get('kept_card_date'),
               'kept_counts': ack.get('kept_counts'), 'offered_counts': ack.get('offered_counts') or sent,
               'source_read_at': ack.get('source_read_at'), 'ack': ack, 'published': False}
        print(json.dumps(out, ensure_ascii=False))
        return 2

    generation = ack.get('generation')
    if not isinstance(generation, int):
        print(json.dumps({'publish_failed': 'the acknowledgment carries no generation', 'body': ack,
                          'published': False}, ensure_ascii=False))
        return 2
    ack_counts = ack.get('counts') or {}
    if ack_counts != sent:
        print(json.dumps({'publish_failed': 'the acknowledgment counts do not match what was sent',
                          'sent': sent, 'acknowledged': ack_counts, 'published': False}, ensure_ascii=False))
        return 2

    print(json.dumps({'published': True, 'generation': generation, 'card_date': card_date,
                      'payload_sha256': doc.get('payload_sha256'), 'counts': sent,
                      'missing_at_source': ack.get('missing_at_source') or [],
                      'returned_from_missing': ack.get('returned_from_missing') or [],
                      'source_read_at': ack.get('source_read_at')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
