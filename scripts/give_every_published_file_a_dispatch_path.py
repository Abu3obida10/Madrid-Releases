#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Every file whose age has a ceiling gets a lane the worker can start when the cron does not.

Owner 2026-12-16 (parent 23:39 EET). `match_channels.json` sat 101 minutes old against a 60-minute ceiling and the
lane had not run since 20:43:54Z. The cause was not a failure: the cron in the workflow (`5,35 * * * *`) fired zero
times between 19:53Z and 23:39Z, and `match-channels-file` is **not in the worker's `DSP_PLAN`**, so the dispatch
machinery that starts the other eight lanes never asked for it. A lane whose only way to be started is a cron that
can silently stop is a lane that stops for good the day the cron does.

This patch adds the three lanes that publish a file with a ceiling in `__LANE_MAX_H` and had no dispatch path:

    match_channels.json          1 h   -> match-channels-file        3600 s
    news.json                    1 h   -> refresh-news-ticker        3600 s
    channels_frequencies.json    8 h   -> refresh-channels-frequencies 28800 s

The `every` is the file's own ceiling, so the worker asks for the lane when the file is about to go LATE and not
before - the same cooldown the other lanes already use, one dispatch per ceiling per lane.

    python3 scripts/give_every_published_file_a_dispatch_path.py --payload worker/madrid-live.deployed
"""

from __future__ import annotations

import argparse

MARK = "{wf:'match-channels-file'"

ANCHOR = ",{wf:'refresh-logo-column',every:21600}]"
REPLACEMENT = (",{wf:'refresh-logo-column',every:21600}"
               ",{wf:'match-channels-file',every:3600}"
               ",{wf:'refresh-news-ticker',every:3600}"
               ",{wf:'refresh-channels-frequencies',every:28800}]")


def apply(text: str) -> str:
    if MARK in text:
        return text
    if text.count(ANCHOR) != 1:
        raise SystemExit('the payload does not carry exactly one DSP_PLAN tail: %r' % ANCHOR)
    return text.replace(ANCHOR, REPLACEMENT, 1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--payload', required=True)
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    raw = open(a.payload, 'rb').read().decode('utf-8')
    out = apply(raw)
    if out.count('/*') != out.count('*/'):
        raise SystemExit('unbalanced comment markers: %d /* vs %d */' % (out.count('/*'), out.count('*/')))
    open(a.out or a.payload, 'wb').write(out.encode('utf-8'))
    print('plan lanes: %d' % out[out.index('const DSP_PLAN=['):out.index('const DSP_PLAN=[') + 900].count("{wf:'"))


if __name__ == '__main__':
    main()
