"""A check whose input is not there says so, instead of returning green.

"فحص بيرجع أخضر لأنه مشافش حاجة، مش لأنه فحص ولقى كل حاجة تمام. والفرق بين الاتنين هو
الفرق بين أمان وكدب."

`check_crest_coverage` returned immediately when no crest file was loaded, and the loader swallowed the reason, so a
missing file, an unreadable file and a file with no teams all looked the same from inside the check: nothing. Each
now names itself, and the check that could not run is the thing the health line says.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

KEY = '2026-12-08|20:00|ys:8654|ys:8549'


def gate(tmp):
    health = os.path.join(tmp, 'health', 'health.json')
    os.makedirs(os.path.join(tmp, 'health'), exist_ok=True)
    V.main(['--dir', tmp, '--health', health,
            '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
            '--history', os.path.join(tmp, 'health', 'history.json'),
            '--no-http', '--quiet', '--only', 'match_center.json'])
    with open(health, encoding='utf-8') as fh:
        return json.load(fh)['files']['match_center.json']


def write_centre(tmp):
    row = {'match_key': KEY, 'date': '2026-12-08', 'kickoff_utc': '2026-12-07T18:00:00Z',
           'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
           'home_team_id': '8654', 'away_team_id': '8549', 'status': 'not_started'}
    with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
        json.dump({'schema': 'match_center/1',
                   'updated_at': V.now_utc().strftime('%Y-%m-%dT%H:%M:%SZ'),
                   'matches': [row]}, fh, ensure_ascii=False)


def missing_inputs(res):
    return [w for w in res['warnings'] if w['check'] == 'input_missing']


class TheInputThatWasNotThere(unittest.TestCase):
    def test_no_crest_file_is_named_not_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_centre(tmp)
            res = gate(tmp)
        said = missing_inputs(res)
        self.assertEqual(len(said), 1)
        self.assertIn('crest coverage', said[0]['detail'])
        self.assertIn('missing', said[0]['detail'])

    def test_an_unreadable_crest_file_is_a_different_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_centre(tmp)
            with open(os.path.join(tmp, 'crests_by_id.json'), 'w', encoding='utf-8') as fh:
                fh.write('{not json')
            res = gate(tmp)
        said = missing_inputs(res)
        self.assertEqual(len(said), 1)
        self.assertIn('unreadable', said[0]['detail'])

    def test_an_empty_crest_file_is_a_third_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_centre(tmp)
            with open(os.path.join(tmp, 'crests_by_id.json'), 'w', encoding='utf-8') as fh:
                json.dump({'teams': []}, fh)
            res = gate(tmp)
        said = missing_inputs(res)
        self.assertEqual(len(said), 1)
        self.assertIn('empty', said[0]['detail'])

    def test_a_loaded_crest_file_lets_the_check_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_centre(tmp)
            with open(os.path.join(tmp, 'crests_by_id.json'), 'w', encoding='utf-8') as fh:
                json.dump({'teams': [{'ys_team_id': '8654', 'crest': 'x'}]}, fh)
            res = gate(tmp)
        self.assertEqual(missing_inputs(res), [], 'the input was there, so there is nothing to excuse')
        metrics = {k: v.get('count') for k, v in (res.get('metrics') or {}).items()}
        self.assertEqual(metrics.get('crest_missing_for_team_id'), 1, '8549 has no crest row and the check saw it')


if __name__ == '__main__':
    unittest.main()
