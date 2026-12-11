#!/usr/bin/env python3
"""One kickoff block, one shape, whichever path built the row.

2026-12-10: of 699 served rows, 338 carried no `kickoff_policy` key at all and 338 carried an explicit None, because
`kickoff_policy.apply()` writes the field only inside four conditional branches and
`kickoff_reread_worker.correction_patch()` wrote `c.get('reason') or None`. Two writers, three shapes, one field.

These tests hold the rules the block now has: the seven contract fields are present on every row, "no reason
recorded" is the value `unrecorded` and never a blank code field, and `kickoff_reason_ar` - a field the screen
prints - stays empty unless the row records a decision. An empty display field is the answer "nothing to say";
a sentence on a row that knows nothing is text nobody can act on.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import kickoff_policy as K  # noqa: E402
import kickoff_reread_worker as W  # noqa: E402

CENTRE = os.path.join(HERE, 'match_center.json')


def centre_row(**over):
    row = {'match_key': '2026-12-11|17:00|ys:1|ys:2', 'kickoff_utc': '2026-12-11T17:00:00Z',
           'home_ar': 'أ', 'away_ar': 'ب', 'kickoff_passed_s': 0}
    row.update(over)
    return row


class TheContractBlock(unittest.TestCase):
    def test_a_row_no_branch_claimed_publishes_unrecorded(self):
        row = K.finalise_row(centre_row())
        self.assertEqual(row['kickoff_policy'], 'unrecorded')

    def test_an_explicit_none_becomes_unrecorded_not_a_blank(self):
        """The shape the other writer produced: the key present, the value None."""
        row = K.finalise_row(centre_row(kickoff_policy=None, kickoff_reason_ar=None, kickoff_state=None))
        self.assertEqual(row['kickoff_policy'], 'unrecorded')
        self.assertEqual(row['kickoff_state'], 'unrecorded')

    def test_a_recorded_policy_is_kept(self):
        row = K.finalise_row(centre_row(kickoff_policy='pinned', kickoff_reason_ar='وقت مثبّت بمراجعة يدوية.'))
        self.assertEqual(row['kickoff_policy'], 'pinned')
        self.assertEqual(row['kickoff_reason_ar'], 'وقت مثبّت بمراجعة يدوية.')

    def test_every_contract_field_is_present_on_every_row(self):
        row = K.finalise_row(centre_row())
        for f in K.CONTRACT_BLOCK:
            self.assertIn(f, row, '%s is missing from the contract block' % f)
            self.assertIsNotNone(row[f], '%s is null' % f)
            self.assertNotIn(str(row[f]), ('{}', '[]'), '%s is an empty container' % f)

    def test_the_code_fields_still_carry_a_value(self):
        row = K.finalise_row(centre_row())
        for f in ('kickoff_policy', 'kickoff_state', 'kickoff_source_kind', 'kickoff_slot_state'):
            self.assertTrue(str(row[f]).strip(), '%s is blank' % f)

    def test_a_row_that_knows_nothing_says_nothing(self):
        row = K.finalise_row(centre_row())
        self.assertEqual(row['kickoff_reason_ar'], '')
        self.assertIsInstance(row['kickoff_reason_ar'], str)

    def test_a_sentence_with_no_decision_behind_it_is_dropped(self):
        row = K.finalise_row(centre_row(kickoff_reason_ar='جملة بلا قرار تحتها.'))
        self.assertEqual(row['kickoff_reason_ar'], '')

    def test_a_recorded_decision_keeps_its_sentence(self):
        for over in ({'kickoff_policy': 'unusual_slot'},
                     {'kickoff_source_agreement': 'corrected'},
                     {'kickoff_slot_state': 'not_checked_decided'}):
            row = K.finalise_row(centre_row(kickoff_reason_ar='الوقت الصح 20:00 مش 18:00.', **over))
            self.assertEqual(row['kickoff_reason_ar'], 'الوقت الصح 20:00 مش 18:00.', over)

    def test_the_time_unknown_flag_is_derived_from_the_row(self):
        self.assertIs(K.finalise_row(centre_row())['kickoff_time_unknown'], False)
        self.assertIs(K.finalise_row(centre_row(kickoff_utc=None))['kickoff_time_unknown'], True)

    def test_a_row_that_already_states_the_time_is_unknown_keeps_its_answer(self):
        self.assertIs(K.finalise_row(centre_row(kickoff_time_unknown=True))['kickoff_time_unknown'], True)

    def test_the_two_fields_that_were_already_complete_are_not_overwritten(self):
        row = K.finalise_row(centre_row(kickoff_source_kind='own_read', kickoff_slot_state='kept'))
        self.assertEqual(row['kickoff_source_kind'], 'own_read')
        self.assertEqual(row['kickoff_slot_state'], 'kept')


class TheSecondWriter(unittest.TestCase):
    """correction_patch wrote `c.get('reason') or None`; that None is half of the three shapes."""

    def _patch(self, reason=None):
        c = {'retired_key': '2026-12-11|15:00|ys:1|ys:2', 'new_key': '2026-12-11|17:00|ys:1|ys:2',
             'kickoff_utc': '2026-12-11T17:00:00Z',
             'entry': {'url': 'https://example.test/match', 'value_utc': '2026-12-11T17:00:00Z',
                       'read_at_utc': '2026-12-10T04:00:00Z'}}
        if reason is not None:
            c['reason'] = reason
        return W.correction_patch(c)['corrections'][0]['row']

    def test_a_correction_with_no_reason_still_publishes_a_value(self):
        row = self._patch()
        self.assertEqual(row['kickoff_policy'], 'unrecorded')
        self.assertEqual(row['kickoff_reason_ar'], '')

    def test_a_correction_with_a_reason_keeps_it(self):
        self.assertEqual(self._patch('وقت مصحّح من قراءة صفحتين.')['kickoff_policy'], 'وقت مصحّح من قراءة صفحتين.')

    def test_a_correction_that_lists_its_read_says_so(self):
        row = self._patch()
        self.assertEqual(row['kickoff_evidence']['state'], 'recorded')
        self.assertEqual(row['kickoff_evidence']['read_count'], 1)
        self.assertEqual(row['kickoff_source_kind'], 'own_read')

    def test_the_correction_row_carries_the_whole_block(self):
        row = self._patch()
        for f in K.CONTRACT_BLOCK:
            self.assertIn(f, row)
            self.assertIsNotNone(row[f])


@unittest.skipUnless(os.path.exists(CENTRE), 'match_center.json is not in this checkout')
class ThePublishedCentre(unittest.TestCase):
    """The rule measured on the file it guards, not on a fixture."""

    @classmethod
    def setUpClass(cls):
        with open(CENTRE, encoding='utf-8') as fh:
            cls.rows = json.load(fh)['matches']
        for r in cls.rows:
            K.finalise_row(r)

    def test_no_row_shows_a_reason_it_cannot_stand_behind(self):
        bad = [r['match_key'] for r in self.rows
               if str(r.get('kickoff_reason_ar') or '').strip() and not K.records_a_decision(r)]
        self.assertEqual(bad, [], '%d row(s) print a reason with no decision behind it' % len(bad))

    def test_the_defaulted_rows_print_nothing(self):
        defaulted = [r for r in self.rows if r['kickoff_policy'] == 'unrecorded']
        with_text = [r['match_key'] for r in defaulted if str(r.get('kickoff_reason_ar') or '').strip()]
        self.assertGreater(len(defaulted), 600)
        self.assertEqual(with_text, [], '%d defaulted row(s) print a reason' % len(with_text))

    def test_the_block_is_complete_on_every_row(self):
        missing = [r['match_key'] for r in self.rows
                   if any(f not in r or r[f] is None for f in K.CONTRACT_BLOCK)]
        self.assertEqual(missing, [])


class TheStateIsTheRowsOwnRecord(unittest.TestCase):
    """`kickoff_state` said "no read state was recorded" on rows that list the read it came from.

    Measured 2026-12-10: 694 of 699 served rows carried `unrecorded`, and 371 of them carried a kickoff_sources
    entry whose `value_utc` IS the time they publish. A reader that trusts the word - `if kickoff_state ==
    'unrecorded': drop the time` - throws the time away on 371 rows that prove it. The field is a claim about the
    row's own record, so the record sets it.
    """

    KO = '2026-12-11T17:00:00Z'

    def reading(self, value=None, **over):
        src = {'kind': 'own_read', 'url': 'https://www.ysscores.com/ar/match/1/x',
               'read_at_utc': '2026-12-10T06:31:00Z', 'value_utc': value or self.KO, 'source': 'ysscores'}
        src.update(over)
        return src

    def test_a_read_that_states_the_published_time_is_recorded(self):
        row = K.finalise_row(centre_row(kickoff_sources=[self.reading()]))
        self.assertEqual(row['kickoff_state'], 'recorded')

    def test_a_read_of_another_time_does_not_state_this_one(self):
        row = K.finalise_row(centre_row(kickoff_sources=[self.reading('2026-12-11T20:00:00Z')]))
        self.assertEqual(row['kickoff_state'], 'unrecorded')

    def test_a_read_with_no_url_or_no_read_time_is_not_a_reading(self):
        for over in ({'url': None}, {'read_at_utc': None}):
            row = K.finalise_row(centre_row(kickoff_sources=[self.reading(**over)]))
            self.assertEqual(row['kickoff_state'], 'unrecorded', over)

    def test_a_row_with_no_reads_says_unrecorded(self):
        self.assertEqual(K.finalise_row(centre_row())['kickoff_state'], 'unrecorded')

    def test_a_row_already_carrying_unrecorded_is_corrected(self):
        # the served shape: the word was written by an earlier build and nothing looked at the row's reads again
        row = K.finalise_row(centre_row(kickoff_state='unrecorded', kickoff_sources=[self.reading()]))
        self.assertEqual(row['kickoff_state'], 'recorded')

    def test_a_state_that_names_a_decision_is_not_overwritten(self):
        for state in ('not_announced', 'conflicted'):
            row = K.finalise_row(centre_row(kickoff_state=state, kickoff_sources=[self.reading()]))
            self.assertEqual(row['kickoff_state'], state)

    def test_the_settle_is_idempotent(self):
        row = K.finalise_row(centre_row(kickoff_sources=[self.reading()]))
        again = K.finalise_row(row)
        self.assertEqual(again['kickoff_state'], 'recorded')

    def test_a_citation_with_no_state_derives_one_and_keeps_the_citation(self):
        """Pipeline parent 2026-12-11: 18 of 806 served rows carried a non-empty evidence dict with no `state` and
        passed through every rebuild untouched, because the writer only filled evidence that was absent or empty."""
        cit = {"source_url": "https://example.test/page", "read_at_utc": "2026-12-08T04:02:00Z",
               "says": "el jueves 17 de diciembre, a las 21:00", "value_from": "21:00",
               "value_utc": "2026-12-17T20:00:00Z"}
        row = K.finalise_row(centre_row(
            kickoff_utc="2026-12-17T20:00:00Z", kickoff_evidence=dict(cit),
            kickoff_sources=[{"kind": "listing_read", "source_display_zone": "Europe/Madrid", "raw_clock": "21:00"}]))
        self.assertEqual(row['kickoff_evidence']['state'], row['kickoff_state'])
        for k, v in cit.items():
            self.assertEqual(row['kickoff_evidence'][k], v, 'the citation lost %s' % k)

    def test_a_decision_is_not_a_state_to_derive(self):
        """The branch may not fire on a row it cannot derive: a kickoff_state that names a decision is somebody's
        answer about the match, not a statement about what the record holds, so the evidence stays stateless and the
        provenance guard still fails the row."""
        row = K.finalise_row(centre_row(kickoff_evidence={"source_url": "https://example.test/p"},
                                        kickoff_state='not_announced'))
        self.assertNotIn('state', row['kickoff_evidence'])
        self.assertEqual(row['kickoff_evidence']['source_url'], 'https://example.test/p')


if __name__ == '__main__':
    unittest.main()
