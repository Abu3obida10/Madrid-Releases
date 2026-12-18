#!/usr/bin/env python3
"""Every published row that is short a form block says so, and says which side.

The reason was written only when the whole block was missing, so a row whose form
came for one side and not the other published with an empty half and no `absent.form` at all. Measured on the
published tree at 9bbe56fc: 117 rows had form for one side only and none of them said why, while all 439 rows
missing the whole block did. A reader could not tell a data gap from a branch nobody covers.

These assertions pin the three states of a present-but-short block, the three states of a missing block, and the
one acceptance condition the published tree has to meet after the next build: no row short a form block without
`absent.form`.
"""
import glob
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b  # noqa: E402


def rows(*sides):
    """A form block carrying the sides named."""
    return {side: {'last5': [{'opponent': 'x'}]} for side in sides}


class FormAbsenceTest(unittest.TestCase):
    def test_a_row_with_both_sides_says_nothing(self):
        self.assertIsNone(b.form_absence({'form': rows('home', 'away')}, '1', '2', {}))

    def test_a_row_short_the_away_side_says_which_side(self):
        self.assertEqual(b.form_absence({'form': rows('home')}, '1', '2', {}), 'no_block_for_away_side')

    def test_a_row_short_the_home_side_says_which_side(self):
        self.assertEqual(b.form_absence({'form': rows('away')}, '1', '2', {}), 'no_block_for_home_side')

    def test_a_present_block_with_no_side_on_it_is_both_sides(self):
        self.assertEqual(b.form_absence({'form': {'home': {'last5': []}}}, '1', '2', {}),
                         'no_block_for_both_sides')

    def test_a_row_with_no_block_at_all_keeps_the_three_block_states(self):
        self.assertEqual(b.form_absence({}, '', '', {}), 'no_fotmob_team_id')
        self.assertEqual(b.form_absence({}, '1', '2', {}), 'no_team_page')
        self.assertEqual(b.form_absence({}, '1', '2', {'1': {'form': []}}), 'team_page_without_form')

    def test_a_row_with_no_form_key_at_all_is_a_missing_block(self):
        self.assertEqual(b.form_absence({'form': None}, '1', '2', {}), 'no_team_page')


class StaleReasonTest(unittest.TestCase):
    """The pass that drops a reason beside a value must not drop it beside half a value."""

    def test_the_reason_survives_a_block_that_carries_one_side(self):
        doc = {'form': rows('home'), 'absent': {'form': 'no_block_for_away_side'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertEqual(doc['absent'].get('form'), 'no_block_for_away_side')

    def test_the_reason_goes_once_both_sides_carry_one(self):
        doc = {'form': rows('home', 'away'), 'absent': {'form': 'no_block_for_away_side'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertNotIn('form', doc['absent'])
        self.assertEqual((doc.get('absent_dropped') or {}).get('form'), 'no_block_for_away_side')


class BackfillTest(unittest.TestCase):
    """A row the build did not rebuild still says why a block is not published."""

    def test_a_row_carried_without_the_sentence_gets_it(self):
        rows = {'k': {'has': {'team_rating': False}, 'absent': {}}}
        docs = {'k': {'absent': {}}}
        self.assertEqual(['k'], b.backfill_block_reasons(rows, docs))
        self.assertEqual(b.TEAM_RATING_ABSENT, rows['k']['absent']['team_rating'])
        self.assertEqual(b.TEAM_RATING_ABSENT, docs['k']['absent']['team_rating'])

    def test_a_row_that_already_says_why_is_left_alone(self):
        rows = {'k': {'has': {'team_rating': False}, 'absent': {'team_rating': 'no_source'}}}
        self.assertEqual([], b.backfill_block_reasons(rows, {}))
        self.assertEqual('no_source', rows['k']['absent']['team_rating'])

    def test_a_row_that_publishes_the_block_gets_no_reason(self):
        rows = {'k': {'has': {'team_rating': True}, 'absent': {}}}
        self.assertEqual([], b.backfill_block_reasons(rows, {}))
        self.assertNotIn('team_rating', rows['k']['absent'])

    def test_the_build_and_the_backfill_write_one_sentence(self):
        """Two literals for one fact is how the 257 and the 785 drifted apart in the first place."""
        import inspect
        src = inspect.getsource(b)
        self.assertEqual(1, src.count('no source this build reads states a club rating'),
                         'the club-rating sentence is written more than once in the builder')


class HasReconcileTest(unittest.TestCase):
    """`has` says what the index serves; the document is the authority on what that is."""

    def test_has_follows_the_document(self):
        rows = {'k': {'has': {'table_full': False}}}
        docs = {'k': {'teams': {'home': {'table_full': {'position': 1, 'points': 6}}}}}
        self.assertEqual(['k'], b.reconcile_has_with_documents(rows, docs))
        self.assertTrue(rows['k']['has']['table_full'])

    def test_a_row_whose_document_lost_the_block_says_so(self):
        rows = {'k': {'has': {'table_full': True}}}
        docs = {'k': {'teams': {}}}
        self.assertEqual(['k'], b.reconcile_has_with_documents(rows, docs))
        self.assertFalse(rows['k']['has']['table_full'])

    def test_a_row_with_no_document_keeps_the_answer_it_was_published_with(self):
        rows = {'k': {'has': {'table_full': False}}}
        self.assertEqual([], b.reconcile_has_with_documents(rows, {}))
        self.assertFalse(rows['k']['has']['table_full'])


class TableFullReasonTest(unittest.TestCase):
    """`table_full` sits under the two sides of `teams`, and its reason is the block's own reason."""

    def test_the_invariant_asks_the_document_the_same_question_coverage_does(self):
        doc = {'teams': {'home': {'table_full': {'position': 1, 'points': 6}}}}
        self.assertTrue(b.field_present('table_full', doc))
        # the call the loop used to make: it looked for a top-level key the document never has
        self.assertFalse(b.block_has_value('table_full', doc.get('table_full')))

    def test_table_full_inherits_the_reason_its_block_is_absent_for(self):
        rows = {'k': {'has': {'table_full': False, 'team_rating': False}, 'absent': {'team_rating': 'x'}}}
        docs = {'k': {'teams': {}, 'absent': {'teams': 'not_probed'}}}
        b.backfill_block_reasons(rows, docs)
        self.assertEqual('not_probed', rows['k']['absent']['table_full'])
        self.assertEqual('not_probed', docs['k']['absent']['table_full'])

    def test_a_block_absent_with_no_stated_reason_is_left_alone(self):
        rows = {'k': {'has': {'table_full': False, 'team_rating': False}, 'absent': {'team_rating': 'x'}}}
        docs = {'k': {'teams': {}, 'absent': {}}}
        b.backfill_block_reasons(rows, docs)
        self.assertNotIn('table_full', rows['k']['absent'])

    def test_a_row_that_carries_the_table_gets_no_reason(self):
        rows = {'k': {'has': {'table_full': True, 'team_rating': False}, 'absent': {'team_rating': 'x'}}}
        docs = {'k': {'teams': {}, 'absent': {'teams': 'not_probed'}}}
        b.backfill_block_reasons(rows, docs)
        self.assertNotIn('table_full', rows['k']['absent'])


class ReadActMapTest(unittest.TestCase):
    """The `not_probed` column is made of several different facts; the index has to say which."""

    def test_the_read_act_column_says_what_it_is_made_of(self):
        rows = {'a': {'coverage': {'h2h': 'not_probed'}, 'absent': {'h2h': 'not_read'}},
                'b': {'coverage': {'h2h': 'not_probed'}, 'absent': {'h2h': 'not_read_this_cycle'}},
                'c': {'coverage': {'h2h': 'checked_absent'}, 'absent': {'h2h': 'no_meetings'}}}
        m = b.coverage_read_act_reasons(rows, {'h2h': {}})
        self.assertEqual({'not_read': 1, 'not_read_this_cycle': 1}, m['h2h'])

    def test_a_row_with_no_written_reason_stays_visible(self):
        rows = {'a': {'coverage': {'h2h': 'not_probed'}, 'absent': {}}}
        self.assertEqual({'no written reason': 1}, b.coverage_read_act_reasons(rows, {'h2h': {}})['h2h'])


class CoverageVocabularyTest(unittest.TestCase):
    """A read act is not a source's answer, and a loss is not a read act.

    The counter split `checked_absent` from `not_probed` by what the reason says about the reading. Three
    tokens describe the reading; `removed_unwitnessed` does not - it says a value the last build published was
    not witnessed leaving, which is a loss and the one thing this counter exists to count.
    """

    def test_a_read_act_counts_as_never_asked(self):
        for token in ('not_read', 'source_unreachable', 'read_budget_exhausted'):
            self.assertEqual('not_probed', b.field_state(False, token), token)

    def test_the_read_act_that_was_read_says_so(self):
        # 2026-12-12 (parent): `not_read_this_cycle` is the one read act whose row WAS read, so it is not
        # `not_probed` - that word says no page was read for the fixture at all.
        self.assertEqual('not_read_this_cycle', b.field_state(False, 'not_read_this_cycle'))

    def test_a_lost_value_is_not_a_read_act(self):
        self.assertEqual('checked_absent', b.field_state(False, 'removed_unwitnessed'))

    def test_a_source_answer_is_checked_absent(self):
        for token in ('probed_empty', 'no_source', 'no_meetings', 'insufficient_history', 'team_not_in_the_table'):
            self.assertEqual('checked_absent', b.field_state(False, token), token)


class VocabularyTest(unittest.TestCase):
    """The token a writer produces and the token a reader accepts are one value, or the branch is dead.

    The sweep over 190 `startswith`/`endswith` comparisons in `scripts/` found one dead branch in this file:
    `field_state` accepted `not_permitted_source` and the build writes `source_not_permitted`. It never fired
    once, so every "the source refused this" case counted as our failure. These assertions pin the pair.
    """

    def test_the_counter_reads_both_spellings_of_the_refusal(self):
        for token in ('source_not_permitted', 'not_permitted_source'):
            self.assertEqual('checked_absent', b.field_state(False, token + ': a page this lane may not read'),
                             'the counter does not read the refusal token %r' % token)

    def test_the_stop_rule_excuses_both_spellings_of_the_refusal(self):
        for token in ('source_not_permitted', 'not_permitted_source'):
            self.assertIn(token, b.LOSS_EXCUSING_STATES,
                          'a row losing a value to %r would be frozen as a defect' % token)

    def test_the_sentence_the_build_writes_is_read_by_the_counter(self):
        # 2026-12-18 (parent 02:42): the ban is off, so the sentence no longer says a source refused - it says this
        # build never asks for the block. The counter reads that as `not_probed`: coverage, not a defect, and not a
        # refusal that does not exist.
        self.assertEqual('not_probed', b.field_state(False, b.TEAM_RATING_ABSENT))


class HasMapTest(unittest.TestCase):
    """The index's has map answers for a field with that field's entry, not with a neighbour's.

    Reading `{"teams": true}` as "the table is present" put 242 rows in the present column whose documents
    carry no table, and made one served file give three answers to one question.
    """

    def test_the_teams_boolean_does_not_answer_for_the_table(self):
        self.assertFalse(b.field_present('table_full', {'teams': True}))
        self.assertTrue(b.field_present('table_full', {'teams': True, 'table_full': True}))
        self.assertFalse(b.field_present('table_full', {'teams': True, 'table_full': False}))

    def test_a_document_answers_from_its_sides(self):
        self.assertTrue(b.field_present('table_full', {'teams': {'home': {'table_full': {'position': 1}}}}))
        self.assertFalse(b.field_present('table_full', {'teams': {'home': {}}}))


class PublishedTreeTest(unittest.TestCase):
    """The condition the next build has to meet, checked on whatever tree it runs on."""

    # Measured on the published index at 2026-12-11T07:16:18Z, 1,063 rows. These are ceilings, not targets:
    # a number here may only go down, and the build that lowers one lowers the number in this table with it.
    # The reason this is a ratchet and not a zero: the lane's own workflow runs this file before it builds, so a
    # strict zero on a tree the last build already published blocks the build that would satisfy it.
    # Lowered on 2026-12-11 with the cycle that moved them, which is the rule this ceiling was shipped under:
    # whoever improves the number lowers it in the same commit. Measured on the served index at
    # 2026-12-11T07:55:41Z, 1,063 rows: form 0 (was 41), h2h 9 (was 469), team_rating 0 (was 257),
    # table_full 257 (was 604, and 0 once the rebuild pass lands), goals 13 (unchanged - work not done, not a
    # reason missing).
    MISSING_CEILING = {'form': 0, 'h2h': 9, 'goals': 13, 'table_full': 257, 'team_rating': 0}

    def _missing_from_index(self):
        """Per field, the rows the served index counts as `missing`, read from the file the owner quotes.

        The check runs on the count and on the served artifact, not on one file: `m1.json` was one row, and the
        tree carried 41 rows short a form block that the index counted as `missing` while each of them wrote
        `insufficient_history: ...` in `absent.form`. The reason was written; the counter compared the whole
        sentence against a list of tokens. That is fixed in `field_state`, which now reads the token before the
        colon, and the next build's index is what proves it.
        """
        path = os.path.join(ROOT, 'match_details', 'index.json')
        with open(path, encoding='utf-8') as f:
            index = json.load(f)
        counts = {field: 0 for field in b.HAS_FIELDS}
        rows = index.get('matches') or {}
        for row in rows.values():
            coverage = row.get('coverage') or {}
            for field in b.HAS_FIELDS:
                if (coverage.get(field) or 'missing') == 'missing':
                    counts[field] += 1
        return len(rows), counts

    def test_the_missing_count_never_rises_and_the_index_says_what_is_missing(self):
        rows, counts = self._missing_from_index()
        self.assertGreater(rows, 0, 'the served index carried no rows, so the check proved nothing')
        risen = {f: (n, self.MISSING_CEILING.get(f, 0)) for f, n in counts.items()
                 if n > self.MISSING_CEILING.get(f, 0)}
        self.assertEqual({}, risen,
                         'blocks newly counted missing with no reason the counter can read (field: now, ceiling): %s'
                         % risen)
        self.assertEqual(sorted(b.HAS_FIELDS), sorted(counts),
                         'the index does not carry a coverage state for every block: %s' % sorted(counts))

    def test_every_file_under_match_details_is_a_row(self):
        """A file in the published directory carries a fixture key, or it is not a document this feed serves.

        `match_details/m1.json` sat there as `{"built": "match_details"}` - a test fixture's marker - and the
        form-absence check counted it as a row short of a form block, which is how a stray file came to look like a
        data gap. A stray file is named here instead, so it cannot pass for a row either way.
        """
        stray = []
        for path in sorted(glob.glob(os.path.join(ROOT, 'match_details', '*.json'))):
            if path.endswith('index.json'):
                continue
            with open(path, encoding='utf-8') as f:
                doc = json.load(f)
            if not doc.get('match_key'):
                stray.append(os.path.basename(path))
        self.assertEqual([], stray, 'files under match_details/ with no match_key: %s' % ', '.join(stray[:5]))


if __name__ == '__main__':
    unittest.main()
