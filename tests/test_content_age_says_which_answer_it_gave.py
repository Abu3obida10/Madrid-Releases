"""The content-age guard's three answers: 0 fresh, 1 a verdict about the data, 3 it could not measure.

Owner 2026-12-19 (via parent): the lane read every non-zero as "an input file is older than its limit", so a
guard that could not read its own input accused the data. The guard now says which it is:

  (a) the state it exists for   a readable file whose stamp is past its limit -> 1
  (b) the state it must allow   a readable file inside its limit -> 0
  (c) its own failure           the published copy could not be read at all -> 3 and never 1: nothing was
                                measured, so the data is not accused.

The line is drawn at "was the document obtained at all". A file that is missing or unparseable is a write fault
(`tests/test_assert_content_age_record_stale.py` pins the missing one as a 1, and my first cut of this change
broke it - that test is why the rule is narrow). A wrong schema, a missing stamp, a future stamp and a broken
stamp pair were all read, and they are wrong. Those stay 1, and that is what keeps the guard from becoming the
thing it warns about.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, 'scripts', 'assert_content_age.py')


def run(*args):
    r = subprocess.run([sys.executable, GUARD] + list(args), capture_output=True, text=True, cwd=ROOT)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def doc(path, stamp, key='generated_at_utc'):
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({key: stamp, 'rows': []}, fh)
    return path


class TheThreeAnswers(unittest.TestCase):

    def tmp(self, name):
        return os.path.join(tempfile.mkdtemp(), name)

    # (b) the state it must allow
    def test_a_readable_file_inside_its_limit_is_zero(self):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        p = doc(self.tmp('fresh.json'), now)
        rc, out = run('--file', p, '--key', 'generated_at_utc', '--max-age-h', '6')
        self.assertEqual(0, rc, out)

    # (a) the state it exists for: a readable file past its limit is a verdict, not a measurement failure
    def test_a_readable_file_past_its_limit_is_one(self):
        p = doc(self.tmp('old.json'), '2020-01-01T00:00:00Z')
        rc, out = run('--file', p, '--key', 'generated_at_utc', '--max-age-h', '6')
        self.assertEqual(1, rc, 'a stale input must stay a refusal:\n' + out)
        self.assertIn('REFUSED', out)

    # the line: a file that is missing or unparseable is a write fault, and a write fault is still a refusal
    def test_a_file_that_is_not_there_is_a_write_fault_not_a_measurement_failure(self):
        rc, out = run('--file', self.tmp('nope.json'), '--key', 'generated_at_utc', '--max-age-h', '6')
        self.assertEqual(1, rc, 'a missing file must stay a refusal (a write fault), and it answered %d:\n%s'
                         % (rc, out))
        self.assertIn('REFUSED', out)

    def test_a_copy_that_is_not_json_is_a_write_fault(self):
        p = self.tmp('broken.json')
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write('{ not json')
        rc, out = run('--file', p, '--key', 'generated_at_utc', '--max-age-h', '6')
        self.assertEqual(1, rc, 'an unparseable file was read and is wrong, so it is a refusal, and it answered '
                         '%d:\n%s' % (rc, out))

    def test_a_published_copy_that_is_not_in_the_ref_is_not_measured(self):
        p = doc(self.tmp('whatever.json'), '2020-01-01T00:00:00Z')
        manifest = self.tmp('manifest.json')
        with open(manifest, 'w', encoding='utf-8') as fh:
            json.dump([{'file': 'this/path/is/not/in/the/ref-%d.json' % os.getpid(),
                        'key': 'generated_at_utc', 'max_age_h': 6, 'measured_from': 'origin/main'}], fh)
        rc, out = run('--manifest', manifest)
        self.assertEqual(3, rc, 'an unreadable published copy answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)

    # the line that keeps the guard honest: a file that was read and is wrong is still a refusal
    def test_a_readable_file_with_no_stamp_is_still_a_refusal(self):
        p = self.tmp('nostamp.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'rows': []}, fh)
        rc, out = run('--file', p, '--key', 'generated_at_utc', '--max-age-h', '6')
        self.assertEqual(1, rc, 'a readable file with no stamp must stay a refusal, not become unmeasured:\n' + out)

    def test_a_wrong_schema_is_still_a_refusal(self):
        p = self.tmp('schema.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'something-else/1', 'generated_at_utc': '2020-01-01T00:00:00Z'}, fh)
        rc, out = run('--file', p, '--key', 'generated_at_utc', '--max-age-h', '6', '--schema', 'wanted/2')
        self.assertEqual(1, rc, out)

    # a real defect outranks an unmeasured input: the lane must still stop when one file is wrong
    def test_a_verdict_outranks_an_unmeasured_file(self):
        manifest = self.tmp('both.json')
        old = doc(self.tmp('old2.json'), '2020-01-01T00:00:00Z')
        with open(manifest, 'w', encoding='utf-8') as fh:
            json.dump([{'file': old, 'key': 'generated_at_utc', 'max_age_h': 6},
                       {'file': self.tmp('nope2.json'), 'key': 'generated_at_utc', 'max_age_h': 6}], fh)
        rc, out = run('--manifest', manifest)
        self.assertEqual(1, rc, 'a stale file beside an unreadable one must still refuse:\n' + out)


if __name__ == '__main__':
    unittest.main()
