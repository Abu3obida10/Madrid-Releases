#!/usr/bin/env python3
"""Fail when the repo carries a data file the worker does not serve.

Why this exists (parent 2026-12-06 05:37Z): crests_by_id.json was committed to main and stayed
invisible to the app - /v1/file answered 404 and /v1/files reported it as repo_missing - for as long
as nobody looked. The worker keeps its own list of servable files, so a new file is served only when
that list is updated; nothing failed when it was not.

Owner 2026-12-08 (parent 16:07 EET): "البوابة اللي بتوقف شغل سليم أخطر من العيب اللي بتمسكه." From
11:34Z this guard failed every refresh-stats and refresh-team-numbers run because the worker answered
429 with "error code: 1027" (Cloudflare's daily quota), and the build, the commit and every step after
it were skipped. Two verdicts, and they are not the same verdict:

  manifest_mismatch   a repo data file the worker does not serve. This fails the step. It is the thing
                      this guard exists to catch.
  worker_unreachable  the worker would not answer at all (429 / 1027 / 5xx / no answer / a body that is
                      not its list). Nothing was compared, so nothing is claimed - and that is exit
                      UNMEASURED (2), not a pass. Owner 2026-12-16 13:14 Cairo reversed the 2026-12-08
                      reading: a guard that cannot look must not print a green line, because the green
                      line is what let four defects through today. The exit code is
                      guard_verdict.UNMEASURED, the state guard_verdict.py already defines and
                      check_served_matches_committed.py:604 already returns.

The repo side is read from the checkout this guard runs in, which is the tree about to be committed and
is exactly what manifest.json is written from at commit time. No call, no rate limit, and no lag. The
committed manifest.json is the fallback for a caller outside a checkout, and the API the last resort.

usage: file_manifest_guard.py [--base URL] [--repo OWNER/NAME] [--ref main] [--repo-dir DIR]
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
import guard_verdict  # the one three-state answer: OK 0, FAILED 1, UNMEASURED 2
from archived_files import ARCHIVED, split as split_archived, state as archived_state  # files kept with no writer that runs

DEFAULT_BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
DEFAULT_REPO = 'Abu3obida10/Madrid-Releases'

VERDICT_MISMATCH = 'manifest_mismatch'
VERDICT_UNREACHABLE = 'worker_unreachable'
VERDICT_MANIFEST = 'manifest_incomplete'
VERDICT_OK = 'ok'


def get(url):
    # api.github.com allows 60 requests an hour without a credential and the runner's addresses are shared, so an
    # unauthenticated listing fails with 403 rate limit and takes the whole cycle with it (refresh-stats, 2026-12-07
    # 06:35Z, on a commit that changed nothing this guard checks). The workflow passes GITHUB_TOKEN in; when it is
    # absent the call is still made, unauthenticated, exactly as before.
    headers = {'User-Agent': 'MadridTV-personal-app'}
    tok = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if tok:
        headers['Authorization'] = 'Bearer ' + tok
    req = urllib.request.Request(quote_url(url), headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def read_served(base):
    """(the worker's list, None) or (None, why it could not be read).

    Every way of not getting the list is one answer: no list, no verdict. The response is carried into the
    message so the next reader sees 429 and "error code: 1027" instead of a build that failed for no visible
    reason. Nothing here decides that a file is missing - only a list the worker actually returned can.
    """
    try:
        return get(base + '/v1/files'), None
    except urllib.error.HTTPError as e:
        body = ''
        try:
            body = e.read().decode('utf-8', 'replace').strip()[:300]
        except Exception:                  # noqa: BLE001 - the code is the fact; the body is a bonus
            body = ''
        return None, 'the worker answered HTTP %d%s' % (e.code, (': ' + body) if body else '')
    except Exception as e:                 # noqa: BLE001 - a timeout, a refused connection, a body that is not JSON
        return None, 'the worker did not answer: %s' % e


def repo_file_list(repo, ref, repo_dir):
    """(the repo's root *.json names, where they came from) or (None, why they could not be read).

    The checkout first: this guard runs inside the tree that is about to be committed, and manifest.json is
    written from `ls -1 *.json` in that same tree at commit time, so the checkout is the same list one step
    earlier and costs no call. A directory without .git is not a checkout, and then the committed manifest is
    the repo side - and a manifest that answers 200 with something that is not a list of names is a failure,
    not an empty repo: comparing against zero files passes everything.
    """
    if os.path.isdir(os.path.join(repo_dir, '.git')):
        try:
            names = sorted(n for n in os.listdir(repo_dir)
                           if n.endswith('.json') and n != 'manifest.json'
                           and os.path.isfile(os.path.join(repo_dir, n)))
        except OSError as e:
            return None, 'cannot read the checkout at %s: %s' % (repo_dir, e)
        return names, 'the checkout at %s (%d files)' % (repo_dir, len(names))
    try:
        arr = get('https://raw.githubusercontent.com/%s/%s/manifest.json' % (repo, ref))
    except Exception as e:                 # noqa: BLE001 - no manifest yet: the API is the last resort
        print('file_manifest_guard: no manifest.json (%s), asking the API' % e)
        try:
            arr = get('https://api.github.com/repos/%s/contents/?ref=%s' % (repo, ref))
            names = [x['name'] for x in arr
                     if isinstance(x, dict) and x.get('type') == 'file'
                     and str(x.get('name', '')).endswith('.json') and x['name'] != 'manifest.json']
        except Exception as e2:            # noqa: BLE001
            return None, 'cannot list the repo: %s' % e2
        return names, 'the API (%d files)' % len(names)
    if not (isinstance(arr, list) and arr and all(isinstance(n, str) for n in arr)):
        return None, ('manifest.json answered 200 with %s, which is not a list of file names'
                      % ('an empty list' if isinstance(arr, list) else 'a ' + type(arr).__name__))
    names = [n for n in arr if n.endswith('.json') and n != 'manifest.json']
    return names, 'manifest.json (%d files)' % len(names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=DEFAULT_BASE)
    ap.add_argument('--repo', default=DEFAULT_REPO)
    ap.add_argument('--ref', default='main')
    ap.add_argument('--repo-dir', default='.', help='the checkout to read the repo files from (default: .)')
    # Owner 2026-12-13 (parent): a guard that halts the whole lane over one file another lane writes is itself the
    # defect. With this flag the missing files are recorded on the run and the cycle carries on: the failure lands on
    # the file, not on match_stats.json standing still for fifty minutes behind it. Measured twice today
    # (06:55Z and 07:13Z) on competition_standings.refused.json, a file the standings lane writes and the worker does
    # not serve. Without the flag the verdict and the exit code are exactly what they were.
    ap.add_argument('--record-unserved', default=None,
                    help='write the files the worker does not serve to this path and exit 0, so the lane publishes '
                         'the rest')
    a = ap.parse_args()

    served, why = read_served(a.base)
    if served is None:
        print('file_manifest_guard: %s' % why)
        print('  verdict: %s - no repo file was compared with the worker\'s list.' % VERDICT_UNREACHABLE)
        return guard_verdict.could_not_read('file_manifest_guard', a.base + '/v1/files', str(why)[:200])

    repo_files, source = repo_file_list(a.repo, a.ref, a.repo_dir)
    if repo_files is None:
        print('file_manifest_guard: %s' % source)
        print('  verdict: %s - the repo side of the comparison could not be built, so no file was checked'
              % VERDICT_MANIFEST)
        return 1
    print('file_manifest_guard: repo list from %s' % source)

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
    archived_missing, live_missing = split_archived(missing)
    if archived_missing:
        # 2026-12-10: these carry no writer a workflow runs, and scripts/archived_files.py records each one with its
        # reason. A worker that stops serving one of them protects nothing by failing the lane, so they are named
        # here and the verdict is left to the files something actually writes.
        # 2026-12-12 (parent): a file unpublished by decision is not a failure. Each name goes out with the state
        # the record gives it, so a reader can tell `hidden` from `none` without opening the table.
        print('  NOTE not served, recorded (%d): %s'
              % (len(archived_missing),
                 ', '.join('%s [%s]' % (f, archived_state(f)) for f in archived_missing)))
    if live_missing:
        missing = live_missing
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
        print('  verdict: %s - a repo data file the worker does not serve' % VERDICT_MISMATCH)
        if a.record_unserved:
            record = {'at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
                      'skipped_missing_from_worker': list(missing),
                      'why': ('the worker does not serve these files; the lane records them here and publishes the '
                              'rest. A file a lane publishes and the worker does not serve is that lane and the '
                              'worker, not a reason to hold every other file in this cycle.'),
                      'worker_serves': len(registered), 'repo_files': len(repo_files)}
            with open(a.record_unserved, 'w', encoding='utf-8') as fh:
                json.dump(record, fh, ensure_ascii=False, indent=1)
            print('  recorded %d file(s) as skipped_missing_from_worker in %s; the cycle continues'
                  % (len(missing), a.record_unserved))
            print('  verdict: %s (recorded, not fatal)' % VERDICT_MISMATCH)
            return 0
        return 1
    if archived_missing:
        print('  OK: every repo data file a lane writes is served (%d repo files, the worker sees %s; %d archived)'
              % (len(repo_files), seen_txt, len(archived_missing)))
    else:
        print('  OK: every repo data file is served (%d repo files, the worker sees %s)' % (len(repo_files), seen_txt))
    print('  verdict: %s' % VERDICT_OK)
    return 0


if __name__ == '__main__':
    sys.exit(main())
