"""A second build on the first build's own output writes the same file, byte for byte.

Pipeline parent 2026-12-11: the merge was not stable on its own output. Three runs on an accepted file went
381 -> 381 -> 380 and the third was refused, and between the first two 9 rows changed the channel the card
renders. Two causes, both measured on the served file: a confirmation (a lane that found the value already
carried) was dropped from the merge, so the Arabic name it named lost its slot to the Latin spelling another
lane hands in, and the Latin name then collapsed the slot away with its platform; and the out-of-scope rows
re-stamped `(checked <now>)` into `scope_reason` on every cycle, so the file's content differed on a cycle that
changed nothing and the marker that says "the rows moved" moved with it.

The two acceptance tests are here: two runs on an accepted output, identical by sha, and a row no lane named
keeping what the file carries - silence is not a retraction.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('cm_stable', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)

KEY = '2026-12-11|19:45|ys:8600|ys:9891'
ROW = {'match_key': KEY,
       'broadcasts': [{'platform': 'Starz Play', 'channel': 'ستارزبلاي', 'channel_id': 'starzplay-admn',
                       'channel_kind': 'app', 'state': 'single'}]}


class Sandbox(object):
    """A build root with the row and no lane store at all: every lane reads nothing and names nothing."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix='stable_')
        # 2026-12-15: `self.addCleanup(...)` was called on this object, which is not a TestCase, so every test
        # using it died with AttributeError before it measured anything. The object registers its own cleanups
        # and `close()` runs them, so the tests measure what they were written to measure.
        self._cleanups = []
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.mc = os.path.join(self.dir, 'match_channels.json')
        json.dump({'schema': 'channel-merge/1', 'matches': [json.loads(json.dumps(ROW))]},
                  open(self.mc, 'w', encoding='utf-8'), ensure_ascii=False)
        self.keep = {}
        for name, rel in (('MC', 'match_channels.json'), ('LOG', 'channel_merge_log.json'),
                          ('ALIAS', 'channel_alias_ar.json'), ('REGISTRY', 'channels_frequencies.json'),
                          ('FILGOAL_PAGES', 'filgoal_match_pages.json'),
                          ('EARLY_READS', 'channel_early_reads.json'), ('CENTRE', 'match_center.json'),
                          ('ELGOAL', 'elgoal_weekly.json'), ('SCOPE_TABLE', 'competition_alias_table.json'),
                          ('FAVORITES', 'favorites_fixtures.json'),
                          ('SCOPE_DROPPED', 'scope_dropped_channels.json'),
                          # parent 2026-12-17: this one was missing, so `cm.main()` wrote the REAL
                          # data/channel_input_stale.json from the sandbox's single row. Measured on the branch
                          # build: the published file said `rows: 1` where the lane's own run said 1285, and a
                          # `git add -A` carried it into a commit. A sandbox that redirects eleven paths and
                          # misses the twelfth is a sandbox that writes the repo.
                          ('STALE_RECORD', 'data/channel_input_stale.json')):
            self.keep[name] = getattr(cm, name)
            setattr(cm, name, self.mc if name == 'MC' else os.path.join(self.dir, rel))
        json.dump({'matches': []}, open(cm.CENTRE, 'w', encoding='utf-8'))

    def run(self):
        """One build. Returns (rc, output, sha256 of the file it left)."""
        old = list(sys.argv)
        sys.argv = ['channel_merge.py', '--write']
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = cm.main()
        finally:
            sys.argv = old
        with open(self.mc, 'rb') as fh:
            return rc, buf.getvalue(), hashlib.sha256(fh.read()).hexdigest()

    def rows(self):
        return json.load(open(self.mc, encoding='utf-8'))['matches']

    def addCleanup(self, fn, *args, **kwargs):
        """The one TestCase method this object needs: a place to put a teardown."""
        self._cleanups.append((fn, args, kwargs))

    def close(self):
        for name, value in self.keep.items():
            setattr(cm, name, value)
        while self._cleanups:
            fn, args, kwargs = self._cleanups.pop()
            try:
                fn(*args, **kwargs)
            except Exception:  # noqa: BLE001 - a teardown that fails must not hide the test's own verdict
                pass


class TheSecondRunWritesTheSameFile(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)

    def test_two_runs_on_an_accepted_file_are_identical_by_sha(self):
        rc1, out1, sha1 = self.box.run()
        rc2, out2, sha2 = self.box.run()
        self.assertEqual(rc1, 0, out1)
        self.assertEqual(rc2, 0, out2)
        self.assertEqual(sha1, sha2,
                         'the second build on the first build\'s own output wrote different bytes; a rebuild that '
                         'moves the file without new information cannot be read as "the rows moved"')

    def test_the_marker_does_not_move_on_a_cycle_that_changed_nothing(self):
        self.box.run()
        first = json.load(open(self.box.mc, encoding='utf-8'))
        self.box.run()
        second = json.load(open(self.box.mc, encoding='utf-8'))
        for field in ('updated', 'updated_at'):
            if field in first:
                self.assertEqual(first[field], second.get(field),
                                 '%s moved on a cycle that changed no row' % field)


class SilenceIsNotARetraction(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)

    def test_a_row_no_lane_named_keeps_what_the_file_carries(self):
        rc, out, _sha = self.box.run()
        self.assertEqual(rc, 0, out)
        broadcasts = self.box.rows()[0].get('broadcasts') or []
        self.assertEqual([b.get('channel') for b in broadcasts], ['ستارزبلاي'],
                         'no lane named this row, so the build has no evidence the channel is gone; emptying it '
                         'here deletes a channel the file carries and the card renders')
        self.assertEqual(broadcasts[0].get('platform'), 'Starz Play')
        self.assertIn('kept what the file carries', out)

    def test_the_row_says_no_lane_named_it(self):
        _rc, out, _sha = self.box.run()
        self.assertIn('rows no lane named this run: 1', out)


class AConfirmationHoldsItsName(unittest.TestCase):
    """The record a lane hands in when it finds the value already carried is a record, not silence."""

    def test_the_arabic_name_holds_the_slot_against_a_latin_name_from_another_lane(self):
        ids = {cm.norm('ستارزبلاي'): 'starzplay-admn', cm.norm('stc tv'): 'starzplay-admn'}
        recs = {'ysscores': [{'platform': 'Starz Play', 'channel': 'stc tv', 'commentator': None}],
                'early_page_read': [{'platform': None, 'channel': 'ستارزبلاي', 'commentator': None,
                                     'already_carried': True, 'read_at': '2026-12-09T22:14:02Z'}]}
        merged = cm.merge_match(recs, ids)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]['channel'], 'ستارزبلاي',
                         'the Arabic name is what the card renders; the Latin spelling of the same channel must not '
                         'take the slot from it on a later build')
        self.assertEqual(merged[0]['platform'], 'Starz Play')
        self.assertEqual(merged[0].get('channel_en'), 'stc tv',
                         'the Latin spelling is stored beside the Arabic name, not instead of it')

    def test_a_row_with_no_arabic_name_still_carries_the_latin_one(self):
        ids = {cm.norm('Starzplay Sport 1'): 'starzplaysport1'}
        merged = cm.merge_match({'ysscores': [{'platform': 'StarzPlay', 'channel': 'Starzplay Sport 1',
                                               'commentator': None}]}, ids)
        self.assertEqual(merged[0]['channel'], 'Starzplay Sport 1')
        self.assertIsNone(merged[0].get('channel_en'),
                          'channel_en is the fallback for a row with no Arabic name, so a row whose only name is '
                          'Latin does not need it')


class TheCollapseKeepsTheArabicName(unittest.TestCase):
    """Two rows for one channel fold into one, and the name the card renders is the Arabic one."""

    def test_the_arabic_name_wins_the_fold_over_the_latin_spelling(self):
        registry = [{'channel_id': 'starzplay-admn', 'channel_ar': 'ستارزبلاي', 'aliases_ar': [],
                     'kind': 'app', 'platform': 'Starz Play'}]
        doc = {'matches': [{'match_key': KEY, 'broadcasts': [
            {'platform': 'StarzPlay', 'channel': 'StarzPlay', 'channel_id': 'starzplay-admn',
             'channel_kind': 'app', 'state': 'confirmed'},
            {'platform': 'Starz Play', 'channel': 'ستارزبلاي', 'channel_id': 'starzplay-admn',
             'channel_kind': 'app', 'state': 'single'}]}]}
        stats = cm.collapse_one_row_per_channel(doc, registry)
        rows = doc['matches'][0]['broadcasts']
        self.assertEqual(stats['collapsed'], 1)
        self.assertEqual([r['channel'] for r in rows], ['ستارزبلاي'],
                         'the collapse folds the same channel into one row; the row it keeps must carry the Arabic '
                         'name the card renders, not the Latin spelling of the same channel')


if __name__ == '__main__':
    unittest.main()


class TheSandboxWritesNoRepoFile(unittest.TestCase):
    """A build run inside the sandbox leaves the repo's own published files exactly as they were.

    parent instructed, 2026-12-17: the branch build published `data/channel_input_stale.json` with `rows: 1` where
    the lane's own run said 1285. The sandbox redirected eleven module paths and missed `STALE_RECORD`, so
    `cm.main()` wrote the real file from the sandbox's single row, and the next `git add -A` carried it. This test
    asks the question the redirect list cannot: after a build, is the repo's file still the repo's file?
    """

    def test_the_published_stale_record_is_not_written_by_a_sandbox_build(self):
        target = os.path.join(ROOT, 'data', 'channel_input_stale.json')
        before = open(target, 'rb').read() if os.path.exists(target) else None
        box = Sandbox()
        try:
            box.run()
        finally:
            box.close()
        after = open(target, 'rb').read() if os.path.exists(target) else None
        self.assertEqual(before, after,
                         'the sandbox build wrote the repo\'s own data/channel_input_stale.json')

    def test_no_tracked_file_in_the_repo_changes_bytes(self):
        """The general question, without a list of paths.

        parent instructed, 2026-12-17: the redirect list is the defect - eleven paths written by hand, and the
        twelfth missing until a test wrote the published file. The next path a builder starts writing will not be
        on anybody's list either. So this asks git instead: before and after a sandbox build, is the working tree
        the same tree? A file the build wrote shows up here whatever its name.
        """
        import subprocess

        def tree():
            out = subprocess.run(['git', 'status', '--porcelain', '-uall'], cwd=ROOT,
                                 capture_output=True, text=True)
            return sorted(line for line in out.stdout.splitlines() if line.strip())

        before = tree()
        box = Sandbox()
        try:
            box.run()
        finally:
            box.close()
        after = tree()
        new = [line for line in after if line not in before]
        self.assertEqual([], new, 'a sandbox build changed the repo\'s own tree: %r' % new[:5])
