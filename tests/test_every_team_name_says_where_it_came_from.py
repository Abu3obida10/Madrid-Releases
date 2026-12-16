"""Every row that publishes a team name says which file states that name, side by side.

Owner 2026-12-15 (parent 19:56 Cairo): the published centre carried `competition_ar_provenance` on every row and
`team_name_provenance` on none, so "where did this name come from" had no answer.
Owner 2026-12-16 (parent 09:52 Cairo): the first version asked a `from_channels` flag no row carries, so 471 of 872
rows fell through to `carried` - the previous build is not a source. It also passed the served file, which published
no team name at all. Both are pinned here: the source is the file that states the name, and a name no file states is
dropped and counted instead of published.

The six measured cases below are the ones the build produced on 2026-12-16: 471 rows whose two names are exactly the
channels row's, 304 rows where the table decides one side and the channels row the other, 97 rows the table decides
on both sides, one qualifier, and one projected fixture that no channels row covers and whose name comes from the
same team id on another row.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B  # noqa: E402
import check_team_name_provenance as G  # noqa: E402

TABLE = {
    '101745': {'name': 'الأهلي المصري'},
    '102049': {'name': 'الرجاء الرياضي'},
}
CHANNELS = [
    {'match_key': '2026-12-20|16:00|ys:102049|ys:101745', 'home_name_ar': 'الرجاء الرياضي',
     'away_name_ar': 'الأهلي المصري'},
    {'match_key': '2026-12-21|16:00|ys:8636|ys:8699', 'home_name_ar': 'ليفربول', 'away_name_ar': 'كاشيوا ريسول'},
]


def row(**kw):
    base = {'match_key': '2026-12-20|16:00|ys:102049|ys:101745', 'home_ar': 'الرجاء الرياضي',
            'away_ar': 'الأهلي المصري', 'home_team_id': '102049', 'away_team_id': '101745'}
    base.update(kw)
    return base


class TheNameSaysWhereItCameFrom(unittest.TestCase):
    def test_a_decided_name_names_the_table_per_side(self):
        rows = [row()]
        B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS)
        prov = rows[0]['team_name_provenance']
        self.assertEqual(prov['source'], 'team_names')
        self.assertEqual(prov['source_label'], 'data/team_names.json')
        self.assertEqual(prov['sides']['home'], {'source': 'team_names', 'source_label': 'data/team_names.json',
                                                 'team_id': '102049', 'as_decided': 'الرجاء الرياضي'})
        self.assertEqual(prov['sides']['away']['as_decided'], 'الأهلي المصري')

    def test_a_name_only_the_channels_row_states_cites_the_channels_row(self):
        rows = [row(home_ar='ليفربول', away_ar='كاشيوا ريسول', home_team_id='8636', away_team_id='8699',
                    match_key='2026-12-21|16:00|ys:8636|ys:8699')]
        B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS)
        prov = rows[0]['team_name_provenance']
        self.assertEqual(prov['source'], 'match_channels')
        self.assertEqual(prov['sides']['home'], {'source': 'match_channels',
                                                 'source_label': 'match_channels.json', 'as_listed': 'ليفربول'})

    def test_one_side_decided_and_one_side_listed_is_mixed_and_says_which_is_which(self):
        rows = [row(home_ar='ليفربول', away_ar='الأهلي المصري', home_team_id='8636',
                    match_key='2026-12-21|16:00|ys:8636|ys:101745')]
        B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS + [
            {'match_key': '2026-12-21|16:00|ys:8636|ys:101745', 'home_name_ar': 'ليفربول',
             'away_name_ar': 'الأهلي المصري'}])
        prov = rows[0]['team_name_provenance']
        self.assertEqual(prov['source'], 'mixed')
        self.assertEqual(prov['sides']['home']['source'], 'match_channels')
        self.assertEqual(prov['sides']['away']['source'], 'team_names')

    def test_a_qualifier_is_recorded_beside_the_name_it_qualified(self):
        rows = [row(home_ar='ليفربول', away_ar='تشيلي تحت 17', home_team_id='8636', away_team_id='1',
                    match_key='2026-12-21|16:00|ys:8636|ys:1')]
        B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS + [
            {'match_key': '2026-12-21|16:00|ys:8636|ys:1', 'home_name_ar': 'ليفربول',
             'away_name_ar': 'تشيلي'}])
        prov = rows[0]['team_name_provenance']
        self.assertEqual(prov['sides']['away']['source'], 'match_channels')
        self.assertEqual(prov['sides']['away']['as_listed'], 'تشيلي')
        self.assertEqual(prov['sides']['away']['qualified_by'], 'team_display_names')
        self.assertEqual(prov['qualified_by'], 'team_display_names')

    def test_a_projected_fixture_takes_the_name_its_id_is_published_under_elsewhere(self):
        # 8636 / 8699 are ids the table does not decide: their names come off the channels row of the fixture
        # that HAS one, and the projected fixture below has no channels row of its own.
        rows = [{'match_key': '2026-12-21|16:00|ys:8636|ys:8699', 'home_ar': 'ليفربول', 'away_ar': 'كاشيوا ريسول',
                 'home_team_id': '8636', 'away_team_id': '8699'},
                {'match_key': '2027-01-15|NA|ys:8636|ys:8699', 'home_ar': 'ليفربول', 'away_ar': 'كاشيوا ريسول',
                 'home_team_id': '8636', 'away_team_id': '8699'}]
        unnamed = []
        out = B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS, unnamed=unnamed)
        self.assertEqual(unnamed, [])
        self.assertEqual(out['from_another_row'], 2)
        side = rows[1]['team_name_provenance']['sides']['away']
        self.assertEqual(side['source'], 'match_channels')
        self.assertEqual(side['as_listed'], 'كاشيوا ريسول')
        self.assertIn('another row of this build', side['via'])

    def test_a_name_no_file_states_is_dropped_and_counted_not_published(self):
        rows = [{'match_key': '2027-02-01|NA|ys:1|ys:2', 'home_ar': 'فريق مجهول', 'away_ar': 'فريق تاني',
                 'home_team_id': '1', 'away_team_id': '2'}]
        unnamed = []
        out = B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS, unnamed=unnamed)
        self.assertIsNone(rows[0]['home_ar'])
        self.assertIsNone(rows[0]['away_ar'])
        self.assertEqual(out['unnamed'], 2)
        self.assertEqual({u['side'] for u in unnamed}, {'home', 'away'})
        self.assertIn('no file states this name', unnamed[0]['reason'])

    def test_a_row_with_no_name_at_all_gets_no_provenance(self):
        rows = [{'match_key': 'x', 'home_ar': None, 'away_ar': None}]
        B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS)
        self.assertNotIn('team_name_provenance', rows[0])

    def test_the_ids_are_read_out_of_the_key_when_the_row_has_no_id_field(self):
        rows = [{'match_key': '2026-12-20|16:00|ys:102049|ys:101745', 'home_ar': 'الرجاء الرياضي',
                 'away_ar': 'الأهلي المصري'}]
        B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS)
        self.assertEqual(rows[0]['team_name_provenance']['source'], 'team_names')


class TheGuardFailsOnAGap(unittest.TestCase):
    def run_guard(self, doc):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'match_center.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False)
            return G.main(['--path', path])

    def clean_row(self):
        rows = [row()]
        B.mark_team_name_provenance(rows, table=TABLE, channels=CHANNELS)
        return rows[0]

    def test_a_clean_file_passes(self):
        self.assertEqual(0, self.run_guard({'matches': [self.clean_row()]}))

    def test_a_named_side_without_a_source_fails_and_is_named(self):
        bad = self.clean_row()
        bad['team_name_provenance'] = {'source': 'team_names'}
        self.assertEqual(1, self.run_guard({'matches': [bad]}))

    def test_a_row_with_no_name_fails_instead_of_passing(self):
        # the served file on 2026-12-16 was this document: 872 rows and not one team name. The first guard passed it.
        self.assertEqual(1, self.run_guard({'matches': [{'match_key': 'k', 'home_ar': None, 'away_ar': None}]}))

    def test_a_declared_unnamed_row_that_publishes_a_name_fails(self):
        doc = {'matches': [self.clean_row()],
               'team_names_unnamed': [{'match_key': self.clean_row()['match_key'], 'side': 'home'}]}
        self.assertEqual(1, self.run_guard(doc))


if __name__ == '__main__':
    unittest.main()
