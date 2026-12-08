#!/usr/bin/env python3
"""Fail when the repo carries a data file the worker does not serve.

Why this exists (parent 2026-12-06 05:37Z): crests_by_id.json was committed to main and stayed
invisible to the app - /v1/file answered 404 and /v1/files reported it as repo_missing - for as long
as nobody looked. The worker keeps its own list of servable files, so a new file is served only when
that list is updated; nothing failed when it was not.

This asks the worker what it can serve and compares it with the repo. Exit 1 with the names, so the
cycle fails loudly instead of publishing silently.

usage: file_manifest_guard.py [--base URL] [--repo OWNER/NAME] [--ref main]
"""
import argparse
import json
import os
import sys
import urllib.request

DEFAULT_BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
DEFAULT_REPO = 'Abu3obida10/Madrid-Releases'


def get(url):
    # api.github.com allows 60 requests an hour without a credential and the runner's addresses are shared, so an
    # unauthenticated listing fails with 403 rate limit and takes the whole cycle with it (refresh-stats, 2026-12-07
    # 06:35Z, on a commit that changed nothing this guard checks). The workflow passes GITHUB_TOKEN in; when it is
    # absent the call is still made, unauthenticated, exactly as before.
    headers = {'User-Agent': 'MadridTV-personal-app'}
    tok = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if tok:
        headers['Authorization'] = 'Bearer ' + tok
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=DEFAULT_BASE)
    ap.add_argument('--repo', default=DEFAULT_REPO)
    ap.add_argument('--ref', default='main')
    a = ap.parse_args()
    try:
        served = get(a.base + '/v1/files')
    except Exception as e:
        print('file_manifest_guard: cannot read %s/v1/files: %s' % (a.base, e))
        return 2
    repo_files = None
    # Owner 2026-12-08 (parent): this guard asked api.github.com/contents for the repo's own file list, and that
    # call answers 403 on this runner's egress. The guard then reported the lane as failing while the build had
    # committed successfully - the instrument was the thing that was broken. refresh-stats writes manifest.json
    # into the repo on every run; raw.githubusercontent answers it as a plain read, no API, no rate limit. The API
    # stays as the fallback for the window before the first manifest lands.
    try:
        arr = get('https://raw.githubusercontent.com/%s/%s/manifest.json' % (a.repo, a.ref))
        # A manifest is a list of names. Anything else on that URL (a proxy error page, an API-shaped list) is
        # not a manifest, and treating it as one made the guard compare against zero files.
        if isinstance(arr, list) and arr and all(isinstance(n, str) for n in arr):
            repo_files = [n for n in arr if n.endswith('.json') and n != 'manifest.json']
            print('file_manifest_guard: repo list from manifest.json (%d files)' % len(repo_files))
    except Exception as e:
        print('file_manifest_guard: no manifest.json yet (%s), asking the API' % e)
    try:
        if repo_files is not None:
            raise StopIteration
        arr = get('https://api.github.com/repos/%s/contents/?ref=%s' % (a.repo, a.ref))
        # 2026-12-08 (parent): manifest.json is an index of the root files, not a data file the app reads.
        # The worker answers it from raw and does not list it in /v1/files, so demanding it here would
        # fail this step on every run.
        repo_files = [x['name'] for x in arr
                      if x.get('type') == 'file' and x['name'].endswith('.json') and x['name'] != 'manifest.json']
        print('file_manifest_guard: repo list from the API (%d files)' % len(repo_files))
    except StopIteration:
        pass
    except Exception as e:
        print('file_manifest_guard: cannot list the repo: %s' % e)
        return 2
    registered = set(f['file'] for f in served.get('files') or [])
    missing = sorted(f for f in repo_files if f not in registered)
    # 2026-12-08 (parent): the list this guard reads is the worker's own view of the repo, and it can be older
    # than the repo. At 04:41Z the worker named 81 of the 83 files and the guard failed a repo that was fine.
    # The worker reports how many repo files it sees (repo_file_count), so the two views can be compared and the
    # verdict labelled with which one it judged. A count with no age is what let that pass for a data defect.
    seen = served.get('repo_file_count')
    seen_txt = seen if isinstance(seen, int) else 'an unreported number'
    print('file_manifest_guard: repo files %d | served %d | not served %d | the worker sees %s repo files'
          % (len(repo_files), len(registered), len(missing), seen_txt))
    if isinstance(seen, int) and seen != len(repo_files):
        print('  NOTE: the worker\'s repo listing and the repo disagree (%s vs %d) - the verdict below may be'
              ' about the worker\'s older list, not about the repo' % (seen, len(repo_files)))
    if missing:
        # 2026-12-08 (parent): a count with no list cannot be checked, and this guard told the reader to "add to
        # __LV_FILES" two files that had been in it for hours - the worker's own list was stale, not the repo
        # (run 47988421290, cycle_decisions.json and ys_lineups.json, 04:41Z; both served again by 06:10Z with no
        # change to either). Printing what was compared is what makes the wrong side visible.
        print('  FAIL not served by the worker: %s' % ', '.join(missing))
        print('  the worker reports %d servable files: %s' % (len(registered), ', '.join(sorted(registered))))
        rm = set(served.get('repo_missing') or [])
        for f in missing:
            print('  %s: %s' % (f, 'the worker already lists it as repo_missing'
                                if f in rm else 'the worker does not name it at all'))
        return 1
    print('  OK: every repo data file is served (%d repo files, the worker sees %s)' % (len(repo_files), seen_txt))
    return 0


if __name__ == '__main__':
    sys.exit(main())
