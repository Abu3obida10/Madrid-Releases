"""The version marker: one helper every writer calls, and a gate that refuses a frozen one.

Owner 2026-12-07: a six-announcement change went out with match_channels.json's updated_at still ten minutes old,
because only one of the four writers stamped it. These tests pin the two halves of the fix: save_feed() moves the marker
when the content moves and leaves it alone when the write changes nothing, and the gate fails a working copy whose
content differs from the committed copy while the marker stands still.
"""
import json
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "feed_gate"))

import feed_stamp  # noqa: E402
import validate_feeds  # noqa: E402


# a write to match_channels.json declares what it did to the scope; these tests are about the marker, so they say
# the one true thing about themselves: they did not touch the scope.
SCOPE = {'merged': False, 'by': 'test_feed_stamp'}


def write(path, doc):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


class SaveFeed(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "match_channels.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_real_change_moves_the_marker(self):
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "updated": "2026-12-07T00:14:06Z", "matches": []})
        doc = json.load(open(self.path))
        doc["matches"] = [{"match_key": "k"}]
        changed, stamp = feed_stamp.save_feed(self.path, doc, scope=SCOPE)
        self.assertTrue(changed)
        self.assertEqual(json.load(open(self.path))["updated_at"], stamp)
        self.assertNotEqual(stamp, "2026-12-07T00:14:06Z")

    def test_a_no_op_write_keeps_the_marker_it_found(self):
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "updated": "2026-12-07T00:14:06Z", "matches": []})
        doc = json.load(open(self.path))
        changed, _stamp = feed_stamp.save_feed(self.path, doc, scope=SCOPE)
        self.assertFalse(changed)
        self.assertEqual(json.load(open(self.path))["updated_at"], "2026-12-07T00:14:06Z")

    def test_the_marker_is_not_content(self):
        a = {"updated_at": "x", "updated": "x", "matches": [1]}
        b = {"updated_at": "y", "updated": "y", "matches": [1]}
        self.assertEqual(feed_stamp.body(a), feed_stamp.body(b))


class GateRefusesAFrozenMarker(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "match_channels.json")
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "matches": [{"match_key": "a"}]})
        for cmd in (["git", "init", "-q"], ["git", "add", "match_channels.json"],
                    ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one"]):
            subprocess.check_call(cmd, cwd=self.dir,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_content_moved_marker_did_not_is_an_error(self):
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "matches": [{"match_key": "b"}]})
        res = validate_feeds.check_version_marker(self.dir, {})
        self.assertEqual([e["check"] for e in res["errors"]], ["version_marker_frozen"])

    def test_a_moved_marker_passes(self):
        write(self.path, {"updated_at": "2026-12-07T08:24:00Z", "matches": [{"match_key": "b"}]})
        res = validate_feeds.check_version_marker(self.dir, {})
        self.assertEqual(res["errors"], [])

    def test_an_unchanged_file_passes(self):
        res = validate_feeds.check_version_marker(self.dir, {})
        self.assertEqual(res["errors"], [])


if __name__ == "__main__":
    unittest.main()


class SameSecond(unittest.TestCase):
    """Owner 2026-12-07: a one-second marker cannot describe two bodies, so in that collision it names one."""

    def test_two_bodies_in_one_second_get_different_markers(self):
        import json as _json
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        f = os.path.join(d, 'x.json')
        now = dt.datetime(2026, 12, 7, 10, 0, 0)
        with open(f, 'w', encoding='utf-8') as fh:
            _json.dump({'updated_at': '2026-12-07T10:00:00Z', 'rows': [1]}, fh)
        changed, marker = feed_stamp.save_feed(f, {'updated_at': '2026-12-07T10:00:00Z', 'rows': [1, 2]}, now=now)
        self.assertTrue(changed)
        self.assertNotEqual(marker, '2026-12-07T10:00:00Z')
        self.assertTrue(marker.startswith('2026-12-07T10:00:00Z'))

    def test_an_unchanged_body_keeps_its_marker(self):
        import json as _json
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        f = os.path.join(d, 'y.json')
        with open(f, 'w', encoding='utf-8') as fh:
            _json.dump({'updated_at': '2026-12-07T10:00:00Z', 'rows': [1]}, fh)
        changed, marker = feed_stamp.save_feed(f, {'rows': [1]}, now=dt.datetime(2026, 12, 7, 11, 0, 0))
        self.assertFalse(changed)
        self.assertEqual(marker, '2026-12-07T10:00:00Z')


class WhichCodeWroteIt(unittest.TestCase):
    """built_from_sha names the revision whose code wrote the file (owner 2026-12-09, parent).

    The lane builds on the tip it checked out and pushes onto a newer one, so a run id alone cannot say which code
    produced a served file: the news verdict flipped on 2026-12-09 with no code change visible in the main it was
    read from. The field describes the write, so it never moves a marker by itself.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        subprocess.run(["git", "init", "-q", self.dir], check=True)
        for key, val in (("user.email", "t@example.com"), ("user.name", "t")):
            subprocess.run(["git", "-C", self.dir, "config", key, val], check=True)
        self.path = os.path.join(self.dir, "match_channels.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _commit(self, message):
        subprocess.run(["git", "-C", self.dir, "add", "-A"], check=True)
        subprocess.run(["git", "-C", self.dir, "commit", "-qm", message, "--allow-empty"], check=True)
        return subprocess.check_output(["git", "-C", self.dir, "rev-parse", "HEAD"]).decode().strip()

    def test_the_field_names_the_commit_that_wrote_the_file(self):
        write(self.path, {"updated_at": "2026-12-09T00:00:00Z", "matches": []})
        sha = self._commit("one")
        feed_stamp.save_feed(self.path, json.load(open(self.path)), scope=SCOPE, now=dt.datetime(2026, 12, 9, 1, 0, 0))
        self.assertEqual(json.load(open(self.path))["built_from_sha"], sha)

    def test_a_code_only_change_names_the_new_writer_and_leaves_the_marker(self):
        write(self.path, {"updated_at": "2026-12-09T00:00:00Z", "matches": [1]})
        self._commit("one")
        feed_stamp.save_feed(self.path, json.load(open(self.path)), scope=SCOPE, now=dt.datetime(2026, 12, 9, 1, 0, 0))
        first = json.load(open(self.path))
        second_sha = self._commit("two: a change to code, not to this file")
        feed_stamp.save_feed(self.path, json.load(open(self.path)), scope=SCOPE, now=dt.datetime(2026, 12, 9, 2, 0, 0))
        second = json.load(open(self.path))
        self.assertEqual(second["updated_at"], first["updated_at"])
        self.assertEqual(second["built_from_sha"], second_sha)

    def test_no_git_means_no_field_and_no_failure(self):
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        path = os.path.join(bare, "f.json")
        write(path, {"updated_at": "2026-12-09T00:00:00Z", "rows": []})
        changed, _stamp = feed_stamp.save_feed(path, json.load(open(path)))
        self.assertNotIn("built_from_sha", json.load(open(path)))


class TheReadClockSaysWhenTheSourceWasRead(unittest.TestCase):
    """2026-12-13 (parent): team_crests.json fetched ysscores pages and published only `generated_utc`, which is
    when the file was written. The read-at guard accepts that spelling, so the file passed a check it should have
    failed. The clock now comes from the read, and a run that read nothing keeps the clock of the read it still
    carries instead of moving it forward."""

    def test_the_clock_is_the_read_not_the_build(self):
        doc = feed_stamp.stamp_read_clock({}, "2026-12-13T16:40:00Z")
        self.assertEqual(doc[feed_stamp.READ_CLOCK_FIELD], "2026-12-13T16:40:00Z")

    def test_a_run_that_read_nothing_keeps_the_previous_read_clock(self):
        doc = feed_stamp.stamp_read_clock({}, None, previous="2026-12-13T15:00:00Z")
        self.assertEqual(doc[feed_stamp.READ_CLOCK_FIELD], "2026-12-13T15:00:00Z")

    def test_no_read_and_no_previous_is_null_never_the_build_clock(self):
        doc = feed_stamp.stamp_read_clock({}, None)
        self.assertIn(feed_stamp.READ_CLOCK_FIELD, doc)
        self.assertIsNone(doc[feed_stamp.READ_CLOCK_FIELD])

    def test_the_reads_and_the_failures_are_carried(self):
        doc = feed_stamp.stamp_read_clock(
            {}, "2026-12-13T16:40:00Z",
            reads={'ok': 3, 'failed': 1},
            failures=[{'url': 'https://example.invalid/t/1/', 'reason': 'HTTP Error 403: Forbidden'}])
        self.assertEqual(doc['reads_this_run'], {'ok': 3, 'failed': 1})
        self.assertEqual(doc['read_failures'][0]['reason'], 'HTTP Error 403: Forbidden')

    def test_a_non_dict_is_returned_untouched(self):
        self.assertEqual(feed_stamp.stamp_read_clock([], "2026-12-13T16:40:00Z"), [])


class TheMirrorMovesWithTheMarker(unittest.TestCase):
    """2026-12-13 (parent): channels_frequencies.json carried generated_at 2026-12-11 beside updated_at today.

    save_feed's default moved the marker and not the mirror, and 56 of the 57 call sites pass no `fields`, so the
    file's own answer to "is this old" was three days behind the bytes. The mirror moves on the write that moved
    the body, and only on a file that already has the name.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "f.json")

    def _write(self, doc, when):
        feed_stamp.save_feed(self.path, doc, now=dt.datetime(*when))
        return json.load(open(self.path))

    def test_a_content_change_moves_generated_at_with_the_marker(self):
        write(self.path, {"generated_at": "2026-12-11T06:05:48Z", "updated_at": "2026-12-11T06:05:48Z",
                          "rows": [1]})
        after = self._write({"generated_at": "2026-12-11T06:05:48Z", "updated_at": "2026-12-11T06:05:48Z",
                             "rows": [1, 2]}, (2026, 12, 13, 10, 46, 48))
        self.assertEqual(after["generated_at"], "2026-12-13T10:46:48Z")
        self.assertEqual(after["updated_at"], "2026-12-13T10:46:48Z")

    def test_a_write_that_changed_nothing_leaves_generated_at_alone(self):
        write(self.path, {"generated_at": "2026-12-11T06:05:48Z", "updated_at": "2026-12-11T06:05:48Z",
                          "rows": [1]})
        first = self._write({"generated_at": "2026-12-11T06:05:48Z", "updated_at": "2026-12-11T06:05:48Z",
                             "rows": [1, 2]}, (2026, 12, 13, 10, 46, 48))
        second = self._write(dict(first), (2026, 12, 13, 11, 0, 0))
        self.assertEqual(second["generated_at"], first["generated_at"])

    def test_a_file_without_generated_at_does_not_gain_one(self):
        write(self.path, {"updated_at": "2026-12-13T00:00:00Z", "rows": []})
        after = self._write({"updated_at": "2026-12-13T00:00:00Z", "rows": [1]}, (2026, 12, 13, 12, 0, 0))
        self.assertNotIn("generated_at", after)


class TheGateRefusesAFrozenMirror(unittest.TestCase):
    """2026-12-13 (parent): the gate checked the content stamp and not the mirror.

    One rule for every published file: a body that moved while the name the file uses for that instant stood still
    is refused, whichever of the names the file carries.
    """

    BEFORE = {"generated_at": "2026-12-11T06:05:48Z", "updated_at": "2026-12-11T06:05:48Z",
              "content_updated_at": "2026-12-11T06:05:48Z", "rows": [1]}
    MOVED = {"generated_at": "2026-12-11T06:05:48Z", "updated_at": "2026-12-13T10:46:48Z",
             "content_updated_at": "2026-12-13T10:46:48Z", "rows": [1, 2]}

    def test_a_body_that_moved_under_a_frozen_generated_at_is_refused(self):
        with self.assertRaises(AssertionError) as caught:
            feed_stamp.stamp_gate(self.BEFORE, self.MOVED)
        self.assertIn("generated_at", str(caught.exception))

    def test_a_body_that_moved_with_generated_at_is_allowed(self):
        after = dict(self.MOVED, generated_at="2026-12-13T10:46:48Z")
        self.assertTrue(feed_stamp.stamp_gate(self.BEFORE, after))

    def test_a_file_that_never_carried_generated_at_is_not_refused_for_missing_it(self):
        before = {k: v for k, v in self.BEFORE.items() if k != "generated_at"}
        after = {k: v for k, v in self.MOVED.items() if k != "generated_at"}
        self.assertTrue(feed_stamp.stamp_gate(before, after))

    def test_an_unchanged_body_is_allowed(self):
        self.assertTrue(feed_stamp.stamp_gate(self.BEFORE, dict(self.BEFORE)))


class TheBuildBaseIsACommitAReaderCanLookUp(unittest.TestCase):
    """Owner 2026-12-18 (parent 12:14 Cairo): the field names the commit the build started from."""

    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()
        g = lambda *a: subprocess.run(['git', '-C', self.d] + list(a), check=True, capture_output=True, text=True)
        self.g = g
        g('init', '-q')
        g('-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-q', '--allow-empty', '-m', 'base')
        g('update-ref', 'refs/remotes/origin/main', 'HEAD')
        # a runner-only commit: HEAD moves, origin/main does not
        g('-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-q', '--allow-empty', '-m', 'runner only')

    def test_a_runner_commit_names_the_base_it_built_on(self):
        sha, state = feed_stamp.code_sha_and_state(self.d)
        self.assertEqual('on_a_remote_branch', state)
        self.assertEqual(self.g('rev-parse', 'refs/remotes/origin/main').stdout.strip(), sha)
        self.assertNotEqual(self.g('rev-parse', 'HEAD').stdout.strip(), sha)

    def test_without_a_remote_the_runner_commit_is_still_unpublished(self):
        self.g('update-ref', '-d', 'refs/remotes/origin/main')
        sha, state = feed_stamp.code_sha_and_state(self.d)
        self.assertEqual('unpublished_local', state)
