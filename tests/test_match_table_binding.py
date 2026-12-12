import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_table as tables


class TableBinding(unittest.TestCase):
    def test_known_league_id_wins_over_another_tables_matching_name(self):
        by_id = {'47': {'league_name_ar': 'اسم قديم'}, '48': {'league_name_ar': 'اسم جديد'}}
        self.assertEqual(tables.rebuild_league_id('اسم جديد', {'league_id': 47}, by_id),
                         ('47', 'league_id'))

    def test_name_fallback_requires_unique_match_and_no_known_id(self):
        by_id = {'47': {'league_name_ar': 'الدوري الإنجليزي'}}
        self.assertEqual(tables.rebuild_league_id('الدوري الإنجليزي', {}, by_id), ('47', 'name'))
        self.assertEqual(tables.rebuild_league_id('الدوري الإنجليزي', {'league_id': '99'}, by_id),
                         (None, 'league_id_not_published'))
        by_id['48'] = dict(by_id['47'])
        self.assertEqual(tables.rebuild_league_id('الدوري الإنجليزي', {}, by_id),
                         (None, 'ambiguous_name'))

    def test_365_source_binding_uses_ids_before_names(self):
        held = {'source_competition_id': 7, 'source_competition_name': 'الدوري الإنجليزي'}
        with patch.object(tables, 'pick', side_effect=AssertionError('name lookup on ID path')):
            self.assertEqual(tables.competition_binding('اسم مختلف', {}, held, {})[0:3],
                             ('7', 'الدوري الإنجليزي', 'source_competition_id'))
            self.assertEqual(tables.competition_binding('اسم مختلف', {}, held,
                             {'competition_id': 8, 'name_365': 'اسم موثّق'})[0:3],
                             ('8', 'اسم موثّق', 'link'))

    def test_365_source_binding_labels_name_fallback_and_reason(self):
        with patch.object(tables, 'pick', return_value=('7', 'الدوري الإنجليزي')):
            cid, _, method, reason = tables.competition_binding('الدوري الإنجليزي', {}, None, {})
        self.assertEqual((cid, method), ('7', 'name'))
        self.assertIn('no recorded 365 competition id', reason)
