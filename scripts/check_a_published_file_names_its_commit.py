#!/usr/bin/env python3
"""A file that reaches main must name the commit that built it.

Owner 2026-12-18 (parent 12:13 Cairo): «built_from_sha_state: unpublished_local على ملف بيوصل main = أحمر. الملف
اللي بيوصل main لازم يكون جاي من كوميت، وإلا مفيش تتبّع.»

`feed_stamp.code_sha_and_state` already tells the truth in four cases. This is the gate that makes the fourth case
(`unpublished_local`) a refusal rather than a note: a reader who cannot look up the commit has no way to know what code
produced the bytes they are reading. Measured the same minute on origin/main: match_center.json carries
built_from_sha null + unpublished_local, while match_channels.json and match_scorers.json carry a real sha and
on_a_remote_branch.

A file with no `built_from_sha_state` at all is not judged here (that is the separate question of a file that predates
the field); a file that carries `unpublished_local` is refused by name.
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAD = 'unpublished_local'


def files_at_head(root, base=None):
    """The root JSON files this push changes, or the whole tree when there is no base to compare with.

    Owner 2026-12-18 (parent 12:14 Cairo): judging the whole tree would block every lane until the centre rebuilt, and
    the centre is the one file the screen reads. A push is answerable for the files it changes.
    """
    if base:
        done = subprocess.run(['git', '-C', root, 'diff', '--name-only', base, '--'], capture_output=True, text=True)
        if done.returncode == 0:
            names = [n for n in done.stdout.split() if n.endswith('.json') and '/' not in n]
            return names, None
    done = subprocess.run(['git', '-C', root, 'ls-tree', '--name-only', 'HEAD'], capture_output=True, text=True)
    if done.returncode != 0:
        return None, done.stderr.strip() or 'git ls-tree failed'
    return [n for n in done.stdout.split() if n.endswith('.json') and '/' not in n], None


def doc_at_head(root, name):
    done = subprocess.run(['git', '-C', root, 'show', 'HEAD:%s' % name], capture_output=True, text=True)
    if done.returncode != 0:
        return None
    try:
        doc = json.loads(done.stdout)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def state_of(root, name):
    doc = doc_at_head(root, name)
    return None if doc is None else doc.get('built_from_sha_state')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--base', default=None, help='only the files this push changes, compared with this ref')
    a = ap.parse_args(argv)
    names, err = files_at_head(a.root, a.base)
    if names is None:
        print('::error::published provenance: cannot list the tree (%s) - not measured this run' % err)
        return 3
    bad, judged, nameless = [], 0, []
    for name in names:
        doc = doc_at_head(a.root, name)
        if doc is None:
            continue
        # Owner 2026-12-19 (parent 21:00 EET): "الحارس يرفض أي ملف منشور من غير built_from_sha." Measured that
        # evening: 47 of the 54 served files carried no build commit at all, so a served file that is old code looks
        # exactly like one that is new. A file with no writer named is not published, it is unknown.
        if not doc.get('built_from_sha'):
            nameless.append(name)
            continue
        state = doc.get('built_from_sha_state')
        if state is None:
            continue
        judged += 1
        if state == BAD:
            bad.append(name)
    if nameless:
        print('::error::published provenance: %d published file(s) at HEAD name no commit that built them (no '
              'built_from_sha), so a served copy of one cannot be told from the code that wrote it: %s'
              % (len(nameless), ', '.join(sorted(nameless))))
    if bad:
        print('::error::published provenance: %d file(s) at HEAD carry built_from_sha_state %r, so nothing ties them to '
              'a commit: %s' % (len(bad), BAD, ', '.join(sorted(bad))))
    if bad or nameless:
        return 1
    print('published provenance: %d file(s) carry a built_from_sha and a state, none of them %r' % (judged, BAD))
    return 0


if __name__ == '__main__':
    sys.exit(main())
