# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Which root files the worker can only serve through its dynamic GitHub listing.

Owner 2026-12-09 (parent): the worker's allowlist answers a root file in three ways - a static set baked into the
payload, the nested trees (match_details/, lineups/, player_stats/), and a dynamic listing of the repo root fetched
from api.github.com. That last call is limited to 60 requests an hour per IP and Cloudflare shares the IP, so it
fails; when it fails before the first success the set is empty and every root file outside the static set answers
`unknown_file`, with nothing in the response saying why. This prints that set of files by name, so the exposure is a
number and a list rather than a sentence in a chat.

The parse reads the deployed payload, not a copy of the list kept here: a hand-kept list is the same defect as a
record that is inherited instead of rebuilt.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
STATIC_START = 'const __LV_FILES = new Set(['


def static_allowlist(payload_text):
    i = payload_text.find(STATIC_START)
    if i < 0:
        return set()
    j = payload_text.find('])', i)
    if j < 0:
        return set()
    return set(re.findall(r'"([^"]+\.json)"', payload_text[i + len(STATIC_START):j]))


def nested_trees(payload_text):
    """The directories the allowlist answers without the dynamic call, read from the path regex itself."""
    trees = set()
    i = payload_text.find('__LV_NESTED_TREES')
    if i >= 0:
        j = payload_text.find(']', i)
        trees |= set(re.findall(r'"([A-Za-z0-9_-]+)"', payload_text[i:j]))
    i = payload_text.find('__LV_DIR_PATH')
    if i >= 0:
        j = payload_text.find('/;', i)
        alt = re.search(r'/\^\(([^)]*)\)', payload_text[i:j])
        if alt:
            trees |= set(alt.group(1).split('|'))
    return sorted(t for t in trees if t)


def root_json_files(root):
    return sorted(f for f in os.listdir(root) if f.endswith('.json') and os.path.isfile(os.path.join(root, f)))


def gap(root=ROOT, payload=PAYLOAD):
    with open(payload, encoding='utf-8', errors='ignore') as f:
        text = f.read()
    static = static_allowlist(text)
    roots = root_json_files(root)
    return {
        'static_allowlist': sorted(static),
        'root_json_files': len(roots),
        'dynamic_only': [f for f in roots if f not in static],
        'nested_trees': sorted(nested_trees(text)),
    }


def main(argv=None):
    as_json = '--json' in (argv if argv is not None else sys.argv[1:])
    out = gap()
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    print('static allowlist: %d files | root .json files: %d | only reachable through the dynamic listing: %d'
          % (len(out['static_allowlist']), out['root_json_files'], len(out['dynamic_only'])))
    print('nested trees answered without the dynamic call: %s' % (', '.join(out['nested_trees']) or 'none'))
    for name in out['dynamic_only']:
        print('  ' + name)
    return 0


if __name__ == '__main__':
    sys.exit(main())
