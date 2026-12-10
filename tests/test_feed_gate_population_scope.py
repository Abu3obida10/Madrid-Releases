"""The population rule is about results, not about rows.

"«صف لسه ما بدأش ماتش ميقدرش يكون ناقصه نتيجة» صح تمامًا — لفحوصات النتيجة. بس هي
بتتطبق على كل الفحوصات، وده الغلط." A missing crest, a dash where a value belongs, a kickoff that names its
sources and not its zone are defects before the whistle exactly as after it. `match_center.json` declares
`population: kickoff_passed`, and until now that narrowed the rows handed to every check, so 401 of 699 served
rows were never examined by anything.

This file pins both halves of the split:

    a check whose subject is a result (a score, a clock, a goal) reads the kickoff_passed population;
    every other check reads every row in the file.

The instrument is a spy on the two dispatch paths, because the defect was in the dispatch: a test that only
looked at findings would pass on a quiet night whatever the dispatch did.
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

FUTURE_KEY = '2027-01-20|18:00|ys:9001|ys:9002'
PAST_KEY = '2026-12-08|20:00|ys:8654|ys:8549'


def gate(tmp, only='match_center.json'):
    health = os.path.join(tmp, 'health', 'health.json')
    os.makedirs(os.path.join(tmp, 'health'), exist_ok=True)
    V.main(['--dir', tmp, '--health', health,
            '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
            '--history', os.path.join(tmp, 'health', 'history.json'),
            '--no-http', '--quiet', '--only', only])
    with open(health, encoding='utf-8') as fh:
        doc = json.load(fh)
    return doc['files']['match_center.json']


def row(key, kickoff_utc, **over):
    out = {'match_key': key, 'date': key[:10], 'kickoff_utc': kickoff_utc,
           'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
           'status': 'not_started'}
    out.update(over)
    return out


def centre(tmp, rows):
    with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
        json.dump({'schema': 'match_center/1',
                   'updated_at': V.now_utc().strftime('%Y-%m-%dT%H:%M:%SZ'),
                   'matches': rows}, fh, ensure_ascii=False)


def counts(res):
    return ({e['check']: e.get('count') for e in res['errors']},
            {w['check']: w.get('count') for w in res['warnings']})


class PopulationScope(unittest.TestCase):
    def test_a_row_before_its_kickoff_is_still_checked_for_fields(self):
        """A dash standing in for a value is an error on a fixture that has not started."""
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [row(PAST_KEY, '2026-12-07T18:00:00Z', stadium_ar='استاد القاهرة'),
                         row(FUTURE_KEY, '2027-01-20T16:00:00Z', stadium_ar='—')])
            errs, _ = counts(gate(tmp))
            self.assertEqual(errs.get('dash'), 1,
                             'a rendered field holding only a dash is the same defect before the kickoff')
            self.assertIn(FUTURE_KEY, json.dumps(gate(tmp)))

    def test_a_result_check_does_not_read_rows_before_their_kickoff(self):
        """The population stays where it belongs: the checks whose subject is a result."""
        seen = {}
        orig_hygiene, orig_score = V.check_text_hygiene, V.check_score_read

        def hygiene(res, rows, spec):
            seen['hygiene'] = [k for k, _ in rows]
            return orig_hygiene(res, rows, spec)

        def score(res, rows, ctx):
            seen['score'] = [k for k, _ in rows]
            return orig_score(res, rows, ctx)

        # the dispatch keys on the check's name, which is also how BLOCKING/REPORTING classify a finding, so the
        # spy has to keep the name it stands in for
        score.__name__ = orig_score.__name__

        V.check_text_hygiene = hygiene
        V.CUSTOM['match_center.json'] = [score if fn is orig_score else fn
                                         for fn in V.CUSTOM['match_center.json']]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                centre(tmp, [row(PAST_KEY, '2026-12-07T18:00:00Z'),
                             row(FUTURE_KEY, '2027-01-20T16:00:00Z')])
                res = gate(tmp)
        finally:
            V.check_text_hygiene = orig_hygiene
            V.CUSTOM['match_center.json'] = [orig_score if fn is score else fn
                                             for fn in V.CUSTOM['match_center.json']]
        self.assertIn(FUTURE_KEY, seen['hygiene'], 'a field check has to see every row')
        self.assertNotIn(FUTURE_KEY, seen['score'], 'a result check must not accuse a match that has not started')
        self.assertIn(PAST_KEY, seen['score'], 'and it still sees the rows it is about')
        self.assertEqual(res['population']['kept'], 1)
        self.assertEqual(res['population']['dropped'], 1)
        self.assertEqual(res['population']['field_checks_over'], 2)

    def test_every_gated_name_is_a_check_that_exists(self):
        """A misspelt name would quietly hand a result check every row: the gate gets louder, not blinder, but
        the split stops being the one that was decided."""
        missing = [n for n in V.KICKOFF_PASSED_ONLY if not callable(getattr(V, n, None))]
        self.assertEqual(missing, [])
        gated = {fn.__name__ for fn in V.CUSTOM.get('match_center.json', [])} & V.KICKOFF_PASSED_ONLY
        self.assertEqual(gated, {'check_score_read', 'check_score_provenance'},
                         'the two result checks this file runs through CUSTOM are the ones gated')


if __name__ == '__main__':
    unittest.main()
