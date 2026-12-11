#!/usr/bin/env python3
"""Every file in match_details/ is either reachable from a centre key, a rekey, or out of scope - and nothing else.

2026-12-11 (parent): 648 of 1,454 files carry a key match_center does not have, and 647 of those are inside the
centre's own date range - not old history. The app opens a match from the centre, so a file with a key the centre
does not carry cannot be opened at all. Two different things wear that number: the same fixture under another key
(needs moving, with rekeyed_from recorded) and a fixture the centre does not carry by rule. The number to drive to
zero is `unexplained`, not `orphan`, because the second kind is explained.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_details_feed as B  # noqa: E402


class TheFilesAndTheKeys(unittest.TestCase):
    def _doc(self, tmp, name, mk, home, away):
        with open(os.path.join(tmp, name), 'w', encoding='utf-8') as fh:
            json.dump({'match_key': mk, 'home_ar': home, 'away_ar': away}, fh, ensure_ascii=False)

    def test_a_file_under_another_key_for_the_same_fixture_is_a_rekey(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._doc(tmp, 'a.json', '2026-12-01|18:00|h1|h2', 'الأهلي', 'الزمالك')
            rows = {'2026-12-01|18:00|ys:1|ys:2': {'home_ar': 'الأهلي', 'away_ar': 'الزمالك'}}
            got = B.details_reachability(rows, {'2026-12-01|18:00|ys:1|ys:2'}, tmp)
            self.assertEqual((got['rekey'], got['unexplained']), (1, 0))
            self.assertEqual(got['rekey_examples'][0]['to'], '2026-12-01|18:00|ys:1|ys:2')

    def test_a_fixture_the_centre_does_not_carry_is_out_of_scope_not_a_defect(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._doc(tmp, 'a.json', '2026-12-01|20:00|h1|h2', 'كرواتيا', 'أوروغواي')
            got = B.details_reachability({}, set(), tmp)
            self.assertEqual((got['out_of_scope'], got['unexplained']), (1, 0))

    def test_a_reachable_file_is_counted_once_and_index_json_is_not_a_match_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._doc(tmp, 'a.json', '2026-12-01|18:00|ys:1|ys:2', 'الأهلي', 'الزمالك')
            self._doc(tmp, 'index.json', '2026-12-01|18:00|ys:9|ys:9', 'x', 'y')
            got = B.details_reachability({}, {'2026-12-01|18:00|ys:1|ys:2'}, tmp)
            self.assertEqual(got['details_files'], 1)
            self.assertEqual(got['reachable'], 1)
            self.assertEqual(got['rows_looked_at'], got['details_files'])


if __name__ == '__main__':
    unittest.main()
