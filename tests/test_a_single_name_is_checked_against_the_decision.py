"""An id the file prints once, in a name the table rejected, is the same defect as one printed twice.

The guard's first form compared the file with itself: it needed an id printed with two spellings before it said
anything, so a single row carrying a name `data/team_names.json` had already decided against was invisible.
Measured on the served files on 2026-12-10: 19 team ids print exactly one name and it is not the decision, against
6 ids that print two spellings - the report was the smaller half of the defect.

These tests hold the pass that compares every printed team name with the decision for its id, and hold the pair
test that stays as it was: two spellings of one id and no decision is still DEFECT.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import name_spelling_guard as guard  # noqa: E402


def _write(root, name, doc):
    path = os.path.join(root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)


class ASinglePrintedNameIsChecked(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _write(self.root, os.path.join('data', 'team_names.json'), {'teams': [
            {'id': '9001', 'name': 'شالكة'},           # the channels row below prints شالكه once
            {'id': '9002', 'name': 'وست بروميتش ألبيون'},  # the table row below prints the short form once
            {'id': '9003', 'name': 'النادي'},           # the centre prints exactly this: nothing to say
        ]})
        _write(self.root, 'match_channels.json', {'matches': [
            {'match_key': '2026-12-06|14:30|ys:9001|ys:9700', 'home_name_ar': 'شالكه', 'away_name_ar': 'هامبورغ'}]})
        _write(self.root, 'match_table.json', {'tables': [
            {'rows': [{'ys_team_id': 9002, 'name_ar': 'وست بروميتش'}]},
            # two spellings of one id, and the table has no decision for it: the pair test's own case
            {'rows': [{'ys_team_id': 9004, 'name_ar': 'آروكا'}, {'ys_team_id': 9004, 'name_ar': 'أروكا'}]}]})
        _write(self.root, 'match_center.json', {'matches': [
            {'home_team_id': 9003, 'home_ar': 'النادي', 'away_team_id': 9700, 'away_ar': 'هامبورغ'}]})
        _write(self.root, 'competition_ids_canonical_map.json', {'competitions': []})
        self.verdicts = guard.audit(root=self.root)

    def _kind(self, tid):
        return [v[0] for v in self.verdicts if v[2] == tid]

    def test_one_wrong_spelling_alone_is_unapplied(self):
        self.assertEqual(self._kind('9001'), ['UNAPPLIED'])

    def test_a_short_form_alone_is_unapplied(self):
        # the table prints وست بروميتش and the decision is وست بروميتش ألبيون: different strings, one id, no second row
        self.assertEqual(self._kind('9002'), ['UNAPPLIED'])

    def test_a_name_that_is_the_decision_is_not_reported(self):
        self.assertEqual(self._kind('9003'), [])

    def test_two_spellings_with_no_decision_are_still_a_defect(self):
        self.assertEqual(self._kind('9004'), ['DEFECT'])

    def test_only_a_defect_fails_the_run(self):
        # the 24 UNAPPLIED ids are work already written down somewhere; a run that fails on them is a run nobody reads
        self.assertEqual([v[0] for v in guard.failing(self.verdicts)], ['DEFECT'])
        self.assertEqual(guard.failing([('UNAPPLIED', 'team', '9001', 'شالكة', {'شالكه': 'match_channels.json'})]), [])

    def test_an_id_is_judged_once(self):
        ids = [v[2] for v in self.verdicts]
        self.assertEqual(len(ids), len(set(ids)), ids)


if __name__ == '__main__':
    unittest.main()
