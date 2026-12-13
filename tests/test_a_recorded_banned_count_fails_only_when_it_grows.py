"""A recorded number of banned-host references for one file, and a red light when it grows.

Owner rule 2026-12-12: FotMob stays banned as a new data source, and no fotmob link or image in a published file may
be deleted or replaced. The feed gate's `source_banned` check sat on the wrong side of that meeting - it failed
`match_details/index.json` for 58 references the owner forbids deleting, so the only way to clear it was to break the
other rule.

The gate now learns the recorded number for that one file and fails when it goes above it. Both directions are
asserted here: the recorded debt passes, one more reference does not, and a different file is judged exactly as it was
before - a baseline that leaked into every file would be a gate that stopped looking.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from feed_gate import validate_feeds as gate  # noqa: E402

BANNED_URL = 'https://www.fotmob.com/match/123'
BASELINED = 'match_details/index.json'


def row_with_a_banned_reference():
    return [('2026-12-12|20:00|a|b',
             {'referee_latin_provenance': {'source_url': BANNED_URL, 'source': 'fotmob'}})]


class TheRecordedNumber(unittest.TestCase):

    def setUp(self):
        self.calls = []
        self._real = gate.add_error
        gate.add_error = lambda res, check, count, detail, sample=None, blocking=None: self.calls.append(
            (check, count))
        # Owner 2026-12-13: the shipped policy bans no host, so check_source_banned can find nothing and this
        # file's two directions - the recorded number passes, one more does not - would both read empty. The host
        # is armed for the length of the test so the ratchet itself stays exercised; what the shipped policy says
        # is asserted in tests/test_source_policy.py, on the real constant.
        self._shipped_hosts = gate.publish_guard.BANNED_HOSTS
        gate.publish_guard.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        gate.add_error = self._real
        gate.publish_guard.BANNED_HOSTS = self._shipped_hosts

    def test_the_baseline_is_loaded_and_names_one_file(self):
        self.assertEqual(list(gate.SOURCE_BANNED_BASELINE), [BASELINED],
                         'the exception is for one file; a second name here is a wider rule than the owner agreed')
        self.assertGreater(gate.SOURCE_BANNED_BASELINE[BASELINED], 0,
                           'a baseline of zero would mean the number was never measured')

    def test_the_recorded_number_passes(self):
        gate.check_source_banned({}, row_with_a_banned_reference(), {'file_name': BASELINED})
        self.assertEqual(self.calls, [], 'the recorded references are kept, not failed')

    def test_a_different_file_is_still_judged(self):
        gate.check_source_banned({}, row_with_a_banned_reference(), {'file_name': 'match_center.json'})
        self.assertEqual([c[0] for c in self.calls], ['source_banned'],
                         'the baseline may not reach a file it does not name')

    def test_the_check_still_fires_for_the_baselined_file_when_it_grows(self):
        """Driven past the recorded number with the real check, not by trusting the comparison."""
        rows = [('k%d' % i, {'referee_latin_provenance': {'source_url': BANNED_URL, 'source': 'fotmob'}})
                for i in range(gate.SOURCE_BANNED_BASELINE[BASELINED] + 1)]
        gate.check_source_banned({}, rows, {'file_name': BASELINED})
        self.assertEqual([c[0] for c in self.calls], ['source_banned'])
        self.assertEqual(self.calls[0][1], len(rows))


if __name__ == '__main__':
    unittest.main()
