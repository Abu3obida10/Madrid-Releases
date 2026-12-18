"""A build of expected_lineups.json replaces the published file only when it carries at least as many XIs in the window."""
import os
import shutil
import sys
import unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_expected_lineups as G  # noqa: E402

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def fx(key, kick, xi=True):
    side = {'starters': [{'name': 'a'}]} if xi else {'starters': []}
    return {'match_key': key, 'kickoff_utc': kick, 'home': dict(side), 'away': {'starters': []}}


def doc(*f):
    return {'fixtures': list(f)}



def lane_text():
    """The workflow and the lane script it runs, joined.

    2026-12-18 (parent 08:54 Cairo): the build moved into `scripts/lanes/refresh_lineups_main.sh` on 2026-12-13 and
    these assertions kept reading only the workflow, so both failed on main - the record flag, the refusal stamp and
    the `git add` list had all moved one file down. The question they ask ("does the lane record a refusal, and does
    the commit name every file it writes") is about the lane, not about which of its two files carries the line.
    """
    parts = []
    for rel in ('.github/workflows/refresh-lineups.yml', 'scripts/lanes/refresh_lineups_main.sh'):
        with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
            parts.append(fh.read())
    return '\n'.join(parts)


class Guard(unittest.TestCase):
    def test_an_empty_build_over_a_good_file_is_refused(self):
        ok, why = G.judge(doc(fx('a', '2026-12-08T17:45:00+00:00', False)), doc(fx('a', '2026-12-08T17:45:00+00:00')), NOW)
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_a_thinner_build_is_refused(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_an_equal_or_fuller_build_passes(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-09T17:45:00+00:00'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_published_fixture_that_rolled_out_is_exempt(self):
        pub = doc(fx('old', '2026-12-07T12:15:00+00:00'), fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_fixture_that_lost_its_xi_is_refused_even_if_the_total_holds(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00', False), fx('b', '2026-12-08T19:00:00+00:00'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_nothing_published_yet_passes(self):
        self.assertTrue(G.judge(doc(fx('a', '2026-12-08T17:45:00+00:00')), {}, NOW)[0])


class WhatCountsAsEvidence(unittest.TestCase):
    """Parent 2026-12-13 04:11Z: a loss is allowed when the evidence says there is nothing to lose, never when this
    build is the one that failed. One allowed cause, three refused ones, and each is tested by its own name."""

    K = '2026-12-08T18:00:00+00:00'

    def _pair(self, built_extra):
        """A published fixture with an XI, and a build that has the same fixture with none."""
        pub = doc(named('x', self.K, 'A', 'B'))
        b = fx('x', self.K, False)          # the same shape the other tests use for "no XI on the built row"
        b.update(built_extra)
        return doc(b), pub

    def test_the_source_saying_it_has_no_sheet_publishes(self):
        built, pub = self._pair({'source_has_lineups': False, 'state': 'none_at_source'})
        ok, why = G.judge(built, pub, NOW)
        self.assertTrue(ok, why)
        self.assertEqual(G.lost_cause({'source_has_lineups': False}), 'source_has_no_xi')

    def test_a_read_that_failed_is_refused(self):
        built, pub = self._pair({'state': 'read_error'})
        ok, why = G.judge(built, pub, NOW)
        self.assertFalse(ok)
        self.assertTrue(any('read_failed' in w for w in why), why)

    def test_a_fixture_never_resolved_is_refused(self):
        built, pub = self._pair({'state': 'not_mapped'})
        ok, why = G.judge(built, pub, NOW)
        self.assertFalse(ok)
        self.assertTrue(any('never_resolved' in w for w in why), why)

    def test_a_row_with_no_evidence_is_refused(self):
        built, pub = self._pair({})
        ok, why = G.judge(built, pub, NOW)
        self.assertFalse(ok)
        self.assertTrue(any('no_evidence_recorded' in w for w in why), why)

    def test_only_the_source_answer_is_in_the_allowed_list(self):
        self.assertEqual(G.EXPLAINED_LOSS, ('source_has_no_xi',))
        for cause in ('read_failed', 'never_resolved', 'centre_has_it_build_lost_it', 'no_evidence_recorded'):
            self.assertNotIn(cause, G.EXPLAINED_LOSS, cause)


class Record(unittest.TestCase):
    """A refusal has to leave a fact behind: the counts, and the fixtures the build lost."""

    def guard(self, built, published, *extra):
        import json
        import subprocess
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        b, p, r = (os.path.join(d, n) for n in ('built.json', 'pub.json', 'rec.json'))
        with open(b, 'w', encoding='utf-8') as f:
            json.dump(built, f)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(published, f)
        proc = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'guard_expected_lineups.py'),
                               '--built', b, '--published', p, '--record', r,
                               '--now', '2026-12-08T12:00:00+00:00'] + list(extra), capture_output=True, text=True)
        with open(r, encoding='utf-8') as f:
            return proc.returncode, json.load(f)

    def test_a_refusal_names_what_the_build_kept_and_what_it_lost(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00', False))
        code, rec = self.guard(built, pub)
        self.assertEqual(code, 1)
        self.assertFalse(rec['ok'])
        self.assertEqual(rec['kept'], 1)
        self.assertEqual(rec['expected'], 2)
        self.assertEqual([x['match_key'] for x in rec['lost']], ['b'])
        self.assertEqual(rec['lost'][0]['why'], 'lost_from_source')
        self.assertEqual(rec['lost_by_cause'], {'no_evidence_recorded': 1})
        self.assertEqual(rec['at'], '2026-12-08T12:00:00Z')
        self.assertTrue(rec['reasons'])

    def test_a_fixture_the_build_never_read_is_unknown_and_not_a_loss(self):
        # 2026-12-10: build_expected_lineups.py writes state=not_read past --limit with home and away set to
        # None. That row is a fixture nobody looked at this cycle, not one that lost its XI, and counting it as a loss
        # freezes the file on every day the reader runs out of pages. It is counted and named, and it is not compared.
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00'))
        not_read = {'match_key': 'b', 'kickoff_utc': '2026-12-08T18:00:00+00:00', 'state': 'not_read',
                    'home': None, 'away': None}
        code, rec = self.guard(doc(fx('a', '2026-12-08T17:45:00+00:00'), not_read), pub)
        self.assertEqual(code, 0, 'an unread fixture is not a lost one')
        self.assertTrue(rec['ok'])
        self.assertEqual(rec['kept'], 1)
        self.assertEqual(rec['comparable'], 1)
        self.assertEqual(rec['not_read_this_cycle'], 1)
        self.assertEqual(rec['lost'], [])

    def test_an_unread_row_does_not_hide_a_row_that_really_lost_its_xi(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00'),
                  fx('c', '2026-12-08T19:00:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00', False),
                    {'match_key': 'c', 'kickoff_utc': '2026-12-08T19:00:00+00:00', 'state': 'not_read',
                     'home': None, 'away': None})
        code, rec = self.guard(built, pub)
        self.assertEqual(code, 1)
        self.assertEqual([x['match_key'] for x in rec['lost']], ['b'])
        self.assertEqual(rec['not_read_this_cycle'], 1)
        self.assertEqual(rec['comparable'], 2)

    def test_a_build_that_read_nothing_at_all_is_refused(self):
        # 2026-12-10: with no XI rows anywhere, built_sources was empty and every published XI was excluded
        # as "a source this build did not read" - so the worst possible build passed the guard built to stop it.
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00'))
        code, rec = self.guard(doc(), pub)
        self.assertEqual(code, 1)
        self.assertEqual(rec['kept'], 0)
        self.assertEqual(rec['comparable'], 2)
        self.assertEqual(len(rec['lost']), 2)

    def test_a_build_with_no_xi_anywhere_is_refused_even_when_no_source_was_read(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00', False))
        code, rec = self.guard(built, pub)
        self.assertEqual(code, 1)
        # 2026-12-13: `source_has_no_xi` is the source's own answer and needs the builder's evidence on the row
        # (`source_has_lineups` false). A build that read nothing has not earned it, so the cause is
        # `no_evidence_recorded` - which refuses, exactly as this test requires.
        self.assertEqual(rec['lost'][0]['cause'], 'no_evidence_recorded')

    def test_a_source_this_build_did_not_read_is_still_excluded_when_it_did_read_another(self):
        # the exclusion keeps its meaning: a shard XI is not lost by a build that reads the game pages only.
        pub = {'fixtures': [{'match_key': 'a', 'kickoff_utc': '2026-12-08T17:45:00+00:00',
                             'home': {'starters': [{'name': 'a'}], 'source': 'lineups-shard'},
                             'away': {'starters': [{'name': 'b'}], 'source': 'lineups-shard'}},
                            fx('b', '2026-12-08T18:00:00+00:00')]}
        built = {'fixtures': [{'match_key': 'b', 'kickoff_utc': '2026-12-08T18:00:00+00:00',
                               'home': {'starters': [{'name': 'a'}], 'source': '365scores'},
                               'away': {'starters': [], 'source': '365scores'}}]}
        code, rec = self.guard(built, pub)
        self.assertEqual(code, 0)
        self.assertEqual([x['match_key'] for x in rec['excluded']], ['a'])

    def test_a_pass_says_so_and_names_nothing_lost(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        code, rec = self.guard(built, pub)
        self.assertEqual(code, 0)
        self.assertTrue(rec['ok'])
        self.assertEqual(rec['kept'], 1)
        self.assertEqual(rec['lost'], [])
        self.assertEqual(rec['reasons'], [])

    def test_an_unreadable_build_still_writes_a_verdict(self):
        import json
        import subprocess
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        r = os.path.join(d, 'rec.json')
        proc = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'guard_expected_lineups.py'),
                               '--built', os.path.join(d, 'missing.json'), '--published', os.path.join(d, 'nope.json'),
                               '--record', r], capture_output=True, text=True)
        # Owner 2026-12-17 (parent): the build this guard reads is its INPUT. A guard that cannot open its input has
        # judged nothing, so it says so in the record - it does not claim a finding.
        # Owner 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس ... يتصلح لـ3 مع ::error::.» The
        # 2026-12-17 answer was 0 with a WARN, which read as a pass; NOT MEASURED is 3, and the record still carries
        # the verdict so nothing reads as judged.
        self.assertEqual(proc.returncode, 3, 'an input it could not open is not a pass')
        self.assertIn('::error::', proc.stdout + proc.stderr, 'and it must say so as an error line')
        with open(r, encoding='utf-8') as f:
            rec = json.load(f)
        self.assertFalse(rec['ok'], 'the record still carries the verdict, so nothing reads as judged')
        self.assertIn('unreadable', rec['reasons'][0])


class Centre(unittest.TestCase):
    """2026-12-10: a fixture match_center.json does not carry is not a row the build lost."""

    KICK = '2026-12-08T17:45:00+00:00'

    def centre(self, *keys, kick=None):
        return {'matches': [{'match_key': k, 'kickoff_utc': kick or self.KICK} for k in keys]}

    def test_a_fixture_the_centre_does_not_carry_is_recorded_and_not_compared(self):
        code, rec = Record.guard(self, doc(), doc(fx('a', self.KICK)),
                                 '--centre', self.write(self.centre('b')),
                                 '--centre-prev', self.write(self.centre('b')))
        self.assertEqual(code, 0, 'the build cannot write a row for a fixture the centre does not have')
        self.assertEqual(rec['not_in_centre'], 1)
        self.assertEqual(rec['lost'], [])
        self.assertEqual(rec['comparable'], 0)

    def test_a_fixture_the_centre_carries_and_the_build_dropped_is_refused(self):
        code, rec = Record.guard(self, doc(), doc(fx('a', self.KICK)),
                                 '--centre', self.write(self.centre('a')),
                                 '--centre-prev', self.write(self.centre('a')))
        self.assertEqual(code, 1)
        self.assertEqual(rec['not_in_centre'], 0)
        self.assertEqual(rec['lost'][0]['cause'], 'centre_has_it_build_lost_it')

    def test_the_centre_losing_fixtures_is_refused(self):
        centre = self.centre('a')
        prev = self.centre('a', 'b', 'c')
        code, rec = Record.guard(self, doc(fx('a', self.KICK)), doc(fx('a', self.KICK)),
                                 '--centre', self.write(centre), '--centre-prev', self.write(prev))
        self.assertEqual(code, 1)
        self.assertEqual(rec['centre_in_window'], 1)
        self.assertEqual(rec['centre_in_window_prev'], 3)
        self.assertTrue(any('centre is losing fixtures' in r for r in rec['reasons']))

    def test_without_the_centre_the_old_verdict_stands(self):
        code, rec = Record.guard(self, doc(), doc(fx('a', self.KICK)))
        self.assertEqual(code, 1)
        self.assertEqual(rec['lost'][0]['cause'], 'no_row_in_build')

    def test_the_centre_without_the_previous_copy_is_refused_rather_than_checked_blind(self):
        """The coverage count is the only thing that sees the centre losing fixtures, and it needs yesterday's copy.
        A caller that forgot the flag used to get a green run over a check that never ran."""
        code, rec = Record.guard(self, doc(), doc(fx('a', self.KICK)), '--centre', self.write({'matches': []}))
        self.assertEqual(code, 1)
        self.assertFalse(rec['ok'])
        self.assertTrue(any('--centre-prev' in r for r in rec['reasons']))

    def test_an_empty_previous_centre_is_refused_rather_than_read_as_zero_fixtures(self):
        """The workflow writes `{}` when `git show HEAD:match_center.json` fails. Read as zero fixtures, a failed
        read is a green run: 88 is not less than 0."""
        code, rec = Record.guard(self, doc(), doc(fx('a', self.KICK)),
                                 '--centre', self.write(self.centre('a')),
                                 '--centre-prev', self.write({}))
        self.assertEqual(code, 1)
        self.assertFalse(rec['ok'])
        self.assertTrue(any('carries no matches' in r for r in rec['reasons']))

    def test_an_unreadable_previous_centre_is_refused_rather_than_checked_blind(self):
        code, rec = Record.guard(self, doc(), doc(fx('a', self.KICK)),
                                 '--centre', self.write({'matches': []}),
                                 '--centre-prev', os.path.join(ROOT, 'no-such-centre-file.json'))
        self.assertEqual(code, 1)
        self.assertFalse(rec['ok'])
        self.assertTrue(any('could not be read' in r for r in rec['reasons']))

    def write(self, doc_):
        import json
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), 'centre.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(doc_, f)
        return p


class Workflow(unittest.TestCase):
    def test_the_commit_names_the_file_and_a_refusal_keeps_the_published_one(self):
        s = lane_text()
        # 2026-12-09: the lane now also commits the team blocks it rebuilds once a day (parent 12:26), so the
        # guard's list carries them. 2026-12-10: it also commits data/crosswalk_gaps.json, the gap report the same
        # run writes, in the same position the workflow stages it. The assertion is unchanged in what it protects:
        # the commit names every file the lane writes, and the list is updated in the commit that changes the line
        # rather than after it - a guard edited on its own stops being a guard.
        # 2026-12-13: the lane also stages predicted_lineups_history.json, the per-fixture predicted XI the owner
        # asked for, in the position the workflow stages it. The assertion protects the same thing it always did -
        # the commit names every file the lane writes - and it had gone stale against a deliberate addition, which is
        # why it failed on main before any of tonight's changes.
        # 2026-12-18 (parent 08:54 Cairo): the list moved into the lane script and changed with it - the venue/referee
        # staging and the gap report are no longer staged here, and the two files the same run writes for the sheet
        # question are. The assertion protects what it always did: the commit names every file the lane writes.
        self.assertIn('git add lineups lineups_index.json team_blocks team_blocks_index.json '
                      'data/fotmob_page_h2h.json expected_lineups.json predicted_lineups_history.json state.json '
                      'data/lineups_no_sheet.json data/lineups_files_manifest.json', s)
        self.assertIn('guard_expected_lineups.py', s)
        self.assertIn('git checkout -q -- expected_lineups.json', s)
        keep = [ln for ln in s.splitlines() if ln.strip().startswith('KEEP=')][0]
        self.assertNotIn('expected_lineups', keep)

    def test_a_refusal_is_visible_in_the_file_and_in_the_run(self):
        # 2026-12-10: twenty-three refusals in six hours, every run green, the served file frozen and
        # nobody knew. The revert stays (it protects the good file) but it is no longer the whole story: the
        # verdict is stamped into expected_lineups.json and the run ends red.
        s = lane_text()
        self.assertIn('--record /tmp/guard_record.json', s)
        self.assertIn('--centre match_center.json', s)
        self.assertIn('stamp_build_refusal.py --file expected_lineups.json --record /tmp/guard_record.json', s)
        self.assertIn('/tmp/expected_refused.json', s)
        self.assertIn('GUARD_REFUSED', s)
        self.assertIn('::error::', s)


if __name__ == '__main__':
    unittest.main()


def named(key, kick, home, away, xi=True, source=None):
    f = fx(key, kick, xi)
    f['home_name_ar'], f['away_name_ar'] = home, away
    if source:
        f['home']['source'] = source
    return f


class GuardClasses(unittest.TestCase):
    K = '2026-12-08T20:00:00+00:00'

    def test_an_old_key_for_a_match_the_build_carries_under_a_ys_key_is_not_a_loss(self):
        pub = doc(named('manchester-united|rb-leipzig', self.K, 'A', 'B'), named('ys:1|ys:2', self.K, 'A', 'B'))
        built = doc(named('ys:1|ys:2', self.K, 'A', 'B'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_the_old_key_is_still_a_loss_when_the_build_has_no_such_match(self):
        pub = doc(named('old|key', self.K, 'A', 'B'))
        built = doc(named('ys:1|ys:2', self.K, 'C', 'D'))
        ok, why = G.judge(built, pub, NOW)
        self.assertFalse(ok)
        self.assertTrue(any('lost: old|key' in w for w in why))

    def test_the_same_names_at_another_kickoff_is_not_the_same_match(self):
        pub = doc(named('old|key', self.K, 'A', 'B'))
        built = doc(named('ys:1|ys:2', '2026-12-09T20:00:00+00:00', 'A', 'B'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_an_xi_from_a_source_the_build_never_produced_is_not_compared(self):
        pub = doc(named('x|y', self.K, 'A', 'B', source='sofascore'), named('k', self.K, 'C', 'D', source='365scores'))
        built = doc(named('x|y', self.K, 'A', 'B', xi=False), named('k', self.K, 'C', 'D', source='365scores'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_an_xi_lost_from_a_source_the_build_did_read_is_a_loss(self):
        pub = doc(named('x', self.K, 'A', 'B', source='365scores'), named('k', self.K, 'C', 'D', source='365scores'))
        built = doc(named('x', self.K, 'A', 'B', xi=False), named('k', self.K, 'C', 'D', source='365scores'))
        ok, why = G.judge(built, pub, NOW)
        self.assertFalse(ok)
        # 2026-12-13 (parent 04:11Z): the reason names the cause now, because the cause decides whether the loss
        # is allowed. A row with no evidence of the source's answer is this build's gap and still refuses.
        self.assertTrue(any('lost: x (no_evidence_recorded)' in w for w in why))

    def test_the_count_and_the_rows_are_over_the_same_set(self):
        pub = doc(named('old', self.K, 'A', 'B'), named('ys:1', self.K, 'A', 'B'), named('ys:3', self.K, 'E', 'F'))
        built = doc(named('ys:1', self.K, 'A', 'B'), named('ys:3', self.K, 'E', 'F'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_spelling_difference_in_the_club_name_is_still_the_same_match(self):
        pub = doc(named('slug|key', self.K, 'A', '\u0644\u0627\u064a\u0628\u0632\u062c'))
        built = doc(named('ys:1|ys:2', self.K, 'A', '\u0644\u0627\u064a\u0628\u0632\u064a\u062c'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_different_club_at_the_same_kickoff_is_not_the_same_match(self):
        pub = doc(named('slug|key', self.K, 'Arsenal', 'Real Madrid'))
        built = doc(named('ys:1|ys:2', self.K, 'Chelsea', 'Barcelona'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_the_same_source_page_at_the_same_kickoff_is_the_same_match_under_any_names(self):
        pub = doc(named('slug|key', self.K, 'Man United', 'Leipzig'))
        built = doc(named('ys:1|ys:2', self.K, 'Manchester United', 'RB Leipzig'))
        pub['fixtures'][0]['home']['source_url'] = 'https://src/game/?c=21&gameId=1'
        built['fixtures'][0]['home']['source_url'] = 'https://src/game/?gameId=1&c=63'
        self.assertTrue(G.judge(built, pub, NOW)[0])
