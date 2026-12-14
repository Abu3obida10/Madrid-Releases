import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import apply_channel_key_repair as R


class TheRepairToolMintsNoKeyOfItsOwn(unittest.TestCase):
    """Owner 2026-12-07 (parent): this tool runs by hand, outside every workflow, so it must not be able to put the
    retired `date|NA|ys:` shape back. A centre addition asks match_identity for its key, and a row match_identity
    mints no key for is refused and named instead of being given a shape nobody publishes."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for name in ('match_channels.json', 'match_center.json'):
            with open(os.path.join(self.dir, name), 'w', encoding='utf-8') as f:
                json.dump({'schema': 1, 'matches': []}, f)

    def _add(self, status):
        return {'ops': [], 'centre_additions': [{
            'date': '2026-12-08', 'home_team_id': 7866, 'away_team_id': 207873, 'competition_ar': 'الدوري',
            'home_ar': 'أورلاندو', 'away_ar': 'ستيلينبوش', 'status': status}]}

    def test_a_postponed_addition_takes_the_documented_shape(self):
        res = R.apply(self._add('postponed'), self.dir, with_untimed_centre=True)
        self.assertEqual(res['added_keys'], ['postponed|ys:7866|ys:207873'])

    def test_an_untimed_finished_addition_is_refused_not_keyed_date_na(self):
        res = R.apply(self._add('finished'), self.dir, with_untimed_centre=True)
        self.assertEqual(res['added'], 0)
        self.assertEqual(res['added_keys'], [])
        self.assertTrue(res['refused'])
        self.assertIn('no documented key shape', res['refused'][0][1])
        with open(os.path.join(self.dir, 'match_center.json'), encoding='utf-8') as f:
            doc = json.load(f)
        self.assertEqual(doc['matches'], [])
        self.assertNotIn('|NA|', json.dumps(doc))

    def test_the_held_list_names_no_key_shape_rather_than_a_retired_one(self):
        res = R.apply(self._add('finished'), self.dir, with_untimed_centre=False)
        self.assertEqual(res['held'], ['<no documented key shape>'])
