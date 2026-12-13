"""Remove the fields that recorded a host ban, from the rows that carry only the placeholder.

Owner 2026-12-13 (parent): `publish_guard.BANNED_HOSTS` is empty, so nothing is forbidden any more.
A row that reads `source_url: not_permitted_source` next to `value_source_banned_host: www.fotmob.com`
says "this field is banned", and that is not what happened: the URL was lost at the source. The
detail shards themselves carry the host and no page - 86 of them in one shard, not one URL - so
there is nothing to rebuild, and `publish_guard.restore_banned_source_urls` refuses to assemble
`https://www.fotmob.com/not_permitted_source` out of it on purpose.

What is left is a record of a rule that no longer exists. This module takes the three keys that
recorded the removal off a row whose `source_url` is the placeholder, and leaves the placeholder
where it is: "the value is missing" is true, "the host is forbidden" is not.

A row that already names a page is not touched. Its residue is a note about a removal that no
longer describes the field, and the URL is the value; the owner asked for those to stay.
"""

from __future__ import annotations

import json
import os
import sys

NOT_PERMITTED_SOURCE = 'not_permitted_source'
RESIDUE_KEYS = ('value_source_banned_host', 'value_source_banned_was', 'banned_domain')


class ResidueSurvived(RuntimeError):
    """A row reads the placeholder and still names the host the old policy removed."""


def _is_placeholder(node):
    return str(node.get('source_url') or '') == NOT_PERMITTED_SOURCE


def strip(doc):
    """Take the three residue keys off every row that carries the placeholder.

    Returns {'rows': rows changed, 'fields': fields removed, 'untouched': rows that name a page and
    were left alone, 'left': residue rows still standing (must be 0)}.
    """
    out = {'rows': 0, 'fields': 0, 'untouched': 0, 'left': 0}

    def walk(node):
        if isinstance(node, dict):
            present = [k for k in RESIDUE_KEYS if k in node]
            if present:
                if _is_placeholder(node):
                    for k in present:
                        node.pop(k, None)
                    out['rows'] += 1
                    out['fields'] += len(present)
                else:
                    out['untouched'] += 1
            for value in list(node.values()):
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    out['left'] = len(find_placeholder_with_host(doc))
    return out


def find_placeholder_with_host(doc):
    """Every row that reads the placeholder and still names a host, with the fields it names."""
    hits = []

    def walk(node, path=''):
        if isinstance(node, dict):
            if _is_placeholder(node):
                present = [k for k in RESIDUE_KEYS if k in node]
                if present:
                    hits.append({'path': path or '/', 'fields': present,
                                 'host': node.get('value_source_banned_host')})
            for key, value in node.items():
                walk(value, path + '/' + str(key))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, path + '[%d]' % index)

    walk(doc)
    return hits


def assert_no_placeholder_names_a_host(doc, path=None):
    """Refuse a document in which the placeholder still says which host it came from."""
    hits = find_placeholder_with_host(doc)
    if hits:
        raise ResidueSurvived(
            '%s: %d row(s) read %s and still name the host the old policy removed, first at %s (%s%s)'
            % (path or 'document', len(hits), NOT_PERMITTED_SOURCE, hits[0]['path'],
               ', '.join(hits[0]['fields']),
               (': ' + str(hits[0]['host'])) if hits[0].get('host') else ''))
    return hits


def _dumps_like(doc, original):
    """Serialise the way the file on disk is serialised, so a strip is the only change in the diff."""
    if original.startswith('{\n'):
        return json.dumps(doc, ensure_ascii=False, indent=1) + '\n'
    return json.dumps(doc, ensure_ascii=False, separators=(',', ':'))


def strip_file(path):
    """Strip one file in place. Returns the counts plus the byte sizes before and after."""
    with open(path, encoding='utf-8') as handle:
        original = handle.read()
    doc = json.loads(original)
    counts = strip(doc)
    if not counts['rows']:
        counts['before'] = counts['after'] = len(original.encode())
        return counts
    body = _dumps_like(doc, original)
    assert_no_placeholder_names_a_host(json.loads(body), path)
    tmp = path + '.strip.tmp'
    with open(tmp, 'w', encoding='utf-8') as handle:
        handle.write(body)
    os.replace(tmp, path)
    counts['before'] = len(original.encode())
    counts['after'] = len(body.encode())
    return counts


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    check = '--check' in argv
    paths = [a for a in argv if not a.startswith('--')]
    if not paths:
        print('usage: strip_banned_residue.py [--check] FILE [FILE ...]')
        return 2
    failed = 0
    for path in paths:
        if check:
            with open(path, encoding='utf-8') as handle:
                hits = find_placeholder_with_host(json.load(handle))
            print('%s: %d row(s) read %s and still name a host' % (path, len(hits), NOT_PERMITTED_SOURCE))
            failed += 1 if hits else 0
            continue
        counts = strip_file(path)
        print('%s: %d row(s) changed, %d field(s) removed, %d row(s) with a real URL left alone, '
              '%d residue row(s) left (%d -> %d bytes)'
              % (path, counts['rows'], counts['fields'], counts['untouched'], counts['left'],
                 counts['before'], counts['after']))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
