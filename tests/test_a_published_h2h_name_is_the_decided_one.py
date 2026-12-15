"""A head-to-head row prints the name the repo decided for its team id.

Measured on the served file 2026-12-14: 45 team ids printed 909 times under a name `data/team_names.json` had
decided against - «فرايبورغ» for 8358 where the table says «فرايبورج», «مان سيتي» for 8456 where it says
«مانشستر سيتي», «دورتموند» for 9789 where it says «بوروسيا دورتموند». This builder read `crests_by_id.json` and
`team_crests.json` and nothing else, so the same club was named one way on the card and another way in the head to
head block beside it.

The id is on every meeting row, so the decision is read by id and no name is matched to a club.
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_h2h as h2h  # noqa: E402
import team_names  # noqa: E402

TABLE = {'8456': {'id': '8456', 'name': 'مانشستر سيتي'},
         '8358': {'id': '8358', 'name': 'فرايبورج'}}


def _apply(fixtures, table=TABLE):
    real = team_names.load
    team_names.load = lambda path=None: table
    try:
        return h2h.apply_decided_names(fixtures)
    finally:
        team_names.load = real


class ARowTakesTheDecidedName(unittest.TestCase):
    def test_a_meeting_row_takes_the_decided_name_and_keeps_the_one_it_had(self):
        fixtures = [{'match_key': '2026-12-01|18:00|ys:8456|ys:8358',
                     'matches': [{'home_id': '8456', 'away_id': '8358',
                                  'home_ar': 'مان سيتي', 'away_ar': 'فرايبورغ'}]}]
        report = _apply(fixtures)
        row = fixtures[0]['matches'][0]
        self.assertEqual(row['home_ar'], 'مانشستر سيتي')
        self.assertEqual(row['home_ar_renamed_from'], 'مان سيتي')
        self.assertEqual(row['away_ar'], 'فرايبورج')
        self.assertEqual(row['away_ar_renamed_from'], 'فرايبورغ')
        self.assertEqual(row['home_ar_source'], 'team_names')
        # the other side may already have been settled by the correction table before the decision is read; what has
        # to hold is that both sides end on the decided name, and that each move is counted by the pass that made it
        self.assertEqual(report['renamed'] + report['corrected'], 2)

    def test_a_second_run_writes_nothing(self):
        fixtures = [{'match_key': 'k', 'matches': [{'home_id': '8456', 'away_id': '8358',
                                                    'home_ar': 'مان سيتي', 'away_ar': 'فرايبورغ'}]}]
        _apply(fixtures)
        report = _apply(fixtures)
        self.assertEqual(report['renamed'], 0, 'the pass is not idempotent: it renamed a name it had just written')

    def test_an_id_the_table_does_not_decide_is_left_alone(self):
        fixtures = [{'match_key': 'k', 'matches': [{'home_id': '999999', 'away_id': '8358',
                                                    'home_ar': 'نادٍ بلا قرار', 'away_ar': 'فرايبورغ'}]}]
        _apply(fixtures)
        self.assertEqual(fixtures[0]['matches'][0]['home_ar'], 'نادٍ بلا قرار')

    def test_a_youth_fixture_carries_the_age_marker_once(self):
        fixtures = [{'match_key': 'k', 'matches': [{'home_id': '1', 'away_id': '2',
                                                    'home_ar': 'إيطاليا', 'away_ar': 'البرازيل',
                                                    'league_ar': 'كأس العالم تحت 17 (المجموعة K)'}]}]
        report = _apply(fixtures, table={})
        row = fixtures[0]['matches'][0]
        self.assertEqual(row['home_ar'], 'إيطاليا تحت 17')
        self.assertEqual(row['away_ar'], 'البرازيل تحت 17')
        self.assertEqual(report['age_marked'], 2)
        # a name the source already marked keeps its own spelling, and a second run adds nothing
        again = _apply(fixtures, table={})
        self.assertEqual(again['age_marked'], 0)
        self.assertEqual(fixtures[0]['matches'][0]['home_ar'], 'إيطاليا تحت 17')


class TheServedFileCarriesTheDecision(unittest.TestCase):
    def test_no_meeting_row_prints_a_name_the_table_decided_against(self):
        with open(os.path.join(ROOT, 'match_h2h.json'), encoding='utf-8') as f:
            doc = json.load(f)
        decided = team_names.load()
        off = []
        for v in doc.get('fixtures') or []:
            for m in v.get('matches') or []:
                for idf, nmf in (('home_id', 'home_ar'), ('away_id', 'away_ar')):
                    want = (decided.get(str(m.get(idf) or '')) or {}).get('name')
                    if want and m.get(nmf) and m[nmf] != want:
                        off.append((m.get(idf), want, m[nmf]))
        self.assertTrue(doc.get('fixtures'), 'the served file holds no fixtures, so this test would check nothing')
        self.assertEqual(off[:5], [], '%d meeting row(s) print a name the table decided against' % len(off))

    def test_the_served_file_records_that_the_pass_ran(self):
        """A file that applied the names says so, in the field a reader looks at.

        2026-12-15 (parent): the pass applied 222 names on a build and the file carried it only in `counts.names`,
        while `names_applied_at` - the field the builder writes when the pass runs - was empty, because it was only
        written under `--names-only`. A reader of the stamp saw a file nobody had named; a reader of the counter saw
        a finished job. Two fields for one fact, and no way to tell which was lying. `counts.names` is accepted here
        for a file built before the stamp moved onto the normal path; the stamp is what the builder writes now.
        """
        with open(os.path.join(ROOT, 'match_h2h.json'), encoding='utf-8') as f:
            doc = json.load(f)
        ran = doc.get('names_applied_at') or (doc.get('counts') or {}).get('names')
        self.assertTrue(ran, 'the served file carries no record that the decided-name pass ran on it')


if __name__ == '__main__':
    unittest.main()
