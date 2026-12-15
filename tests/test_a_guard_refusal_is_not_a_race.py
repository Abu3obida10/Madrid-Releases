"""A refusal by the content guard is reported and stopped, not retried as if it were a lost race.

Run 49565053900 (job 152614880892, step 6) spent 387 s and six attempts re-applying the same 194-row build over a
196-row origin/main. The guard refused it every time - `content guard: REFUSED ... missing match_key=2026-12-15|12:20|
ys:1017726|ys:1017737` and `...|12:30|ys:582823|ys:150413` - and the loop called each refusal a race. The log ended
with `live lane could not push after 6 attempts:` and nothing after the colon, because the redirect lived inside
PUSH_CMD and the guard refuses before PUSH_CMD runs, so /tmp/push.out was never created.
"""

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'live-lane-mirror.yml')


def step() -> str:
    text = open(WORKFLOW, encoding='utf-8').read()
    return text.split('name: State, check, commit, push', 1)[1]


def test_the_whole_push_is_what_lands_in_the_file():
    body = step()
    assert "bash scripts/push.sh > /tmp/push.out 2>&1" in body, 'push.sh output must be captured, guard refusal included'
    assert "git push origin HEAD:main > /tmp/push.out" not in body, 'the redirect inside PUSH_CMD is what lost the reason'


def test_a_guard_refusal_stops_the_loop():
    body = step()
    guard = body.split("grep -qE 'content guard|refusing to push'", 1)
    assert len(guard) == 2, 'the loop must look for the guard refusal'
    after = guard[1].split('done', 1)[0]
    assert 'exit 1' in after, 'a guard refusal must end the step instead of burning the remaining attempts'


def test_a_missing_file_says_so_instead_of_printing_nothing():
    body = step()
    assert '/tmp/push.out was never written' in body, 'an empty reason must be named, not printed as an empty line'
