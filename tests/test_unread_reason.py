"""Why a fixture has no page: one code per row, from the reader's own record.

Owner 2026-12-09 (parent 13:59): 151 rows said `not_probed` and nothing said why, so "the source has no page for
this match" and "a page exists for another match of one club" read the same. Measured that day: 62 rows had no
slug naming either club, 83 had a page naming one club only, 2 had a page naming both clubs with a different
kickoff, and 4 recovered (2 by the aux-block fix, 2 by a re-read).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402

REC = {'match_key': '2026-12-13|15:15|ys:9783|ys:8315', 'home_ar': 'لاكورونيا', 'away_ar': 'أتلتيك بلباو',
       'kickoff_utc': '2026-12-13T15:15:00Z', 'status': 'not_started', 'competition_full_ar': 'الدوري الإسباني'}


class TheCodeComesFromTheReadersRecord(unittest.TestCase):
    def test_an_empty_record_says_which_of_the_two_it_is(self):
        """An empty read record is not proof that the page is absent.

        2026-12-11: the reader stopped answering `no_page_for_fixture` for an empty record, because an empty
        record is not evidence of anything. A row that proves a match id has a page to read, and a row that
        proves nothing says the reason was not recorded. Both branches are pinned here so that a reader which
        goes back to guessing a code it cannot support is caught.
        """
        proving = dict(REC, kickoff_sources=[{'kind': 'listing_read', 'match_id': '77093782',
                                              'value_utc': REC['kickoff_utc']}])
        self.assertEqual(B.unread_reason_code(None, proving), 'source_page_known_not_read')
        self.assertEqual(B.unread_reason_code({}, proving), 'source_page_known_not_read')
        self.assertEqual(B.unread_reason_code(None, REC), 'reason_not_recorded')
        self.assertEqual(B.unread_reason_code({}, REC), 'reason_not_recorded')

    def test_a_page_naming_both_clubs_with_another_kickoff(self):
        self.assertEqual(B.unread_reason_code({'error': 'no_candidate_page_verified', 'slug_both': True}),
                         'page_for_the_same_two_clubs')

    def test_a_page_naming_one_club_is_another_fixture(self):
        self.assertEqual(B.unread_reason_code({'error': 'no_candidate_page_verified', 'slug_both': False}),
                         'page_found_for_other_fixture')

    def test_an_entry_from_before_the_reader_recorded_it_is_not_guessed(self):
        self.assertEqual(B.unread_reason_code({'error': 'no_candidate_page_verified'}),
                         'reason_not_recorded')

    def test_a_page_that_was_read_has_no_code(self):
        self.assertIsNone(B.unread_reason_code({'filgoal_match_id': '375953', 'read_at_utc': '2026-12-09T11:00:00Z'}))


class AProvedPageThatWasNotReadSaysSo(unittest.TestCase):
    """A fixture with a proved page and no read says the page exists and was not read.

    Measured at 972e6b1c7: 17 rows said `reason_not_recorded` - "the read that failed for this fixture did not
    record why" - and 2 of them carried a verified FotMob page id whose stated kickoff is the row's own. The build
    knew why; the refusal `first_read_attempt` held was dropped before it reached the row. The row now says
    `source_page_known_not_read`, a code the vocabulary and the screen already carry, and a refusal the reader did
    record still wins.
    """

    def test_a_proved_page_that_was_not_read_is_named(self):
        self.assertEqual(B.unread_reason_code({'proved_page_not_read': True}, REC),
                         'source_page_known_not_read')
        self.assertEqual(B.unread_reason_code({'proved_page_not_read': True}, None),
                         'source_page_known_not_read')

    def test_the_row_and_the_document_both_say_it(self):
        doc, row = B.unread_followed_row(REC, 'الدوري الإسباني', {'proved_page_not_read': True})
        self.assertEqual(row['no_read_reason_code'], 'source_page_known_not_read')
        self.assertEqual(doc['no_read_reason_code'], 'source_page_known_not_read')
        self.assertEqual(row['no_read_reason'], B.NO_READ_REASONS['source_page_known_not_read']
                         + ' (this fixture is followed and nothing has been read for it, so every block '
                           'is not_probed: the row is in the index so the population includes it)')

    def test_a_recorded_refusal_still_wins(self):
        self.assertEqual(B.unread_reason_code({'error': 'no_candidate_page_verified', 'slug_both': True}, REC),
                         'page_for_the_same_two_clubs')

    def test_the_predicate_the_row_loop_asks_is_the_one_that_proves_a_page(self):
        """The wiring fact: the row loop asks `id_proved_but_unread` with the empty attempt."""
        fotmob = {'mk': {'fotmob_id': '1000024851', 'status': 'verified'}}
        self.assertTrue(B.id_proved_but_unread(dict(REC, match_key='mk'), {}, fotmob, 'mk', None))
        self.assertFalse(B.id_proved_but_unread(dict(REC, match_key='mk'), {}, {}, 'mk', None))


class TheRowAndTheDocumentBothCarryIt(unittest.TestCase):
    def test_the_code_and_the_sentence_are_on_the_index_row_and_the_document(self):
        for fg, code in ((None, 'reason_not_recorded'),
                         ({'error': 'no_candidate_page_verified', 'slug_both': True}, 'page_for_the_same_two_clubs')):
            doc, row = B.unread_followed_row(REC, 'الدوري الإسباني', fg)
            self.assertEqual(row['no_read_reason_code'], code)
            self.assertEqual(doc['no_read_reason_code'], code)
            self.assertEqual(row['no_read_reason'], B.NO_READ_REASONS[code]
                             + ' (this fixture is followed and nothing has been read for it, so every block '
                               'is not_probed: the row is in the index so the population includes it)')
            self.assertFalse(row['probed'])
            self.assertTrue(row['index_only'])

    def test_every_code_has_a_sentence(self):
        for code in ('no_page_for_fixture', 'page_found_for_other_fixture', 'page_for_the_same_two_clubs',
                     'source_page_known_not_read', 'reason_not_recorded'):
            self.assertIn(code, B.NO_READ_REASONS)
            self.assertTrue(B.NO_READ_REASONS[code].strip())


class TheEntryReachesTheReasonBeforeItIsCleared(unittest.TestCase):
    """The 12:27 build coded 79 rows `no_page_for_fixture` while their own filgoal entry said
    `no_candidate_page_verified`: the loop clears an error entry before the fields are built, and the reason was
    being read after the clear. Measured on the served index of 2026-12-09T12:27:54Z."""

    def setUp(self):
        self.src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                     'scripts', 'build_match_details_feed.py'), encoding='utf-8').read()

    def test_the_entry_is_kept_before_the_error_entry_is_cleared(self):
        i = self.src.index('fg_key, fg = pick_keyed(fg_pages, rec)')
        cleared = self.src.index("if fg.get('error'):", i)
        kept = self.src.index('fg_reason = fg', i)
        self.assertLess(kept, cleared, 'the entry must be kept before the error entry is cleared')

    def test_the_reason_is_built_from_the_kept_entry(self):
        # Owner 2026-12-13: the call also carries the centre's build time, because the document this path writes now
        # states the broadcaster the centre states. What this test holds is unchanged: the reason is built from the
        # entry that was kept, not from the one that was cleared.
        self.assertIn('unread_followed_row(rec, comp, fg_reason,', self.src)


if __name__ == '__main__':
    unittest.main()

class ARowTheBudgetStoppedBefore(unittest.TestCase):
    """Owner 2026-12-17 (parent): a row this run never reached says so, in the vocabulary the screen reads.

    The reading phase has a budget now. A run that stops reading at the ceiling publishes what it has, and the rows it
    never got to are not rows whose reader failed without a record - reason_not_recorded is that, a different fact.
    not_read_this_cycle is this one, and it has to exist in the vocabulary with a sentence a reader can read.
    """

    def test_the_code_is_in_the_vocabulary_with_a_sentence(self):
        import build_match_details_feed as B
        self.assertIn('not_read_this_cycle', B.NO_READ_REASONS)
        self.assertTrue(B.NO_READ_REASONS['not_read_this_cycle'].strip())

    def test_the_build_is_told_by_the_run_not_by_a_guess(self):
        """The phase budget is the workflow's, so the flag comes from there; the build never invents it."""
        import build_match_details_feed as B
        import inspect
        self.assertIn("os.environ.get('MR_READ_BUDGET_SPENT')", inspect.getsource(B))

