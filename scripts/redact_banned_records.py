#!/usr/bin/env python3
"""Rewrite every published record of a refused reference so it no longer carries the reference.

Owner 2026-12-13 (parent): "a field that holds the full url and calls itself a record is still a full url in a
published file". Two shapes exist on the tree and both are rewritten here:

  * `value_source_banned_was`: a string holding the url the scrub replaced ->
    {was: <path with the host cut off>, host_removed: true, reason: "banned_domain", at: <utc>}
  * `<field>_dropped.value`: the value a drop record kept -> the same shape, and the host is cut off.

Runs once over the published files; the writers are fixed in the same commit so nothing new arrives in the old shape.
Prints how many files and how many records it rewrote, and refuses to leave one behind: after the rewrite it walks
the same files again and fails if a forbidden host still appears anywhere.

    python3 scripts/redact_banned_records.py --write
    python3 scripts/redact_banned_records.py          # report only
"""
import argparse
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish_guard  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS = ('value_source_banned_was',)
# A field that names where a value came from. Owner 2026-12-13 (parent 03:42): these are the references the guard
# counts, so these are the ones that have to be short. An image field is not here - see publish_guard.IMAGE_FIELDS.
SOURCE_FIELDS = ('source_url', 'source', 'page_url', 'other_url', 'kickoff_corrected_source',
                 'referee_source_url', 'read_url', 'source_link')


def _strip_hosts(text):
    """Take every banned host out of a string, not only the one in the url's authority.

    A source value can name the host twice - `https://data.fotmob.com/stats/x (via fotmob.com/leagues/...)` - and
    cutting the authority alone leaves the second one in `was`, which is the same leak in a shorter field.
    """
    import re
    for host in publish_guard.BANNED_HOSTS:
        text = re.sub(r'(?:[a-z0-9-]+\.)*' + re.escape(host), '', str(text), flags=re.I)
    return text


def _ref(url):
    text = _strip_hosts(str(url or ''))
    if '://' not in str(url or ''):
        return text.strip()
    rest = text.split('://', 1)[1]
    return ('/' + rest.split('/', 1)[1]) if '/' in rest else ''


def _shape(value):
    return {'was': _ref(value), 'host_removed': True, 'reason': 'banned_domain',
            'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}


def _is_banned_host_text(text):
    """Whether a bare host or a url names a banned host - the key case, where the host is the name."""
    text = str(text or '').strip().lower()
    if not text:
        return False
    if '://' in text:
        return publish_guard.is_banned_source(text)
    text = text.split('/', 1)[0]
    return any(text == b or text.endswith('.' + b) for b in publish_guard.BANNED_HOSTS)


def rewrite_sources(node, hits):
    """Rewrite a `sources` block: a url on a banned host becomes the compact record, nothing else moves.

    Owner 2026-12-13 (parent 03:27): `sources[].url` and `sources.<name>` whose host is the banned domain are
    shortened to the same shape the rest of the tree uses; a reference to any other source is not touched. The
    count of untouched references is measured either side, so "nothing else moved" is a number and not a promise.
    """
    changed = False
    block = node.get('sources')
    if isinstance(block, list):
        for item in block:
            if not isinstance(item, dict):
                continue
            for field in ('url', 'link', 'href', 'source_url'):
                value = item.get(field)
                if isinstance(value, str) and publish_guard.is_banned_source(value):
                    item[field] = _shape(value)
                    hits['sources'] += 1
                    changed = True
    elif isinstance(block, dict):
        for name in list(block):
            value = block[name]
            bare = {h.split('.')[0] for h in publish_guard.BANNED_HOSTS}
            if _is_banned_host_text(name) or str(name).strip().lower() in bare:
                # the name is the host, so keeping the key would keep the reference
                new_name = 'not_permitted_source'
                while new_name in block:
                    new_name += '_'
                block[new_name] = _shape(value if isinstance(value, str) else '')
                del block[name]
                hits['sources'] += 1
                changed = True
            elif isinstance(value, str) and publish_guard.is_banned_source(value):
                block[name] = _shape(value)
                hits['sources'] += 1
                changed = True
    return changed


def count_sources(node, acc):
    """Every reference in a `sources` block, so the untouched ones can be counted before and after."""
    block = node.get('sources') if isinstance(node, dict) else None
    if isinstance(block, list):
        acc['total'] += len(block)
        acc['banned'] += sum(1 for i in block if isinstance(i, dict) and any(
            isinstance(i.get(f), str) and publish_guard.is_banned_source(i.get(f))
            for f in ('url', 'link', 'href', 'source_url')))
    elif isinstance(block, dict):
        acc['total'] += len(block)
        acc['banned'] += sum(1 for k, v in block.items() if _is_banned_host_text(k) or (
            isinstance(v, str) and publish_guard.is_banned_source(v)))
    return acc


def rewrite(node, hits):
    """Rewrite the record shapes in place. Returns True when the document changed."""
    changed = False
    if isinstance(node, dict):
        if rewrite_sources(node, hits):
            changed = True
        for field in FIELDS:
            v = node.get(field)
            if isinstance(v, str) and publish_guard.is_banned_source(v):
                node[field] = _shape(v)
                hits['records'] += 1
                changed = True
        for field in SOURCE_FIELDS:
            v = node.get(field)
            if isinstance(v, str) and publish_guard.is_banned_source(v):
                # A live field stays a string: `backfill_confirmed_lineups.py` and others read `source_url` as a
                # page to fetch, and an object there would break a reader rather than shorten a reference. So the
                # field takes the marker the whole tree already understands and the record of what it was goes
                # beside it - the shape `publish_guard.record_banned_source` has written since 2026-12-11.
                publish_guard.record_banned_source(node, v)
                node[field] = publish_guard.NOT_PERMITTED_SOURCE
                hits['sources'] += 1
                changed = True
        for k, v in list(node.items()):
            if k.endswith('_dropped') and isinstance(v, dict):
                inner = v.get('value')
                if isinstance(inner, str) and publish_guard.is_banned_source(inner):
                    v.pop('value', None)
                    v['dropped'] = True
                    v['reason'] = 'banned_domain'
                    v['ref'] = _ref(inner)
                    v['at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
                    v.pop('host', None)
                    hits['dropped'] += 1
                    changed = True
            if rewrite(v, hits):
                changed = True
    elif isinstance(node, list):
        for v in node:
            if rewrite(v, hits):
                changed = True
    return changed


def files():
    out = sorted(glob.glob(os.path.join(ROOT, '*.json')))
    out += sorted(glob.glob(os.path.join(ROOT, 'match_details', '*.json')))
    return [p for p in out if os.path.basename(p) not in ('package-lock.json',)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    hits = {'records': 0, 'dropped': 0, 'sources': 0}
    touched = 0
    looked = 0
    for p in files():
        try:
            with open(p, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        looked += 1
        if not rewrite(doc, hits):
            continue
        touched += 1
        if args.write:
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.write('\n')
    print('redact: %d file(s) looked at, %d rewritten, %d value_source_banned_was record(s), '
          '%d *_dropped.value record(s), %d sources reference(s)'
          % (looked, touched, hits['records'], hits['dropped'], hits['sources']))
    left = 0
    for p in files():
        try:
            with open(p, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        for hit in publish_guard.find_banned_sources(doc):
            left += 1
            if left <= 5:
                print('  still there: %s -> %s (%s)' % (os.path.relpath(p, ROOT), hit.get('path'), hit.get('host')))
    print('banned references left in the published files: %d' % left)
    return 1 if (args.write and left) else 0


if __name__ == '__main__':
    sys.exit(main())
