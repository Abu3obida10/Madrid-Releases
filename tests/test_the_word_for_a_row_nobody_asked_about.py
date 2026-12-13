"""A row with no match id says `never_attempted`, and no builder still writes the old token.

Owner 2026-12-13: `diff3` moved the centre and `published_state.py` to `never_attempted`. `build_match_stats.py`
kept writing `not_attempted` through `say_why_there_is_no_id`, so the served `match_stats.json` carried 2 rows on
the old token while the centre and the details index carried none - and every rebuild from that file could add
more. One word, one writer.
"""

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_stats as stats  # noqa: E402


class TheWordForARowNobodyAskedAbout(unittest.TestCase):
    def test_a_row_with_no_attempt_says_never_attempted(self):
        entry = {}
        word = stats.say_why_there_is_no_id(entry, None, None)
        self.assertEqual('never_attempted', word)
        self.assertEqual('never_attempted', entry.get('id_absent'))
        self.assertEqual('never_attempted', entry.get('state'))

    def test_a_row_the_source_answered_still_says_no_fotmob_id(self):
        entry = {}
        word = stats.say_why_there_is_no_id(entry, None, {'status': 'no_team_ids',
                                                         'attempted_at_utc': '2026-12-10T00:00:00Z'})
        self.assertEqual('no_fotmob_id', word)
        self.assertEqual('no_team_ids', entry.get('id_absent'))


class NoBuilderWritesTheOldToken(unittest.TestCase):
    """Only the builders. `published_state.py` keeps the legacy token in its translation table on purpose, and
    `guard_commentator_attempts.py` counts the rows that still carry it - reading the old word is not writing it."""

    def test_no_builder_emits_not_attempted_as_a_value(self):
        offenders = []
        for name in sorted(os.listdir(os.path.join(ROOT, 'scripts'))):
            if not (name.endswith('.py') and name.startswith('build_')):
                continue
            path = os.path.join(ROOT, 'scripts', name)
            with open(path, encoding='utf-8') as handle:
                for number, line in enumerate(handle, 1):
                    if 'never_attempted' in line:
                        continue
                    if re.search(r'''(['"])not_attempted\1''', line) and not line.strip().startswith('#'):
                        offenders.append('%s:%d' % (name, number))
        self.assertEqual([], offenders, 'these still write the old token: %s' % ', '.join(offenders))


if __name__ == '__main__':
    unittest.main()
