"""Two classifications and one silence.



  "`none` مش placeholder. `none` قيمة معناها «مفيش شاهد» ... بس متشيلهوش من العدّاد - انقله لعدّاد باسمه."

  "أي فحص فيه أرضية (minimum rows) لازم يبلّغ لو الصفوف أقل من الأرضية، مش يخرج ساكت. السكوت في فحص ادّعاء
   إنه فحص."

Both are pinned here against a real gate run, because both defects were invisible in a green health.json: a
`none` read as a placeholder made 104 rows look like a hole in a field, and a floor that returned early made a
check that had examined nothing look like a check that found nothing.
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


def gate(tmp, only='match_center.json'):
    health = os.path.join(tmp, 'health', 'health.json')
    os.makedirs(os.path.join(tmp, 'health'), exist_ok=True)
    V.main(['--dir', tmp, '--health', health,
            '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
            '--history', os.path.join(tmp, 'health', 'history.json'),
            '--no-http', '--quiet', '--only', only])
    with open(health, encoding='utf-8') as fh:
        return json.load(fh)['files']['match_center.json']


def centre(tmp, rows):
    with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
        json.dump({'schema': 'match_center/1',
                   'updated_at': V.now_utc().strftime('%Y-%m-%dT%H:%M:%SZ'),
                   'matches': rows}, fh, ensure_ascii=False)


def row(**over):
    out = {'match_key': KEY, 'date': '2026-12-08', 'kickoff_utc': '2026-12-07T18:00:00Z',
           'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
           'status': 'not_started'}
    out.update(over)
    return out


def counts(res):
    return ({e['check']: e.get('count') for e in res['errors']},
            {w['check']: w.get('count') for w in res['warnings']})


class WitnessAndFloor(unittest.TestCase):
    def test_none_in_a_witness_is_a_counter_not_a_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [row(round_ar_provenance={'witness': 'none'},
                             referee_ar_provenance={'witness': 'none'})])
            errs, warns = counts(gate(tmp))
        self.assertNotIn('placeholder', errs, 'a witness that says nobody saw it is not a placeholder')
        self.assertEqual(warns.get('round_ar_without_a_witness'), 1)
        self.assertEqual(warns.get('referee_ar_without_a_witness'), 1)

    def test_a_placeholder_word_in_a_witness_is_still_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [row(round_ar_provenance={'witness': 'TBD'})])
            errs, _ = counts(gate(tmp))
        self.assertEqual(errs.get('placeholder'), 1, 'the exemption is for `none`, not for the witness field')

    def test_a_check_that_did_not_run_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [row()])
            res = gate(tmp)
        floor = [w for w in res['warnings'] if w['check'] == 'floor_not_met']
        self.assertEqual(len(floor), 1, 'a check below its floor reported nothing, which reads as a pass')
        self.assertIn('clock_zone_coverage', floor[0]['detail'])

    def test_a_prose_field_may_use_a_dash(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [row(kickoff_reason_ar='الوقت مش متغيّر: 20:00 القاهرة — 18:00 UTC')])
            errs, warns = counts(gate(tmp))
        self.assertNotIn('dash', errs, 'a dash inside an Arabic sentence is punctuation, not a missing value')
        self.assertEqual(warns.get('dash_in_prose'), 1)

    def test_a_dash_standing_alone_in_a_rendered_field_is_still_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [row(stadium_ar='—')])
            errs, _ = counts(gate(tmp))
        self.assertEqual(errs.get('dash'), 1)


if __name__ == '__main__':
    unittest.main()
