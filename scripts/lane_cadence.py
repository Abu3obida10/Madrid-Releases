#!/usr/bin/env python3
"""One place for how often a lane runs, and the limit a file it writes may reach.

Owner 2026-12-16 (parent 12:43 Cairo): «الحد بيتحسب من كادنس اللينة، مش يتكتب لكل ملف». The same file had
two different limits in two places - `assert_content_age.DEFAULT_MANIFEST` allowed `match_channels.json` 6
hours while `channels_age_guard.MAX_HOURS` allowed it 3, and the lane that writes it runs every 30 minutes.
Six hours is twelve missed cycles reported as fresh, which is a guard that says "fine" while the lane is
asleep; and two numbers for one file is the same defect as three periods for one decision.

    cadence_min(lane)      how often the lane runs, in minutes
    limit_h(lane, cycles)  the age a file it writes may reach before a reader calls it stale

Two cycles is the default: one missed cycle is a lost push or a slow runner, two is a lane that has stopped.
"""
CADENCE_MIN = {
    # the file each of these writes, and the file that reads it, are named at the call sites
    'refresh-channels-30': 30,          # match_channels.json, pipeline/channels_freq_feed.json
    'refresh-channels-frequencies': 60,  # channels_frequencies.json
}

CYCLES = 2


def cadence_min(lane):
    """How often this lane runs, in minutes. A lane nobody wrote down raises rather than guessing."""
    if lane not in CADENCE_MIN:
        raise KeyError('no cadence recorded for lane %r' % (lane,))
    return CADENCE_MIN[lane]


def limit_h(lane, cycles=CYCLES):
    """The age, in hours, a file this lane writes may reach before it is stale: `cycles` runs of it."""
    return round(cadence_min(lane) * cycles / 60.0, 2)
