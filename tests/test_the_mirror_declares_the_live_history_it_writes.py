"""The mirror declares the live history it writes, so the day's check file survives the commit.

Owner 2026-12-16 14:16Z, measured on run 49817323645: the restore put back live_history/check-2026-12-16.json, so the
daily score check's own state file never reached main. The once-a-day gate reads that file from the checkout, so every
15-minute cycle would have asked 365 for 13 days again, and the freshness guard could never see a file from an earlier
run. A lane that writes a directory and does not declare it loses it silently, with a ::warning:: nobody reads.
"""
import os
import re
import sys


def test_the_mirror_declares_the_live_history_it_writes():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, '.github', 'workflows', 'live-lane-mirror.yml'), encoding='utf8').read()
    m = re.search(r'restore_what_this_lane_does_not_build\.py[^\n]*', text)
    assert m, 'live-lane-mirror.yml no longer calls the restore script'
    line = m.group(0)
    for own in ('--own live_history', '--own match_live.json', '--own live_ticks.json'):
        assert own in line, 'live-lane-mirror.yml does not declare %r, so that path is put back and lost' % own


if __name__ == '__main__':
    test_the_mirror_declares_the_live_history_it_writes()
    print('ok  test_the_mirror_declares_the_live_history_it_writes')
    sys.exit(0)
