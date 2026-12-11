"""The archive adds the matches the centre never held, and never overrules the centre.

Parent 2026-12-11 06:44: "صف المركز الأول، بعده الأرشيف قبل كيك أوف الفيكستشر، من غير تكرار، والأرشيف مايغلبش
المركز، وكل صف يقول مصدره". The centre starts at 2026-11-29, so a club playing in its first week has at most three
finished matches behind it; the archive holds the rest. What is pinned here:

  * a centre row keeps its own source, an archive row is marked `team_results_365` and carries the archive's read
    time - a row with no source is a claim;
  * a match the centre already holds is not counted twice from the archive;
  * a match both hold with different scores keeps the centre's score, and the difference is written into
    `conflicts` instead of being merged away;
  * an archive match after the fixture's kickoff is not history;
  * a match with no score is not a result.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as B  # noqa: E402


# the crosswalk the repo already keeps: ys team id -> 365 competitor id
YSMAP = {'1': 10, '2': 11, '3': 12}


def fixture(home='الأهلي', away='الزمالك', ko='2026-12-05T18:00:00Z'):
    """The fixture whose form block is being built: it has not been played, so it is not its own history."""
    return {'match_key': ko[:10] + '|18:00|ys:1|ys:2', 'kickoff_utc': ko, 'home_ar': home, 'away_ar': away,
            'home_team_id': 1, 'away_team_id': 2, 'status': 'scheduled',
            'competition_ar': 'الدوري المصري'}


def centre_row(home='الأهلي', away='الزمالك', h=2, a=1, ko='2026-11-28T18:00:00Z', away_id=2):
    """A finished match the centre already holds. ys 1 x 2 is the pair the crosswalk maps to 365 10 x 11."""
    return {'match_key': ko[:10] + '|18:00|ys:1|ys:%d' % away_id, 'kickoff_utc': ko, 'home_ar': home,
            'away_ar': away, 'home_team_id': 1, 'away_team_id': away_id, 'status': 'finished',
            'score': {'home': h, 'away': a}, 'competition_ar': 'الدوري المصري'}


def game(gid, home, away, h, a, ko, home_id=10, away_id=11):
    return {'game_id_365': gid, 'kickoff_utc': ko, 'status_text': 'انتهت',
            'home': {'id_365': home_id, 'name_ar': home}, 'away': {'id_365': away_id, 'name_ar': away},
            'score_home': h, 'score_away': a}


class TheArchiveAddsWhatTheCentreNeverHeld(unittest.TestCase):
    def build(self, rows, archive_rows, ysmap=None):
        index, _seen = B.form_centre_material(rows)
        archive = {B.norm('الأهلي'): archive_rows}
        rec = fixture()
        doc = {}
        ok = B.set_form_side_from_centre(doc, rec, 'home', index, computed_at='2026-12-11T00:00:00Z',
                                         archive=archive, archive_meta={'read_at_utc': '2026-12-11T04:35:00Z',
                                                                        'partial': False},
                                         ysmap=YSMAP if ysmap is None else ysmap)
        return ok, doc

    def test_the_block_says_both_sources_and_counts_both(self):
        rows = [fixture(), centre_row()]
        archive = [game(1, 'الأهلي', 'بيراميدز', 1, 0, '2026-11-20T18:00:00Z')]
        ok, doc = self.build(rows, archive)
        self.assertTrue(ok)
        block = doc['form']['home']
        # The block names the sources a reader can check; `source_key` keeps the literal the feed published before,
        # so a consumer that keys on it is not broken by a rename. The rows keep their own source either way.
        self.assertEqual(block['source'], B.S_CENTRE + ' + ' + B.S_ARCHIVE)
        self.assertEqual(block['source_key'], 'match_center+team_results_365')
        self.assertEqual(block['available'], 2)
        self.assertEqual([r['source'] for r in block['last5']], ['match_center', 'team_results_365'])
        self.assertEqual(block['last5'][1]['read_at_utc'], '2026-12-11T04:35:00Z')
        self.assertEqual(block['archive']['rows_from_archive'], 1)

    def test_a_match_the_centre_holds_is_not_counted_twice(self):
        rows = [fixture(), centre_row()]
        archive = [game(1, 'الأهلي', 'الزمالك', 2, 1, '2026-11-28T18:00:00Z')]  # ids 10 x 11 = ys 1 x 2
        ok, doc = self.build(rows, archive)
        block = doc['form']['home']
        self.assertEqual(block['available'], 1)
        self.assertEqual(len(block['last5']), 1)
        self.assertEqual(block['source'], B.S_CENTRE)
        self.assertEqual(block['source_key'], 'match_center')

    def test_a_disagreeing_score_keeps_the_centre_and_records_the_difference(self):
        rows = [fixture(), centre_row()]
        archive = [game(1, 'الأهلي', 'الزمالك', 5, 0, '2026-11-28T18:00:00Z')]
        ok, doc = self.build(rows, archive)
        block = doc['form']['home']
        self.assertEqual(block['last5'][0]['score'], '2-1')
        self.assertEqual(block['conflicts'][0]['kept'], 'centre')
        self.assertEqual(block['conflicts'][0]['archive_score'], '5-0')

    def test_a_match_after_the_kickoff_is_not_history(self):
        rows = [fixture(), centre_row()]
        archive = [game(2, 'الأهلي', 'إنبي', 1, 1, '2026-12-09T18:00:00Z')]
        ok, doc = self.build(rows, archive)
        self.assertEqual(doc['form']['home']['available'], 1)

    def test_a_match_with_no_score_is_not_a_result(self):
        rows = [fixture(), centre_row()]
        g = game(3, 'الأهلي', 'طلائع الجيش', 0, 0, '2026-11-25T18:00:00Z')
        del g['score_home']
        del g['score_away']
        ok, doc = self.build(rows, [g])
        self.assertEqual(doc['form']['home']['available'], 1)

    def test_the_newest_five_are_kept_across_both_sources(self):
        rows = [fixture(), centre_row()]
        archive = [game(i, 'الأهلي', 'خصم %d' % i, 1, 0, '2026-11-%02dT18:00:00Z' % i) for i in range(1, 8)]
        ok, doc = self.build(rows, archive)
        block = doc['form']['home']
        self.assertEqual(len(block['last5']), 5)
        self.assertEqual(block['available'], 8)
        dates = [r['date'] for r in block['last5']]
        self.assertEqual(dates, sorted(dates, reverse=True))


class TheKeyIsAnIdNotASpelling(unittest.TestCase):
    def test_the_same_match_spelled_differently_is_still_one_match(self):
        rows = [fixture(), centre_row()]
        archive = [game(1, 'الاهلى', 'الزمالك', 2, 1, '2026-11-28T18:00:00Z')]
        ok, doc = TheArchiveAddsWhatTheCentreNeverHeld.build(self, rows, archive)
        self.assertEqual(doc['form']['home']['available'], 1)

    def test_a_club_with_no_pair_is_not_counted_and_says_why(self):
        rows = [fixture(), centre_row()]
        archive = [game(1, 'الأهلي', 'الزمالك', 2, 1, '2026-11-28T18:00:00Z')]
        ok, doc = TheArchiveAddsWhatTheCentreNeverHeld.build(self, rows, archive, ysmap={})
        block = doc['form']['home']
        self.assertEqual(block['available'], 1)
        self.assertEqual(block['conflicts'][0]['reason'], 'no_shared_key')

    def test_an_archive_row_matched_by_id_says_so(self):
        rows = [fixture(), centre_row()]
        archive = [game(9, 'الأهلي', 'بيراميدز', 1, 0, '2026-11-20T18:00:00Z', home_id=10, away_id=99)]
        ok, doc = TheArchiveAddsWhatTheCentreNeverHeld.build(self, rows, archive)
        row = [r for r in doc['form']['home']['last5'] if r['source'] == 'team_results_365'][0]
        self.assertEqual(row['matched_by'], 'id')


class AMissingArchiveIsNotAFailure(unittest.TestCase):
    def test_no_file_means_form_from_the_centre_alone(self):
        index, meta = B.load_team_results('/nonexistent/team_results_365.json')
        self.assertEqual(index, {})
        self.assertIsNone(meta)
