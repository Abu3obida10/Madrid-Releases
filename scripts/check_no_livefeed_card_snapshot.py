#!/usr/bin/env python3
"""No live-feed card snapshot may appear in this repository, and the one that is already here is written down.

Owner 2026-12-16 (parent 22:02 Cairo): "no snapshot of this card goes to a public repository - not whole, not with a
field removed. The page says use=reference in robots.txt, and the card carries the transponder line of every channel
it lists." The workflow stopped committing the card that evening, but the snapshot it had committed at 09:54Z that
morning stayed in the tree: pipeline/channels_lane/state/livefeed.json, 25 matches, every channel carrying its
transponder line. The rule was enforced by a comment, and a comment cannot fail.

Owner 2026-12-18 (parent 08:26 Cairo): "حارس يفشل لو أي ملف snapshot للكارد ظهر تاني في الريبو". A new one must
fail this lane; the one that is already published is not this guard's to delete (that is the user's decision, and a
delete does not reach the commits behind it), so it is recorded in scripts/livefeed_card_snapshot_baseline.json and
named on every run instead.

What counts as a card snapshot, in two tests that do not depend on the file's name:

 - the file is JSON with structured.matches[], and at least one match carries channels[] with a transponder line
   (a `tp` value). That is the card, whatever it is called and wherever it sits.
 - the file is called livefeed.json. The card's own name is the tell even when the JSON does not parse, which is
   exactly when a silent copy would slip through.

A baselined file that is no longer there is not a failure - removing it is the fix - but the run says so, because a
baseline that keeps a name that is gone stops describing the tree.

usage: check_no_livefeed_card_snapshot.py [--root DIR] [--baseline PATH] [--quiet]
exit: 0 no new snapshot, 1 a new snapshot exists, 3 the guard could not measure
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
BASELINE = os.path.join(HERE, 'livefeed_card_snapshot_baseline.json')
CARD_NAME = 'livefeed.json'
SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 'dist', 'build'}
MAX_BYTES = 8 * 1024 * 1024


def card_shape(doc):
    """(matches, channels, transponders) when this JSON is the card, else None."""
    if not isinstance(doc, dict):
        return None
    s = doc.get('structured')
    if not isinstance(s, dict):
        return None
    ms = s.get('matches')
    if not isinstance(ms, list) or not ms:
        return None
    channels = 0
    transponders = 0
    for m in ms:
        if not isinstance(m, dict):
            continue
        for c in (m.get('channels') or []):
            channels += 1
            if isinstance(c, dict) and c.get('tp'):
                transponders += 1
    if transponders:
        return (len(ms), channels, transponders)
    return None


def scan(root):
    found = {}
    unreadable = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if not name.endswith('.json'):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, '/')
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if size > MAX_BYTES:
                unreadable.append(rel + ' (too large to read: %d bytes)' % size)
                continue
            scanned += 1
            if name == CARD_NAME:
                found[rel] = 'named ' + CARD_NAME
                continue
            try:
                with open(path, encoding='utf-8') as fh:
                    doc = json.load(fh)
            except (ValueError, OSError, UnicodeDecodeError):
                continue
            shape = card_shape(doc)
            if shape:
                found[rel] = 'matches %d, channels %d, transponders %d' % shape
    return found, scanned, unreadable


def load_baseline(path):
    if not os.path.exists(path):
        return {'known': [], 'note': 'no baseline file'}
    with open(path, encoding='utf-8') as fh:
        doc = json.load(fh)
    known = doc.get('known') or []
    if not isinstance(known, list):
        raise ValueError('baseline known must be a list')
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--baseline', default=BASELINE)
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args(argv)

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print('cannot measure: %s is not a directory' % root)
        return 3
    try:
        base = load_baseline(args.baseline)
    except (ValueError, OSError) as exc:
        print('cannot measure: baseline %s: %s' % (args.baseline, exc))
        return 3

    known = set(base.get('known') or [])
    found, scanned, unreadable = scan(root)
    new = sorted(p for p in found if p not in known)
    gone = sorted(p for p in known if p not in found)

    for path in sorted(found):
        state = 'known' if path in known else 'NEW'
        print('%-5s %s  (%s)' % (state, path, found[path]))
    for path in gone:
        print('note  %s is no longer in the tree - drop it from the baseline' % path)
    for path in unreadable:
        print('note  %s' % path)

    if new:
        print('FAIL: %d live-feed card snapshot(s) not in the baseline: %s' % (len(new), ', '.join(new)))
        print('The card carries the transponder line of every channel it lists and the source asks for '
              'use=reference; it does not belong in this repository (parent 2026-12-16 22:02 Cairo).')
        return 1

    if not args.quiet:
        print('ok: %d json file(s) scanned, %d known card snapshot(s), no new one'
              % (scanned, len(found)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
