#!/usr/bin/env python3
"""Print the `removed:` lines a commit owes when a row leaves `failed` because it was read successfully.

Owner 2026-12-19 (parent 22:32 EET): "التلاتة يتشالوا من `failed` في نفس الكوميت، و`removed:` في الرسالة يقول: الصف عنده
`state: read_ok` بتاريخ كذا، فوجوده في `failed` غلط أصلًا."

`data/row_page_reads.json` carries a `failed` list, and a row that failed once and was read successfully later kept both
facts: `{"error": "HTTP Error 500", "read_at_utc": "2026-12-18T03:48:39Z", "state": "read_ok", "read_ok_at_utc":
"2026-12-18T19:14:19Z"}`. The next build drops it from `failed` - correctly - and `guard_content_not_lost` sees three
rows leaving a published file with no declaration and refuses the push. The guard is right: its contract is "say what
you are removing". This is the saying.

It prints nothing when no row left that way, so an ordinary build's commit message does not change.
"""
import json
import os
import subprocess
import sys

PATH = 'data/row_page_reads.json'


def rows_of(doc):
    """{key: row} for the `failed` list, keyed by the field that names the row."""
    out = {}
    for row in (doc or {}).get('failed') or []:
        if isinstance(row, dict):
            key = row.get('match_key') or row.get('key') or row.get('id')
            if key:
                out[key] = row
    return out


def at_rev(rev, path=PATH, root='.'):
    got = subprocess.run(['git', '-C', root, 'show', '%s:%s' % (rev, path)], capture_output=True, text=True)
    if got.returncode != 0 or not got.stdout.strip():
        return {}
    try:
        return json.loads(got.stdout)
    except ValueError:
        return {}


def lines(base_doc, local_doc, path=PATH):
    """The `removed:` lines for rows that left `failed` and whose base copy proves the read succeeded."""
    base, local = rows_of(base_doc), rows_of(local_doc)
    out = []
    for key in sorted(base):
        if key in local:
            continue
        row = base[key]
        if (row.get('state') or '') != 'read_ok' or not row.get('read_ok_at_utc'):
            continue
        out.append('removed: %s %s' % (path, key))
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    base = argv[argv.index('--base') + 1] if '--base' in argv else 'origin/main'
    root = argv[argv.index('--root') + 1] if '--root' in argv else '.'
    local_doc = {}
    try:
        with open(os.path.join(root, PATH), encoding='utf-8') as handle:
            local_doc = json.load(handle)
    except (OSError, ValueError):
        local_doc = {}
    out = lines(at_rev(base, PATH, root), local_doc)
    if out:
        print('the row left `failed` because it says read_ok - the guard is told each one by name:')
        for line in out:
            print(line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
