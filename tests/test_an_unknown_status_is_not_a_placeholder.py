"""`unknown` on a live row is a state, not a placeholder somebody forgot to fill.

Owner 2026-12-19 (parent 16:37 Cairo). The live lane writes `status: unknown` when a fixture's kickoff passed and no
source said whether it was played (`live_from_lane.DELAYED_PASSED_REASON`, and the aging pass that reaches a row
nobody reads any more). The feed gate counted that word as a placeholder: measured at 15:16Z, `match_live.json:
placeholder - 113` was 95 `provenance_state: none` plus 9 `status` plus 9 `match_status`. The two status fields are
vocabularies - the same rule the centre's spec already carries for `status`, `score` and `goals_witness`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import validate_feeds as V  # noqa: E402


class AStateIsNotAPlaceholder(unittest.TestCase):
    def test_the_live_file_declares_its_status_fields_as_vocabularies(self):
        spec = V.SPECS['match_live.json']
        self.assertIn('status', spec.get('enum') or ())
        self.assertIn('match_status', spec.get('enum') or ())

    def _run(self, row):
        res = {'errors': [], 'warnings': [], 'metrics': []}
        V.check_text_hygiene(res, [('k', row)], V.SPECS['match_live.json'])
        ph = [e for e in res['errors'] if e.get('check') == 'placeholder']
        pn = [w for w in res['warnings'] if w.get('check') == 'provenance_none_n']
        return (ph[0]['count'] if ph else 0), (pn[0]['count'] if pn else 0)

    def _placeholder(self, row):
        return self._run(row)[0]

    def test_an_unknown_status_is_not_counted(self):
        self.assertEqual(self._placeholder({'match_key': 'k', 'status': 'unknown',
                                            'match_status': 'unknown',
                                            'kickoff_utc': '2026-12-19T11:00:00Z'}), 0)

    def test_a_real_placeholder_beside_it_is_still_counted(self):
        self.assertEqual(self._placeholder({'match_key': 'k', 'status': 'unknown',
                                            'stadium_ar': 'غير معروف'}), 1)

    def test_provenance_none_leaves_the_placeholder_count_and_keeps_its_own(self):
        # «ماينفعش رقم يختفي لما نصلّح تعريفه. ينتقل لعدّاد تاني، مش يتمسح» - owner 2026-12-19 (parent 17:23)
        ph, pn = self._run({'match_key': 'k', 'provenance_state': 'none'})
        self.assertEqual(ph, 0)
        self.assertEqual(pn, 1)

    def test_the_two_counters_are_not_the_same_question(self):
        ph, pn = self._run({'match_key': 'k', 'provenance_state': 'none', 'stadium_ar': 'غير معروف'})
        self.assertEqual((ph, pn), (1, 1))


if __name__ == '__main__':
    unittest.main()
