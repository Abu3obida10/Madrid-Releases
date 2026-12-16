"""The mirror reads one document from one source.

Parent 2026-12-16 13:57 (Cairo): the retry in live-lane-mirror.yml read the repo copy of live_ticks.json on
raw.githubusercontent while the first attempt read the served lane on the worker. The same document was read
from two places, and the second was three and a half hours older: the repo copy still carried the 08:21 read
at 12:0x, so the two 10:00 fixtures it never named were absent from read_keys, the scope filter dropped them
as outside the window, and the content guard refused the commit with missing_rows 2 while both rows existed
in origin/main and in the served copy.

A document read from a fallback that can be older than the primary is not a fallback, it is a second source.
This test keeps the lane read on one source: the script's own default, which is the served worker lane.
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'live-lane-mirror.yml')
SCRIPT = os.path.join(ROOT, 'scripts', 'live_from_lane.py')


def read(p):
    with io.open(p, encoding='utf-8') as fh:
        return fh.read()


def test_the_workflow_never_points_the_lane_read_at_another_host():
    wf = read(WORKFLOW)
    lane_urls = re.findall(r'https?://[^\s"\']*live_ticks\.json', wf)
    assert lane_urls == [], (
        'the mirror workflow names a second URL for live_ticks.json: %r. The lane is read from the script '
        'default so the first attempt and any retry read the same document.' % lane_urls)


def test_the_workflow_passes_no_url_override_to_the_lane_script():
    wf = read(WORKFLOW)
    bad = re.findall(r'live_from_lane\.py[^\n]*--url', wf)
    assert bad == [], (
        'live_from_lane.py is called with a --url override: %r. A retry that reads a different document than '
        'the first attempt deletes rows the other source did not name.' % bad)


def test_the_script_default_is_the_served_lane():
    s = read(SCRIPT)
    m = re.search(r'^DEFAULT_URL\s*=\s*[\'"]([^\'"]+)[\'"]', s, re.M)
    assert m, 'DEFAULT_URL is gone from live_from_lane.py'
    url = m.group(1)
    assert 'workers.dev' in url, (
        'DEFAULT_URL is %r, not the served worker lane. raw.githubusercontent serves the repo copy, which is '
        'only as fresh as the last successful mirror run and cannot stand in for the lane.' % url)
    assert 'raw.githubusercontent.com' not in url


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
