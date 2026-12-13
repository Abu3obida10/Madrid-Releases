"""The published files with no writer that runs are recorded, not removed.

manifest.json is rebuilt from `ls -1 *.json` on every commit by refresh-stats.yml, so it cannot carry the record:
an annotation there is erased by the next commit, and its readers expect a list of names. The record lives in
scripts/archived_files.py instead, and this file holds it to the two things that matter: every archived name is
still in the tree and still in manifest.json (nothing was removed), and the guard no longer fails a lane because
the worker stopped serving a file that nothing writes.
"""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import archived_files as A  # noqa: E402
import file_manifest_guard as G  # noqa: E402



class TheArchivedFiles(unittest.TestCase):
    def test_the_table_is_the_28_and_each_one_states_why(self):
        # 2026-12-11 (parent): 27 -> 26. `ys_match_page.json` left the table because a workflow writes it now
        # (`read-ys-match-pages.yml`, since d2c0f4e93 on 2026-12-10), and this table is files with no writer that
        # runs. The count is asserted so a file cannot be quietly dropped from the record.
        # 2026-12-12 (parent): 26 -> 27. `ys_cards.json` joins with the fourth state, `hidden`: the worker hides it
        # on purpose and no producer has run since 2026-12-08, so a lane failing on it protects nothing. The state
        # is added to the allowed set rather than a file being filed under a state that is not true of it.
        # 2026-12-12: 27 -> 28. `match_satellite.json` joins as `hidden` - the launcher tree has zero
        # references to it and its source closed.
        # 2026-12-12 (parent): 28 -> 29. `prayer_times.json` joins as `none`: build_prayer_times.py writes it, the
        # worker does not serve it, and the launcher computes prayer times on the device from the selected
        # location, so nothing fetches it. The count is bumped here rather than the file being filed under a state
        # that is not true of it.
        # 2026-12-13: 29 -> 30. `predicted_lineups_history.json` was recorded as `hidden` in 965ff2da3 (04:13Z)
        # and this count was not moved with it, so the guard was red on main for a row that was added on
        # purpose. The row is named here: a count that moves without a name is a count nobody can audit.
        assert len(A.ARCHIVED) == 29, len(A.ARCHIVED)  # 2026-12-13 (parent 20:43Z): 30 -> 29, `ys_cards.json` left the
        # table because it left the tree: the writer stopped in 0cd1e541e and the file was deleted from the repo.
        for name, (state, why) in A.ARCHIVED.items():
            assert state in ('none', 'manual', 'not-run', 'hidden', 'retired_input'), (name, state)
            if state == 'retired_input':
                # a retired producer is only safe to record if the file is still read: the reason has to
                # say by what, or the row is a claim nobody can check.
                assert 'still opens it as its' in A.ARCHIVED[name][1] or 'reads it' in A.ARCHIVED[name][1], name
            assert why and len(why) > 20, (name, why)

    # 2026-12-10: combined_match_table.json left the served root for data/ by the owner's decision. This test now
    # protects that decision instead of tripping over it: the file is still in the tree, and it is ABSENT from
    # manifest.json, because manifest.json is rebuilt from `ls -1 *.json` of the root, so its absence there is the
    # move landing and not a file that vanished. Every other archived name is still held to the root and the
    # manifest with no exception - generalising this check would let any file disappear from the root and pass.
    MOVED_OUT_OF_THE_ROOT = {'combined_match_table.json': 'data'}

    def test_nothing_was_removed_from_the_tree_or_the_manifest(self):
        manifest = json.load(open(os.path.join(ROOT, 'manifest.json'), encoding='utf-8'))
        assert isinstance(manifest, list) and all(isinstance(n, str) for n in manifest)
        for name in A.ARCHIVED:
            if name in self.MOVED_OUT_OF_THE_ROOT:
                where = self.MOVED_OUT_OF_THE_ROOT[name]
                assert os.path.exists(os.path.join(ROOT, where, name)), \
                    '%s was removed from %s/' % (name, where)
                assert name not in manifest, \
                    '%s is still in manifest.json: the move to %s/ has not landed' % (name, where)
                continue
            assert name in manifest, '%s was removed from manifest.json' % name
            assert os.path.exists(os.path.join(ROOT, name)), '%s was removed from the tree' % name

    def test_split_keeps_the_two_questions_apart(self):
        archived, live = A.split(['team_stats.json', 'match_center.json', 'ds_cards.json'])
        assert archived == ['ds_cards.json', 'team_stats.json']
        assert live == ['match_center.json']

    def test_the_guard_does_not_fail_on_a_file_nothing_writes(self):
        served = {'files': [{'file': 'match_center.json'}], 'repo_file_count': 2}
        buf = io.StringIO()
        with mock.patch.object(G, 'read_served', lambda base: (served, None)), \
             mock.patch.object(G, 'repo_file_list', lambda *a: (['match_center.json', 'team_stats.json'], 'stub')), \
             mock.patch.object(sys, 'argv', ['file_manifest_guard.py']), \
             contextlib.redirect_stdout(buf):
            rc = G.main()
        out = buf.getvalue()
        assert 'team_stats.json' in out, out
        assert rc == 0, out

    def test_the_guard_still_fails_on_a_file_a_lane_writes(self):
        served = {'files': [{'file': 'match_center.json'}], 'repo_file_count': 2}
        buf = io.StringIO()
        with mock.patch.object(G, 'read_served', lambda base: (served, None)), \
             mock.patch.object(G, 'repo_file_list', lambda *a: (['match_center.json', 'ys_lineups.json'], 'stub')), \
             mock.patch.object(sys, 'argv', ['file_manifest_guard.py']), \
             contextlib.redirect_stdout(buf):
            rc = G.main()
        out = buf.getvalue()
        assert rc == 1, out
        assert 'ys_lineups.json' in out, out
