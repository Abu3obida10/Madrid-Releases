"""A match with no announced kickoff is still a match, and a row with no time has to say why.

Owner 2026-12-07 (parent): a postponed fixture keyed `2026-12-05|NA|...` left the centre when the hold-out rule took
every row whose key carries no time. A postponed match that leaves the centre does not show as postponed in the app, it
simply disappears, and the user looking for a match he knows is postponed finds nothing.

Owner 2026-12-07 (parent, second decision): a finished fixture can be in the same position. Two rows arrived whose site
page pairs the wrong clubs and prints no kickoff at all; the user is better served seeing بلاك بولز v اتحاد العاصمة 2-3
with no time than not seeing it. So the rule names two unknown-time states rather than loosening the time requirement:

  postponed             the fixture is not being played as scheduled, time unknown
  kickoff_time_unknown  the fixture was played and the time was never published

A row whose key carries no time must name one of those two, and kickoff_time_unknown is a required field on it, so a
bare no-time key still fails exactly as hard as before. The second state is allowed on exactly the two rows named below:
a third row needs a decision, not a test edit, and test_only_the_named_rows_use_the_finished_state is what says so.
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
ROWS = DOC.get('matches') or []
TIME = re.compile(r'^\d{1,2}:\d{2}$')

# The finished arm of the rule has no legitimate instances. The two rows it was opened for on 2026-12-07 were
# duplicates of fixtures the centre already carried on 2026-12-06 with real kickoffs, scores and canon, so the owner
# removed them. The state stays in the rule and in the gate, because the failure mode it guards is real: a finished
# match whose kickoff was never published must not be silently dropped. An empty set here is the honest statement that
# nothing currently needs the excuse, and a new row still needs a decision, not an edit to this file.
NAMED_FINISHED_UNKNOWN_TIME = set()


def key_time(row):
    parts = str(row.get('match_key') or '').split('|')
    return parts[1].strip() if len(parts) >= 2 else ''


def unknown_time_state(row):
    """Which of the three named states this row claims, or None when it claims none.

    Owner 2026-12-08 (parent): a third state joined the two. A fixture whose kickoff the organiser has not announced
    is not a played row that lost its time and not a postponement; it is ahead of us with no time published yet, and
    it says so in kickoff_state.
    """
    if row.get('kickoff_time_unknown') is not True:
        return None
    if str(row.get('kickoff_state') or '') == 'not_announced':
        return 'not_announced'
    return 'postponed' if (row.get('status') or '') == 'postponed' else 'kickoff_time_unknown'


class Holdout(unittest.TestCase):
    def test_no_published_row_carries_a_key_without_a_time_unless_it_names_a_state(self):
        bad = [(r.get('match_key'), r.get('status')) for r in ROWS
               if not TIME.match(key_time(r)) and unknown_time_state(r) is None]
        self.assertEqual(bad, [])

    def test_a_published_row_without_a_time_says_so(self):
        bad = [r.get('match_key') for r in ROWS
               if not TIME.match(key_time(r)) and not r.get('kickoff_time_unknown')]
        self.assertEqual(bad, [])

    def test_an_unknown_time_carries_no_invented_kickoff(self):
        bad = [(r.get('match_key'), r.get('kickoff_utc')) for r in ROWS
               if r.get('kickoff_time_unknown') and r.get('kickoff_utc')]
        self.assertEqual(bad, [])

    def test_the_postponed_orlando_row_is_published(self):
        hit = [r for r in ROWS if 'had607ef5' in str(r.get('match_key'))
               or any('had607ef5' in str(k) for k in (r.get('legacy_keys') or []))]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].get('status'), 'postponed')
        self.assertTrue(hit[0].get('kickoff_time_unknown'))
        # Owner 2026-12-07 (parent): the row keeps its place and its state, and the key it publishes is the
        # documented postponed shape rather than the hash fallback with NA where the time goes. Found by the old
        # key on legacy_keys, so the rule is unchanged and only the lookup follows the row.
        self.assertEqual(hit[0].get('match_key'), 'postponed|ys:7866|ys:207873')

    def test_only_the_named_rows_use_the_finished_state(self):
        got = {r.get('match_key') for r in ROWS if unknown_time_state(r) == 'kickoff_time_unknown'}
        self.assertEqual(got, NAMED_FINISHED_UNKNOWN_TIME)

    def test_a_finished_row_in_that_state_carries_its_score(self):
        bad = [r.get('match_key') for r in ROWS
               if unknown_time_state(r) == 'kickoff_time_unknown'
               and (r.get('score_home') is None or r.get('score_away') is None)]
        self.assertEqual(bad, [])

    def test_a_not_announced_row_is_ahead_of_us_and_says_why(self):
        rows = [r for r in ROWS if unknown_time_state(r) == 'not_announced']
        self.assertTrue(rows, 'no not_announced row in the published centre')
        for r in rows:
            self.assertEqual((r.get('status') or ''), 'not_started', r.get('match_key'))
            self.assertTrue(str(r.get('kickoff_reason_ar') or '').strip(), r.get('match_key'))
            self.assertIsNone(r.get('kickoff_utc'), r.get('match_key'))

    def test_every_held_key_really_has_no_time(self):
        bad = [h.get('match_key') for h in DOC.get('held') or [] if TIME.match(
            (str(h.get('match_key') or '').split('|') + ['', ''])[1].strip())]
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
