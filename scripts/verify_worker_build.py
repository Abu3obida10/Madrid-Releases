#!/usr/bin/env python3
"""Refuse a deploy whose BUILD tag did not change, and refuse a payload that is not the one being served.

Owner 2026-12-13 (parent): "خلّي التنزيل يفشل لو BUILD ماتغيّرش." A deployed worker payload does not take effect while
a Durable Object isolate is warm, so the deploy response says nothing about what is serving - and a deploy whose BUILD
tag is the same as before means the edit was lost, not that nothing needed changing. Every deploy here carries a
distinct tag for that reason; this is the check that makes it true instead of a habit.

It reads the live worker and the committed meta:

  * the tag on `/` and on `/debug` must agree - two answers to one question is a deploy half-applied;
  * the tag must equal the one `--expect` names, when the caller knows it;
  * the tag must differ from `worker/madrid-live.meta.json`'s recorded build, unless `--first` is passed, because a
    deploy that reuses the previous tag cannot be told apart from a deploy that did nothing;
  * the committed `worker/madrid-live.deployed` must carry the tag, so the payload on disk is the one deployed.

Usage: verify_worker_build.py --expect '2026-12-13T02:12Z#channel-aging' [--url https://...]
Exit: 0 when the served worker is the build asked for, 1 otherwise, with the reason on stdout.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_URL = 'https://madrid-live.mostafahassan1582000.workers.dev'


def get(url, timeout=20):
    req = urllib.request.Request(url, headers={'user-agent': 'MadridTV-personal-app',
                                               'cache-control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def build_tag(url, path=''):
    body = get('%s/%s?b=%d' % (url.rstrip('/'), path, __import__('time').time()))
    doc = json.loads(body.decode('utf-8'))
    return doc.get('build'), doc


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default=DEFAULT_URL)
    ap.add_argument('--expect', default=None, help='the BUILD tag this deploy was supposed to publish')
    ap.add_argument('--first', action='store_true', help='the recorded build is not expected to differ')
    a = ap.parse_args(argv)

    problems = []
    try:
        root_tag, _ = build_tag(a.url, '')
        debug_tag, _ = build_tag(a.url, 'debug')
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, OSError) as e:
        # Owner 2026-12-19 (via parent): the sentence already says nothing is known. Nothing known is not a
        # verdict about the deploy, so it is 3: the caller decides whether to keep the deploy or stop it.
        print('NOT MEASURED: the worker could not be read (%r), so nothing about the deploy is known' % (e,))
        return 3

    if not root_tag or not debug_tag:
        problems.append('the worker answered without a BUILD tag (/ says %r, /debug says %r)' % (root_tag, debug_tag))
    elif root_tag != debug_tag:
        problems.append('two answers for one question: / says %r and /debug says %r' % (root_tag, debug_tag))
    if a.expect and root_tag != a.expect:
        problems.append('the worker is serving %r and this deploy expected %r' % (root_tag, a.expect))

    meta_path = os.path.join(ROOT, 'worker', 'madrid-live.meta.json')
    recorded = None
    try:
        with open(meta_path, encoding='utf-8') as fh:
            recorded = json.load(fh).get('build')
    except (OSError, ValueError):
        problems.append('%s could not be read, so the previous build is unknown' % os.path.relpath(meta_path, ROOT))
    if recorded and root_tag and root_tag == recorded and not a.first:
        problems.append('the served BUILD tag is the one already recorded (%r): a deploy that reuses the tag cannot '
                        'be told apart from a deploy that did nothing' % recorded)

    payload = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
    try:
        with open(payload, 'rb') as fh:
            blob = fh.read()
        if root_tag and root_tag.encode() not in blob:
            problems.append('%s does not carry the tag the worker is serving (%r), so the payload on disk is not the '
                            'one deployed' % (os.path.relpath(payload, ROOT), root_tag))
    except OSError:
        problems.append('%s is missing, so the deployed payload is not in the repo' % os.path.relpath(payload, ROOT))

    if problems:
        for p in problems:
            print('FAIL: %s' % p)
        return 1
    if recorded and recorded != root_tag:
        print('OK: the worker is serving %r, on / and on /debug, different from the recorded %r'
              % (root_tag, recorded))
    else:
        print('OK: the worker is serving %r, on / and on /debug' % root_tag)
    return 0


if __name__ == '__main__':
    sys.exit(main())
