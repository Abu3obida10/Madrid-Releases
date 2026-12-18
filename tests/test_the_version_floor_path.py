"""The versionCode floor is read from a path that exists.

Owner 2026-12-18 (parent 05:34 EET): step 6 of build-fast.yml read `ci/.ci/version-floor.txt` while the file - and
the comment directly above the step - name `.ci/version-floor.txt`. Nothing ever wrote the path the code read, so
`floor=0` on every run since the floor was written, and the floor never raised a number: run 705 published a 695 apk
beside the 695 that had already been delivered, and run 704 had done the same. A guard that reads a path nothing
writes is not a guard, so this test takes the path out of the step's own text and fails when it is not there.
"""
import io
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'build-fast.yml')


def _step_text():
    return io.open(WORKFLOW, encoding='utf-8').read()


def _checkout_path():
    """Where the workflow puts this repository: `actions/checkout` with `path: ci` checks it out under ci/.

    Owner 2026-12-18 (parent 06:45 EET): the floor was read from `ci/.ci/version-floor.txt` and that path was right -
    step 2 checks this repository out at `path: ci`, so the run's working directory holds it under ci/, not at the
    root. Moving the read to `.ci/version-floor.txt` found nothing and left the floor at 0, which is why 706
    published a 695 apk beside the delivered 695. The path the step reads is relative to the job's workspace, so it
    must start with the checkout path; this reads that path from the workflow instead of trusting a comment.
    """
    text = _step_text()
    m = re.search(r"uses: actions/checkout@v4\s*\n\s*with:\s*\n\s*path:\s*(\S+)", text)
    assert m, 'the first checkout no longer names a path - update this test with it'
    return m.group(1).strip()


def test_the_floor_path_sits_under_the_checkout_path():
    text = _step_text()
    m = re.search(r"floor=\$\(tr -dc '0-9' < ([^\s)]+)", text)
    assert m, 'the versionCode step no longer reads a floor file - update this test with it'
    prefix = _checkout_path().rstrip('/') + '/'
    assert m.group(1).startswith(prefix), (
        'step 6 reads %s but this repository is checked out under %s/' % (m.group(1), prefix.rstrip('/')))


def test_the_floor_path_the_step_reads_exists_and_holds_a_number():
    text = _step_text()
    m = re.search(r"floor=\$\(tr -dc '0-9' < ([^\s)]+)", text)
    assert m, 'the versionCode step no longer reads a floor file - update this test with it'
    path = m.group(1)
    full = os.path.join(ROOT, path)
    assert os.path.exists(full), 'step 6 reads %s and no such file exists in this tree' % path
    digits = ''.join(c for c in io.open(full, encoding='utf-8').read() if c.isdigit())
    assert digits, '%s holds no number, so the floor would be 0' % path


def test_the_floor_is_at_least_the_number_that_was_already_delivered():
    text = _step_text()
    m = re.search(r"floor=\$\(tr -dc '0-9' < ([^\s)]+)", text)
    assert m
    digits = ''.join(c for c in io.open(os.path.join(ROOT, m.group(1)), encoding='utf-8').read() if c.isdigit())
    assert int(digits) >= 696, 'the floor is %s and 695 is already delivered' % digits
