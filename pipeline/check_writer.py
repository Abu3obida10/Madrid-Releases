"""Who wrote kickoff_map.json since a given moment?

Run this after the Action goes live. The rule is one file, one writer: from activation on, every commit
that touches kickoff_map.json must be the Action's, with committer github-actions[bot]. Anything else is
the old loop still running, and it will overwrite the Action's build with whatever stale copy it holds.

    python3 check_writer.py 2026-12-06T01:30:00Z

Exit 0 = only the Action has written since then. Exit 1 = someone else has, and the loop must be stopped
before the next build lands.
"""
import json
import subprocess
import sys

REPO = 'Abu3obida10/Madrid-Releases'
BOT = 'github-actions[bot]'


def commits(path, limit=100):
    u = 'https://api.github.com/repos/%s/commits?path=%s&per_page=%d' % (REPO, path, limit)
    r = subprocess.run(['curl', '-sS', '-H', 'Accept: application/vnd.github+json', u],
                       capture_output=True, text=True)
    return json.loads(r.stdout or '[]')


def main():
    since = sys.argv[1] if len(sys.argv) > 1 else None
    if not since:
        print('usage: check_writer.py <ISO time, e.g. 2026-12-06T01:30:00Z>')
        return 2
    bad = []
    for c in commits('kickoff_map.json'):
        t = c['commit']['committer']['date']
        if t < since:
            continue
        who = c['commit']['committer']['name']
        if who != BOT:
            bad.append((c['sha'][:8], t, who, c['commit']['message'].split('\n')[0][:80]))
    if bad:
        print('NOT the Action, since %s:' % since)
        for b in bad:
            print('  %s %s %s | %s' % b)
        print('\nthe loop is still writing kickoff_map.json - stop it before the next build')
        return 1
    print('only %s has written kickoff_map.json since %s' % (BOT, since))
    return 0


if __name__ == '__main__':
    sys.exit(main())
