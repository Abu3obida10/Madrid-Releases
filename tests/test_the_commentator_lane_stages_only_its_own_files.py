"""The commentator lane stages the files it builds, by name.

Owner 2026-12-16 (parent 23:07 EET). This lane staged the whole tree with `git add -A -- . ':(exclude)match_channels.json'`.
Every file another lane had just built rode into a commit built on an older base, and the rebase then conflicted on
`channel_merge_log.json`, `data/scope_dropped_channels.json`, `match_live.json` and `state.json` - runs 165, 166 and
167 all died in `Commit and push` with `refusing to push: rebasing this commit onto origin/main failed`.

The rule is the one `refresh-centre.yml` already follows: stage your own builders' output, put the rest back with
`restore_what_this_lane_does_not_build.py`, and let it fail the step if a foreign path is still staged.

`violations()` is the rule as code, so the old behaviour is a test result and not a memory: `test_the_old_line_fails`
runs the same check over the line this lane used to run.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github' / 'workflows' / 'refresh-commentators.yml'

LANE = 'refresh-commentators'

# What this lane's own builders write: commentator_job.py applies commentator_ar into the two served files, prep
# writes the url queue, the job writes the fill and backfill, make_state.py writes state.json.
# 2026-12-18 (parent 08:27 EET): `match_center.json` came out of this list. Two lanes committed the centre and
# every rebase of a centre commit conflicted on the same line (`CONFLICT (content): Merge conflict in
# match_center.json`, run 50236145431 at 06:04 and 06:20, five attempts, nothing published). One writer: the centre
# lane. The name this lane finds still reaches the card through `pipeline/commentator_fill.json`, which
# `scripts/build_match_center.py:3616` reads and stamps as `commentator_fill.json:announced`.
# 2026-12-18 (parent 09:13 EET): `match_live.json` came out of this list. The lane merged `commentator_ar` into it
# and committed a document it never rebuilt, so the file the app shows as live sat at 23:01:16Z for ten hours while
# `live_ticks.json` was minutes old. The live lane owns that file and applies the name from
# `pipeline/commentator_fill.json` in `live_from_lane.py` before its write.
OWN = (
    'state.json',
    'pipeline/commentator_fill.json',
    'pipeline/commentator_backfill.json',
    'pipeline/commentator_urls.json',
)


def logical_lines(text):
    """The shell lines as bash sees them: a trailing backslash joins the next line."""
    out, buf = [], ''
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.endswith('\\'):
            buf += line[:-1] + ' '
            continue
        out.append((buf + line).strip())
        buf = ''
    if buf.strip():
        out.append(buf.strip())
    return out


def violations(text):
    """Every way this workflow stages a path it does not build. Empty list means the rule holds."""
    found = []
    lines = logical_lines(text)
    for line in lines:
        if not re.search(r'\bgit\s+add\b', line):
            continue
        if re.search(r'\bgit\s+add\s+(-A|--all)\b', line) or re.search(r'\bgit\s+add\s+\.(\s|$)', line):
            found.append('stages the whole tree: %s' % line)
            continue
        rest = line.split('git add', 1)[1]
        rest = rest.replace('--', ' ', 1)
        for tok in rest.split():
            if tok.startswith(':'):
                found.append('stages a pathspec it does not own: %s' % line)
                continue
            if tok not in OWN:
                found.append('stages %s, which this lane does not build' % tok)
    restore = [l for l in lines if 'restore_what_this_lane_does_not_build.py' in l]
    if not restore:
        found.append('no restore step: a foreign path that gets staged is never put back')
    else:
        for line in restore:
            if '--lane %s' % LANE not in line:
                found.append('the restore step does not name this lane: %s' % line)
            for path in OWN:
                if '--own %s' % path not in line:
                    found.append('the restore step does not keep %s' % path)
    return found


def test_the_shipped_lane_stages_only_what_it_builds():
    assert violations(WORKFLOW.read_text(encoding='utf-8')) == []


def test_the_old_line_fails():
    """The behaviour this replaces, run through the same check: it is caught, and the message says why."""
    old = ("git checkout -- match_channels.json\n"
           "git add -A -- . ':(exclude)match_channels.json'\n")
    found = violations(old)
    assert found, 'the old line passed the check, so the check does not test anything'
    assert any('whole tree' in f for f in found)


def test_a_foreign_file_staged_by_name_fails():
    bad = ('git add -- match_center.json state.json channel_merge_log.json\n'
           'python3 scripts/restore_what_this_lane_does_not_build.py --lane %s %s\n'
           % (LANE, ' '.join('--own %s' % p for p in OWN)))
    found = violations(bad)
    assert any('channel_merge_log.json' in f for f in found)


def test_a_lane_that_forgets_the_restore_step_fails():
    found = violations('git add -- match_center.json\n')
    assert any('no restore step' in f for f in found)


def test_the_restore_step_names_every_file_the_lane_builds():
    found = violations('git add -- match_center.json\n'
                       'python3 scripts/restore_what_this_lane_does_not_build.py --lane %s --own match_center.json\n'
                       % LANE)
    assert any('does not keep state.json' in f for f in found)


def test_the_lane_runs_this_test():
    """A test nobody calls is not a test: the lane's unit-test step has to name this file."""
    text = WORKFLOW.read_text(encoding='utf-8')
    assert 'tests.test_the_commentator_lane_stages_only_its_own_files' in text
