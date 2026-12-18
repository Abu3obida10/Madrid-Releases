#!/usr/bin/env python3
"""One lane publishes `match_center.json`. The set of lanes that stage it is a ratchet: it may shrink, never grow.

Owner 2026-12-18 (parent 08:27 EET). Two lanes committed the centre: `refresh-centre.yml` rebuilds the whole file,
and `refresh-commentators.yml` merged `commentator_ar` into it. Measured on origin/main, the five commits before
03:56Z that touch `match_center.json` are all `live: commentator_ar refresh` (04:23, 05:00, 05:24, 06:01, 06:19).
So every rebase of a centre commit landed on a tip where the same line had changed:

    CONFLICT (content): Merge conflict in match_center.json   (run 50236145431, 06:04 and 06:20)

five attempts, and the centre stayed at 03:49:13Z. The owner's rule: a guard on the single writer, with the baseline
counted and the counter not allowed to grow - without it, a third writer shows up inside a week.

It did, the same minute this test was written: `kickoff-reread.yml` staged `match_center.json` and `match_stats.json`
for a corrected kickoff. It came out the same hour - the worker records each move in `data/kickoff_reread_worker.json`
and `build_match_center.py` replays it - so the baseline is the centre lane alone, and it only shrinks from here.
`match_stats.json` is still this lane's to publish and is not what this ratchet measures.

A lane that only READS the file, or restores it from HEAD, stages nothing and is not counted: the check reads `git
add` lines with comments stripped, and joins the shell line continuations so a path on a wrapped line is seen.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
OWNER = 'refresh-centre.yml'

# 2026-12-18 08:27Z, measured on origin/main: every workflow whose `git add` names match_center.json.
# Removing a lane from this set is progress; adding one is the defect this test exists for.
BASELINE = {'refresh-centre.yml'}


def _staging_workflows():
    """workflow name -> the `git add` lines (continuations joined) that name match_center.json."""
    out = {}
    for name in sorted(os.listdir(WORKFLOWS)):
        if not name.endswith('.yml'):
            continue
        with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as fh:
            raw = fh.read().splitlines()
        lines, buf = [], ''
        for ln in raw:
            if ln.strip().startswith('#'):
                continue
            if ln.rstrip().endswith('\\'):
                buf += ln.rstrip()[:-1] + ' '
                continue
            lines.append(buf + ln)
            buf = ''
        if buf:
            lines.append(buf)
        adds = [ln.strip() for ln in lines if re.search(r'\bgit add\b', ln) and 'match_center.json' in ln]
        if adds:
            out[name] = adds
    return out


class OneLanePublishesTheCentre(unittest.TestCase):
    def test_no_new_workflow_stages_the_centre(self):
        staging = _staging_workflows()
        new = sorted(set(staging) - BASELINE)
        self.assertEqual(new, [], 'a new lane stages match_center.json: %r' % ({n: staging[n] for n in new},))

    def test_the_centre_lane_still_stages_it(self):
        self.assertIn(OWNER, _staging_workflows())

    def test_the_commentator_lane_stages_its_fill_and_not_the_centre(self):
        staging = _staging_workflows()
        self.assertNotIn('refresh-commentators.yml', staging,
                         'the commentator lane still stages the centre: %r' % (staging.get('refresh-commentators.yml'),))
        path = os.path.join(WORKFLOWS, 'refresh-commentators.yml')
        with open(path, encoding='utf-8') as fh:
            body = '\n'.join(ln for ln in fh.read().splitlines() if not ln.strip().startswith('#'))
        self.assertIn('pipeline/commentator_fill.json', body,
                      'the fill is what carries the name to the centre now')

    def test_the_debt_is_named(self):
        # not an assertion about the world: this prints what is left so the next reader does not have to measure it.
        left = sorted(set(_staging_workflows()) - {OWNER})
        print('lanes that still stage match_center.json besides %s: %s' % (OWNER, left or 'none'))


if __name__ == '__main__':
    unittest.main()
