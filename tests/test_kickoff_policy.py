"""The kickoff policy: a time the competition never plays, or one nobody announced, is not published.

Owner 2026-12-08 (parent, 06:05): two of 340 in-scope kickoffs were wrong and both came from a source that fills an
unannounced time with a default slot. These tests hold the three answers in place - the pinned correction, the
pinned not-announced row, and the competition slot table - plus the two consumers that have to accept what the
policy writes: the gate's key shape and the channels patch applier.
"""
import copy
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import kickoff_policy as KP  # noqa: E402


def _row(**kw):
    base = {
        'match_key': '2027-01-03|14:00|ys:8633|ys:8305',
        'date': '2027-01-03',
        'kickoff_utc': '2027-01-03T14:00:00Z',
        'competition_ar': 'الدوري الإسباني',
        'home_team_id': 8633,
        'away_team_id': 8305,
        'status': 'not_started',
        'canon': '2027-01-03T14:00:00|ys:8633|ys:8305',
    }
    base.update(kw)
    return base


SLOTS = {
    'الدوري الإسباني': {'utc': {'13:00', '15:15', '17:30', '20:00'}, 'lo': None, 'hi': None,
                         'days': 'weekend', 'evidence': {'source_url': 'https://example.invalid/laliga'}},
    'كأس ملك إسبانيا': {'utc': {'17:30', '18:00', '18:30', '19:00', '20:00'}, 'lo': None, 'hi': None,
                        'days': 'any', 'evidence': {}},
}


class SlotTable(unittest.TestCase):
    def test_a_slot_the_competition_never_plays_is_published_and_flagged_not_refused(self):
        # A table of the slots we have seen a competition play is a record, not a rule: it is rewritten every season
        # and broadcasters add slots to it. Judging a source-stated time by "is it in the table" refused real times
        # the table had not caught up with - six Premier League rows at 20:15 UTC, a slot the league plays - and sent
        # them out with no clock at all. The time is the source's; the table's only job here is to flag that it does
        # not know the slot.
        row = _row()                                   # Sunday, 14:00Z = 15:00 CET
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['unusual_slot'], 1)
        self.assertEqual(counts['impossible_slot'], 0)
        self.assertEqual(row['kickoff_utc'], '2027-01-03T14:00:00Z')
        self.assertIs(row['kickoff_time_unknown'], False)
        self.assertIs(row['kickoff_slot_unusual'], True)
        self.assertEqual(row['kickoff_slot_state'], KP.SLOT_UNUSUAL)
        self.assertEqual(row['kickoff_policy'], KP.SLOT_UNUSUAL)
        self.assertNotIn('kickoff_state', row)          # nothing disagreed with anything: sources did not conflict
        self.assertTrue(row['kickoff_reason_ar'])
        self.assertEqual(row['match_key'], '2027-01-03|14:00|ys:8633|ys:8305')
        self.assertEqual(row['canon'], '2027-01-03T14:00:00|ys:8633|ys:8305')
        self.assertEqual(row['kickoff_source_time'], '2027-01-03T14:00:00Z')
        self.assertEqual(row['kickoff_conflict']['kept_time_utc'], '2027-01-03T14:00:00Z')
        self.assertEqual(row['kickoff_conflict']['why'], 'impossible_slot')
        self.assertTrue(row['kickoff_conflict']['reason_ar'])

    def test_a_row_the_old_rule_left_without_a_time_gets_it_back_from_its_own_record(self):
        # The row that lost its time is settled as not_announced, and a settled row never reaches the table again, so
        # correcting the table alone would have left it blank for good. The time it lost is on the row in
        # kickoff_source_time, and that is the only place this reads it from.
        row = _row(match_key='2027-01-03|NA|ys:8633|ys:8305', kickoff_utc=None,
                   kickoff_state='not_announced', kickoff_policy='impossible_slot',
                   kickoff_slot_state='time_rejected_by_schedule', kickoff_time_unknown=True,
                   kickoff_source_time='2027-01-03T14:00:00Z')
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['unusual_slot'], 1)
        self.assertEqual(row['kickoff_utc'], '2027-01-03T14:00:00Z')
        self.assertEqual(row['match_key'], '2027-01-03|14:00|ys:8633|ys:8305')
        self.assertEqual(row['legacy_keys'], ['2027-01-03|NA|ys:8633|ys:8305'])
        self.assertIs(row['kickoff_slot_unusual'], True)
        self.assertEqual(row['kickoff_slot_state'], KP.SLOT_UNUSUAL)

    def test_a_row_with_no_record_of_a_refused_time_is_not_given_one(self):
        # Nothing to restore means nothing is published: the flag is not a licence to invent a time.
        row = _row(match_key='2027-01-03|NA|ys:8633|ys:8305', kickoff_utc=None,
                   kickoff_state='not_announced', kickoff_policy='impossible_slot', kickoff_time_unknown=True)
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['unusual_slot'], 0)
        self.assertIsNone(row['kickoff_utc'])
        self.assertNotIn('kickoff_slot_unusual', row)

    def test_a_listed_slot_is_kept_and_never_flagged(self):
        row = _row(match_key='2027-01-03|13:00|ys:8633|ys:8305', kickoff_utc='2027-01-03T13:00:00Z',
                   canon='2027-01-03T13:00:00|ys:8633|ys:8305')
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['kept'], 1)
        self.assertEqual(counts['unusual_slot'], 0)
        self.assertNotIn('kickoff_slot_unusual', row)
        self.assertEqual(row['kickoff_slot_state'], KP.SLOT_KEPT)

    def test_a_pinned_withdrawal_with_no_time_publishes_none(self):
        # The other direction: a time the organiser took back is gone, not refused. No prior time, so nothing to keep.
        row = _row(kickoff_utc=None, match_key='2027-01-03|NA|ys:8633|ys:8305', canon='NA|ys:8633|ys:8305')
        # 2026-12-09 (parent 09:58): a pin names its fixture by its two sides and its date. The key is the key
        # before the correction, so it is `match_key_before` and it is not an identity.
        pins = {'not_announced': [{'home_team_id': 8633, 'away_team_id': 8305, 'date': '2027-01-03',
                                   'match_key_before': '2027-01-03|NA|ys:8633|ys:8305',
                                   'reason_ar': 'المصدر سحب الوقت'}]}
        counts = KP.apply([row], SLOTS, pins)
        self.assertEqual(counts['pinned_not_announced'], 1)
        self.assertIsNone(row['kickoff_utc'])
        self.assertIs(row['kickoff_time_unknown'], True)
        self.assertEqual(row['kickoff_state'], 'not_announced')
        self.assertNotIn('kickoff_conflict', row)

    def test_a_pinned_withdrawal_clears_a_time_the_table_accepted(self):
        # A postponement is the organiser's own act: it clears a time even though that time was fine, and it leaves
        # no conflict behind, because nothing was refused.
        row = _row()
        pins = {'not_announced': [{'home_team_id': 8633, 'away_team_id': 8305, 'date': '2027-01-03',
                                   'match_key_before': '2027-01-03|14:00|ys:8633|ys:8305', 'reason_ar': 'اتأجل'}]}
        counts = KP.apply([row], SLOTS, pins)
        self.assertEqual(counts['pinned_not_announced'], 1)
        self.assertIsNone(row['kickoff_utc'])
        self.assertIs(row['kickoff_time_unknown'], True)
        self.assertEqual(row['kickoff_source_time'], '2027-01-03T14:00:00Z')
        self.assertNotIn('kickoff_conflict', row)
        self.assertEqual(counts['impossible_slot'], 0)

    def test_the_announced_slot_is_kept(self):
        row = _row(match_key='2027-01-03|15:15|ys:8633|ys:8305', kickoff_utc='2027-01-03T15:15:00Z')
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['kept'], 1)
        self.assertEqual(row['kickoff_utc'], '2027-01-03T15:15:00Z')
        self.assertEqual(row['match_key'], '2027-01-03|15:15|ys:8633|ys:8305')

    def test_a_weekday_row_is_not_judged_by_the_weekend_table(self):
        # 2026-12-09 is a Wednesday; a midweek LaLiga round plays 20:00 CET, which the weekend table does not list
        row = _row(match_key='2026-12-09|19:00|ys:8370|ys:8315', date='2026-12-09',
                   kickoff_utc='2026-12-09T19:00:00Z', home_team_id=8370, away_team_id=8315,
                   canon='2026-12-09T19:00:00|ys:8370|ys:8315')
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['impossible_slot'], 0)
        self.assertEqual(row['kickoff_utc'], '2026-12-09T19:00:00Z')

    def test_a_played_match_is_a_record_and_is_never_rewritten(self):
        row = _row(match_key='2026-12-02|18:00|ys:8560|ys:8633', date='2026-12-02',
                   kickoff_utc='2026-12-02T18:00:00Z', status='finished',
                   canon='2026-12-02T18:00:00|ys:8560|ys:8633')
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['impossible_slot'], 0)
        self.assertEqual(row['kickoff_utc'], '2026-12-02T18:00:00Z')

    def test_an_unlisted_competition_is_left_alone(self):
        row = _row(competition_ar='الدوري المصري')
        counts = KP.apply([row], SLOTS, {})
        self.assertEqual(counts['unchecked'], 1)
        self.assertEqual(row['kickoff_utc'], '2027-01-03T14:00:00Z')


class Pins(unittest.TestCase):
    def test_a_correction_rekeys_and_records_its_page(self):
        row = _row(match_key='2026-12-15|17:00|ys:189689|ys:8633', date='2026-12-15',
                   kickoff_utc='2026-12-15T17:00:00Z', home_team_id=189689, away_team_id=8633,
                   competition_ar='كأس ملك إسبانيا',
                   canon='2026-12-15T17:00:00|ys:189689|ys:8633')
        pins = {'corrections': [{
            'home_team_id': 189689, 'away_team_id': 8633, 'date': '2026-12-15',
            'kickoff_utc': '2026-12-17T20:00:00Z',
            'evidence': {'source_url': 'https://www.realavilacf.com/x', 'quote': 'jueves 17 de diciembre'},
        }]}
        counts = KP.apply([row], SLOTS, pins)
        self.assertEqual(counts['corrected'], 1)
        self.assertEqual(row['kickoff_utc'], '2026-12-17T20:00:00Z')
        self.assertEqual(row['date'], '2026-12-17')
        self.assertEqual(row['match_key'], '2026-12-17|20:00|ys:189689|ys:8633')
        self.assertIn('2026-12-15|17:00|ys:189689|ys:8633', row['legacy_keys'])
        self.assertEqual(row['match_key_previous'], '2026-12-15|17:00|ys:189689|ys:8633')
        self.assertEqual(row['kickoff_source_agreement'], 'corrected')
        self.assertNotIn('kickoff_state', row)
        self.assertEqual(row['kickoff_source'], 'https://www.realavilacf.com/x')
        self.assertEqual(row['kickoff_evidence']['quote'], 'jueves 17 de diciembre')
        self.assertEqual(row['canon'], '2026-12-17T20:00:00Z|ys:189689|ys:8633')

    def test_a_pinned_not_announced_row_publishes_no_time(self):
        row = _row(match_key='2027-01-15|17:00|ys:101667|ys:101745', date='2027-01-15',
                   kickoff_utc='2027-01-15T17:00:00Z', home_team_id=101667, away_team_id=101745,
                   competition_ar='كأس الكونفيدرالية',
                   canon='2027-01-15T17:00:00|ys:101667|ys:101745')
        pins = {'not_announced': [{
            'home_team_id': 101667, 'away_team_id': 101745, 'date': '2027-01-15',
            'reason_ar': 'المنظّم أعلن نافذة مش ميعاد',
            'evidence': {'source_url': 'https://www.alahlyegypt.com/x'},
        }]}
        counts = KP.apply([row], SLOTS, pins)
        self.assertEqual(counts['pinned_not_announced'], 1)
        self.assertIsNone(row['kickoff_utc'])
        self.assertEqual(row['match_key'], '2027-01-15|NA|ys:101667|ys:101745')
        self.assertEqual(row['kickoff_state'], 'not_announced')
        self.assertEqual(row['kickoff_reason_ar'], 'المنظّم أعلن نافذة مش ميعاد')

    def test_a_pin_that_matches_no_row_is_counted_not_ignored(self):
        pins = {'corrections': [{'home_team_id': 1, 'away_team_id': 2, 'date': '2027-05-05',
                                 'kickoff_utc': '2027-05-05T20:00:00Z', 'evidence': {}}]}
        counts = KP.apply([_row()], SLOTS, pins)
        self.assertEqual(counts['unmatched_pins'], 1)

    def test_a_date_correcting_pin_keeps_matching_after_the_correction(self):
        row = _row(match_key='2026-12-15|17:00|ys:189689|ys:8633', date='2026-12-15',
                   kickoff_utc='2026-12-15T17:00:00Z', home_team_id=189689, away_team_id=8633,
                   competition_ar='كأس ملك إسبانيا')
        pins = {'corrections': [{
            'home_team_id': 189689, 'away_team_id': 8633, 'date': '2026-12-15',
            'date_original': '2026-12-15', 'date_corrected': '2026-12-17',
            'date_window': ['2026-12-15', '2026-12-17'],
            'kickoff_utc': '2026-12-17T20:00:00Z',
            'evidence': {'source_url': 'https://www.realavilacf.com/x'},
        }]}
        first = KP.apply([row], SLOTS, pins)
        self.assertEqual(first['corrected'], 1)
        self.assertEqual(first['unmatched_pins'], 0)
        # The correction moved the row's own date, so a pin keyed on the old date would now find nothing. The
        # window is what keeps it matching the row it corrected.
        second = KP.apply([row], SLOTS, pins)
        self.assertEqual(second['corrected'], 1)
        self.assertEqual(second['unmatched_pins'], 0)
        self.assertEqual(row['date'], '2026-12-17')
        self.assertEqual(row['kickoff_utc'], '2026-12-17T20:00:00Z')

    def test_a_date_correcting_pin_without_a_window_is_counted(self):
        row = _row(match_key='2026-12-15|17:00|ys:189689|ys:8633', date='2026-12-15',
                   kickoff_utc='2026-12-15T17:00:00Z', home_team_id=189689, away_team_id=8633,
                   competition_ar='كأس ملك إسبانيا')
        pins = {'corrections': [{
            'home_team_id': 189689, 'away_team_id': 8633, 'date': '2026-12-15',
            'kickoff_utc': '2026-12-17T20:00:00Z', 'evidence': {}}]}
        counts = KP.apply([row], SLOTS, pins)
        self.assertEqual(counts['date_moved_without_window'], 1)
        # and it is already inert on the next build - that silence is the defect the count exists to expose
        self.assertEqual(KP.apply([row], SLOTS, pins)['unmatched_pins'], 1)

    def test_published_date_correcting_pins_carry_their_window(self):
        import json
        doc = json.load(open(os.path.join(ROOT, 'data', 'kickoff_pins.json'), encoding='utf-8'))
        moved = [c for c in doc['corrections']
                 if str(c.get('date') or '')[:10] != str(c.get('kickoff_utc') or '')[:10]]
        self.assertTrue(moved, 'expected at least one date-correcting pin in the published file')
        for c in moved:
            a, b = str(c['date'])[:10], str(c['kickoff_utc'])[:10]
            self.assertEqual(c.get('date_window'), [min(a, b), max(a, b)], c.get('match_key'))
            self.assertEqual(c.get('date_original'), a, c.get('match_key'))
            self.assertEqual(c.get('date_corrected'), b, c.get('match_key'))

    def test_the_policy_is_idempotent(self):
        row = _row()
        KP.apply([row], SLOTS, {})
        once = copy.deepcopy(row)
        KP.apply([row], SLOTS, {})
        self.assertEqual(row, once)


class GateAcceptsWhatThePolicyWrites(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            'validate_feeds', os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'))
        self.V = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.V)

    def _errors(self, row):
        res = {'errors': []}
        self.V.check_key_pattern(res, [(row['match_key'], row)])
        return res.get('errors') or []

    def test_the_na_key_passes_only_with_the_flag_and_a_written_reason(self):
        # The NA shape is built here, not produced by the policy: since a refused slot keeps its time, the policy no
        # longer turns this row into an NA key, and the gate's own rule is what this test is about.
        row = _row(kickoff_utc=None, match_key='2027-01-03|NA|ys:8633|ys:8305', canon='NA|ys:8633|ys:8305',
                   kickoff_time_unknown=True, kickoff_state='not_announced',
                   kickoff_reason_ar='مفيش وقت معلن')
        self.assertEqual(self._errors(row), [])
        no_reason = dict(row, kickoff_reason_ar='')
        self.assertTrue(self._errors(no_reason))
        no_flag = dict(row, kickoff_time_unknown=False)
        self.assertTrue(self._errors(no_flag))
        still_has_time = dict(row, kickoff_utc='2027-01-03T14:00:00Z')
        self.assertTrue(self._errors(still_has_time))


class ApplierAcceptsTheOp(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            'apply_patch', os.path.join(ROOT, 'scripts', 'apply_match_channels_patch.py'))
        self.A = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.A)

    def _feed(self):
        return {'matches': [{
            'match_key': '2027-01-15|17:00|ys:101667|ys:101745',
            'date': '2027-01-15', 'kickoff_utc': '2027-01-15T17:00:00Z', 'kickoff_gmt': '17:00',
            'canon': '2027-01-15T17:00:00|ys:101667|ys:101745',
            'home_slug': 'agosto', 'away_slug': 'ahly',
        }]}

    def test_a_not_announced_op_moves_the_key_and_clears_the_time(self):
        feed = self._feed()
        before = copy.deepcopy(feed['matches'])
        KP.apply(feed['matches'], SLOTS, {'not_announced': [{
            'home_team_id': 101667, 'away_team_id': 101745, 'date': '2027-01-15',
            'reason_ar': 'نافذة مش ميعاد', 'evidence': {}}]})
        ops = KP.patch_ops(before, feed['matches'])
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]['clear'], ['kickoff_utc', 'kickoff_gmt'])
        target = self._feed()
        res = self.A.apply_patch(target, {'corrections': ops})
        self.assertEqual(res['problems'], [])
        self.assertEqual(res['rekeyed'], 1)
        row = target['matches'][0]
        self.assertEqual(row['match_key'], '2027-01-15|NA|ys:101667|ys:101745')
        self.assertIsNone(row['kickoff_utc'])
        self.assertIsNone(row['kickoff_gmt'])
        self.assertIs(row['kickoff_time_unknown'], True)
        self.assertEqual(row['kickoff_reason_ar'], 'نافذة مش ميعاد')

    def test_an_na_key_without_the_statement_is_refused(self):
        op = {'retired_key': '2027-01-15|17:00|ys:101667|ys:101745',
              'new_key': '2027-01-15|NA|ys:101667|ys:101745',
              'row': {'match_key': '2027-01-15|NA|ys:101667|ys:101745', 'date': '2027-01-15',
                      'kickoff_utc': None}}
        res = self.A.apply_patch(self._feed(), {'corrections': [op]})
        self.assertTrue(res['problems'])


class ACorrectionWithNoTimeIsRefusedNotWritten(unittest.TestCase):
    """Owner 2026-12-09 (parent 10:30): a missing time must never become the word `None` inside a key.

    `date|None|ys:A|ys:B` is not a key any reader can use, and it outlives the bug that wrote it: a raise is a red
    run, a polluted key publishes. NA stays allowed - it is the documented stand-in for a time nobody announced.
    """

    def _rec(self):
        return {'match_key': '2026-12-10|20:00|ys:101752|ys:101745', 'kickoff_utc': '2026-12-10T20:00:00Z'}

    def test_no_time_is_refused_and_the_key_is_left_alone(self):
        rec = self._rec()
        self.assertFalse(KP._rekey(rec, '2026-12-10', None))
        self.assertEqual(rec['match_key'], '2026-12-10|20:00|ys:101752|ys:101745')
        self.assertNotIn('None', rec['match_key'])
        refused = rec.get('kickoff_rekey_refused') or {}
        self.assertEqual(refused.get('new_time'), None)
        self.assertIn('no kickoff time', refused.get('why') or '')

    def test_the_word_none_is_refused_like_a_missing_value(self):
        rec = self._rec()
        self.assertFalse(KP._rekey(rec, '2026-12-10', 'None'))
        self.assertEqual(rec['match_key'], '2026-12-10|20:00|ys:101752|ys:101745')

    def test_NA_is_the_documented_stand_in_and_still_lands(self):
        rec = self._rec()
        self.assertTrue(KP._rekey(rec, '2026-12-10', 'NA'))
        self.assertEqual(rec['match_key'], '2026-12-10|NA|ys:101752|ys:101745')

    def test_a_real_time_still_rekeys(self):
        rec = self._rec()
        self.assertTrue(KP._rekey(rec, '2026-12-10', '18:00'))
        self.assertEqual(rec['match_key'], '2026-12-10|18:00|ys:101752|ys:101745')


if __name__ == '__main__':
    unittest.main()


class DateWindowTests(unittest.TestCase):
    """A fixture the organiser only placed inside a window is held by the window, and publishes it.

    Owner 2026-12-08 (parent): a pin matched on (teams + date) holds a row by the very thing the row says it does not
    know, so the moment the reader moves the date the pin stops matching in silence and the row takes a source time
    back. These tests read the published files, not just the function.
    """

    def test_published_pins_carry_the_window_for_both_caf_fixtures(self):
        import json
        doc = json.load(open(os.path.join(ROOT, 'data', 'kickoff_pins.json'), encoding='utf-8'))
        windows = {e.get('date'): e.get('date_window') for e in doc['not_announced']}
        self.assertEqual(windows.get('2027-01-08'), ['2027-01-08', '2027-01-10'])
        self.assertEqual(windows.get('2027-01-15'), ['2027-01-15', '2027-01-17'])

    def _pins(self):
        return {'corrections': [], 'not_announced': [{
            'home_team_id': 102049, 'away_team_id': 101745, 'date': '2027-01-08',
            'date_window': ['2027-01-08', '2027-01-10'], 'reason_ar': 'كاف نزّل نافذة مش ميعاد'}]}

    def test_a_row_that_moves_inside_its_window_is_still_pinned(self):
        row = _row(match_key='2027-01-09|17:00|ys:102049|ys:101745', date='2027-01-09',
                   kickoff_utc='2027-01-09T17:00:00Z', competition_ar='كأس الكونفيدرالية',
                   home_team_id=102049, away_team_id=101745)
        counts = KP.apply([row], slots={}, pins=self._pins())
        self.assertEqual(counts['pinned_not_announced'], 1)
        self.assertIsNone(row['kickoff_utc'])
        self.assertTrue(row['kickoff_time_unknown'])
        self.assertTrue(row['kickoff_date_unknown'])
        self.assertEqual(row['kickoff_date_window'], ['2027-01-08', '2027-01-10'])
        self.assertEqual(row['match_key'], '2027-01-09|NA|ys:102049|ys:101745')

    def test_a_row_outside_its_window_is_not_pinned_and_keeps_its_time(self):
        row = _row(match_key='2027-01-14|17:00|ys:102049|ys:101745', date='2027-01-14',
                   kickoff_utc='2027-01-14T17:00:00Z', competition_ar='كأس الكونفيدرالية',
                   home_team_id=102049, away_team_id=101745)
        counts = KP.apply([row], slots={}, pins=self._pins())
        self.assertEqual(counts['pinned_not_announced'], 0)
        self.assertEqual(counts['unmatched_pins'], 1)
        self.assertEqual(row['kickoff_utc'], '2027-01-14T17:00:00Z')

    def test_gate_warns_when_a_row_claims_an_unknown_date_without_a_window(self):
        spec = importlib.util.spec_from_file_location(
            'validate_feeds', os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'))
        VF = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(VF)
        bare = ('2027-01-08|NA|ys:102049|ys:101745',
                {'date': '2027-01-08', 'kickoff_utc': None, 'kickoff_time_unknown': True,
                 'kickoff_state': 'not_announced', 'kickoff_reason_ar': 'نافذة', 'kickoff_date_unknown': True})
        stray = ('2027-01-20|NA|ys:102049|ys:101745',
                 {'date': '2027-01-20', 'kickoff_utc': None, 'kickoff_time_unknown': True,
                  'kickoff_state': 'not_announced', 'kickoff_reason_ar': 'نافذة', 'kickoff_date_unknown': True,
                  'kickoff_date_window': ['2027-01-08', '2027-01-10']})
        good = ('2027-01-09|NA|ys:102049|ys:101745',
                {'date': '2027-01-09', 'kickoff_utc': None, 'kickoff_time_unknown': True,
                 'kickoff_state': 'not_announced', 'kickoff_reason_ar': 'نافذة', 'kickoff_date_unknown': True,
                 'kickoff_date_window': ['2027-01-08', '2027-01-10']})
        res = {'errors': [], 'warnings': []}
        VF.check_kickoff_windows(res, [bare, stray, good])
        checks = {w['check']: w['count'] for w in res['warnings']}
        self.assertEqual(checks.get('kickoff_date_window_missing'), 1)
        self.assertEqual(checks.get('kickoff_date_outside_window'), 1)


class SlotTableTests(unittest.TestCase):
    """Every table in the published file states its slots, its days, its dates and the page that settled it.

    Owner 2026-12-08 (parent): a weekend table is not a midweek table, and an exception written in a comment is lost
    the first time someone reads only the table. So each kind of round is its own rule, and these tests read the
    published data file rather than the loader.
    """

    def _doc(self):
        import json
        return json.load(open(os.path.join(ROOT, 'data', 'kickoff_slots.json'), encoding='utf-8'))

    def test_every_rule_publishes_its_slots_days_dates_and_source(self):
        for comp, entry in self._doc()['slots'].items():
            rules = entry if isinstance(entry, list) else [entry]
            self.assertTrue(rules, comp)
            for rule in rules:
                self.assertTrue(rule.get('utc'), comp)
                self.assertIn(rule.get('days'), ('weekend', 'midweek', 'any'), comp)
                self.assertEqual(len(rule.get('applies') or []), 2, comp)
                ev = rule.get('evidence') or {}
                self.assertTrue(ev.get('source_url'), comp)
                self.assertTrue(ev.get('read_at_utc'), comp)

    def test_laliga_keeps_its_midweek_slots_as_their_own_rule(self):
        rules = self._doc()['slots']['الدوري الإسباني']
        self.assertEqual([r['days'] for r in rules], ['weekend', 'midweek'])
        weekend = [r for r in rules if r['days'] == 'weekend'][0]
        self.assertNotIn('19:00', weekend['utc'])          # the weekend table must not claim the midweek slot
        self.assertIn('19:00', [r for r in rules if r['days'] == 'midweek'][0]['utc'])

    def test_a_midweek_laliga_row_is_kept_and_a_weekend_one_is_flagged(self):
        slots = KP.load_slots(os.path.join(ROOT, 'data', 'kickoff_slots.json'))
        midweek = _row(match_key='2026-12-09|19:00|ys:8370|ys:8315', date='2026-12-09',
                       kickoff_utc='2026-12-09T19:00:00Z')          # Wednesday, 20:00 CET
        weekend = _row(match_key='2027-01-09|14:00|ys:8633|ys:8305', date='2027-01-09',
                       kickoff_utc='2027-01-09T14:00:00Z')          # Saturday, a slot the weekend table does not list
        counts = KP.apply([midweek, weekend], slots=slots, pins={})
        self.assertEqual(counts['kept'], 1)
        self.assertEqual(counts['unusual_slot'], 1)
        self.assertEqual(midweek['kickoff_utc'], '2026-12-09T19:00:00Z')
        self.assertNotIn('kickoff_slot_unusual', midweek)
        # The weekend row keeps its time too, and says the table does not know the slot. It used to lose nothing and
        # say `conflicted`, which named a disagreement between sources that never happened.
        self.assertEqual(weekend['kickoff_utc'], '2027-01-09T14:00:00Z')
        self.assertIs(weekend['kickoff_slot_unusual'], True)
        self.assertNotIn('kickoff_state', weekend)

    def test_a_competition_with_no_table_is_left_unchecked(self):
        slots = KP.load_slots(os.path.join(ROOT, 'data', 'kickoff_slots.json'))
        row = _row(match_key='2027-01-13|18:00|ys:101754|ys:101745', date='2027-01-13',
                   kickoff_utc='2027-01-13T18:00:00Z', competition_ar='كأس الرابطة المصرية',
                   home_team_id=101754, away_team_id=101745)
        counts = KP.apply([row], slots=slots, pins={})
        self.assertEqual(counts['unchecked'], 1)
        self.assertEqual(counts['impossible_slot'], 0)
        self.assertEqual(row['kickoff_utc'], '2027-01-13T18:00:00Z')


class AcceptedCandidateWins(unittest.TestCase):
    """Owner 2026-12-09 (parent): the time the schedule accepts beats the time it refuses.

    The case: a kickoff read in Cairo was written as UTC (20:00 Cairo stored as 20:00Z), the Egyptian table refused
    20:00Z, and the same kickoff already sat in a rejected key as 18:00Z. The row published no time, so no read
    window ever opened on it and the fixture was never read - «ميعاد مجهول مش بيأجّل القراية، بيمنعها». The table is
    still only a filter: a time is adopted from a key a source wrote, never from the table itself.
    """

    EGY = {'الدوري المصري': {'utc': {'15:00', '18:00'}, 'lo': None, 'hi': None, 'days': 'any',
                             'evidence': {'source_url': 'https://example.invalid/egy'}}}

    def _egy(self, **kw):
        base = {'match_key': '2026-12-10|20:00|ys:101752|ys:101745', 'date': '2026-12-10',
                'kickoff_utc': '2026-12-10T20:00:00Z', 'competition_ar': 'الدوري المصري',
                'status': 'not_started', 'canon': '2026-12-10T20:00:00|ys:101752|ys:101745',
                'rejected_legacy_keys': [{'key': '2026-12-10|18:00|ys:101752|ys:101745',
                                          'why': 'retired by a kickoff correction'}]}
        base.update(kw)
        return base

    def test_a_time_the_table_accepts_replaces_one_it_refuses(self):
        row = self._egy()
        counts = KP.apply([row], self.EGY, {})
        self.assertEqual((row['kickoff_utc'], row['match_key']),
                         ('2026-12-10T18:00:00Z', '2026-12-10|18:00|ys:101752|ys:101745'))
        self.assertEqual(row['kickoff_policy'], 'corrected_from_rejected_key')
        self.assertEqual(row['kickoff_slot_state'], KP.SLOT_KEPT)
        self.assertEqual(counts['corrected_from_rejected_key'], 1)
        self.assertEqual(counts['impossible_slot'], 0)

    def test_a_row_with_no_time_takes_the_candidate_instead_of_staying_unreadable(self):
        row = self._egy(match_key='2026-12-10|NA|ys:101752|ys:101745', kickoff_utc=None, date='2026-12-10')
        KP.apply([row], self.EGY, {})
        self.assertEqual(row['kickoff_utc'], '2026-12-10T18:00:00Z')

    def test_with_no_accepted_candidate_the_published_time_stays_and_the_slot_is_flagged(self):
        row = self._egy(rejected_legacy_keys=[])
        counts = KP.apply([row], self.EGY, {})
        self.assertEqual(row['kickoff_utc'], '2026-12-10T20:00:00Z')
        self.assertNotIn('kickoff_state', row)
        self.assertEqual(counts['unusual_slot'], 1)
        self.assertEqual(counts['impossible_slot'], 0)
        self.assertEqual(row['kickoff_slot_state'], 'unusual_slot')

    def test_the_table_never_supplies_a_time_of_its_own(self):
        row = self._egy(kickoff_utc=None, date='2026-12-10',
                        match_key='2026-12-10|NA|ys:101752|ys:101745', rejected_legacy_keys=[])
        KP.apply([row], self.EGY, {})
        self.assertIsNone(row['kickoff_utc'], 'a slot the table plays is not a time anybody announced')


class TheSlotTableNamesItsUnit(unittest.TestCase):
    """Owner 2026-12-09 (parent): a table of times with no unit is a table of numbers.

    Every rule already keeps its slots under a key named `utc`, and each note shows the conversion it was read
    from. The root now says it once, so a rule added later cannot quietly write local times under the same shape.
    """

    def setUp(self):
        import json
        import os
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, 'data', 'kickoff_slots.json'), encoding='utf-8') as f:
            self.doc = json.load(f)

    def test_the_root_states_the_zone_every_slot_is_written_in(self):
        self.assertEqual(self.doc.get('timezone'), 'UTC')

    def test_every_rule_keeps_its_slots_under_that_unit(self):
        self.assertTrue(self.doc.get('slots'))
        for comp, rules in self.doc['slots'].items():
            for rule in rules:
                self.assertIn('utc', rule, '%s: a rule with no stated unit' % comp)
                for slot in rule['utc']:
                    self.assertRegex(slot, r'^\d{2}:\d{2}$', '%s: %r is not a HH:MM instant' % (comp, slot))


class ARejectedKeyIsATimeOnlyForItsOwnFixture(unittest.TestCase):
    """Measured 2026-12-12 16:10 Cairo on the served `match_center.json` (updated_at 14:06:44Z).

    `2026-12-14|18:00|ys:101745|ys:139526` (Al Ahly Egypt x Petrol Asyut) carried `kickoff_policy =
    corrected_from_rejected_key` with `kickoff_evidence.key = 2026-12-14|18:00|ys:101605|ys:139526`. `ys:101605` is
    Al Ahly **Bahraini** - it is the away side of `2026-12-11|15:00|ys:1481053|ys:101605` in the Bahraini Premier
    League. The adoption loop matched the date and the accepted hour and never compared the ids, so the time came
    from another country's match and the row's written evidence names it.
    """
    RULES = [{'utc': ['18:00', '20:00'], 'evidence': {'source_url': 'https://example.test/table'}}]

    def rec(self, key='2026-12-14|18:00|ys:101745|ys:139526'):
        return {'match_key': key, 'date': '2026-12-14', 'kickoff_utc': '2026-12-14T20:00:00Z',
                'rejected_legacy_keys': [{'key': '2026-12-14|18:00|ys:101605|ys:139526', 'why': 'legacy'}]}

    def ko(self):
        import datetime
        return datetime.datetime(2026, 12, 14, 20, 0, tzinfo=datetime.timezone.utc)

    def test_a_key_with_another_clubs_id_does_not_give_the_time(self):
        rec = self.rec()
        self.assertFalse(KP._adopt_accepted_candidate(rec, self.RULES, self.ko(), set()))
        self.assertEqual(rec['kickoff_utc'], '2026-12-14T20:00:00Z')   # unchanged
        self.assertNotEqual(rec.get('kickoff_policy'), 'corrected_from_rejected_key')
        self.assertNotIn('kickoff_evidence', rec)

    def test_a_key_with_the_same_two_ids_still_gives_the_time(self):
        rec = self.rec()
        rec['rejected_legacy_keys'] = [{'key': '2026-12-14|18:00|ys:101745|ys:139526', 'why': 'legacy'}]
        self.assertTrue(KP._adopt_accepted_candidate(rec, self.RULES, self.ko(), set()))
        self.assertEqual(rec['kickoff_utc'], '2026-12-14T18:00:00Z')
        self.assertEqual(rec['kickoff_policy'], 'corrected_from_rejected_key')


class AnOldRowSaysWhetherItsKeyNamesIt(unittest.TestCase):
    """Measured 2026-12-12 16:12 Cairo on the served centre (updated_at 14:06:44Z): 8 rows carry
    `kickoff_evidence.source = rejected_legacy_key`, 7 name their own ids, 1 (`2026-12-14|18:00|ys:101745|ys:139526`,
    Al Ahly Egypt x Petrol Asyut) cites `ys:101605`, which is Al Ahly Bahraini. The rows are published now; the flag
    makes the difference readable without comparing ids by hand.
    """
    def test_the_flag_is_written_on_both_kinds_of_row(self):
        rows = [
            {'match_key': '2026-12-14|18:00|ys:101745|ys:139526',
             'kickoff_evidence': {'source': 'rejected_legacy_key', 'key': '2026-12-14|18:00|ys:101605|ys:139526'}},
            {'match_key': '2026-12-12|17:30|ys:8456|ys:8455',
             'kickoff_evidence': {'source': 'rejected_legacy_key', 'key': '2026-12-12|17:30|ys:8456|ys:8455'}},
        ]
        self.assertEqual(KP.stamp_key_ids_match(rows), 2)
        self.assertFalse(rows[0]['kickoff_evidence']['key_ids_match'])
        self.assertTrue(rows[1]['kickoff_evidence']['key_ids_match'])

    def test_a_row_with_no_evidence_is_untouched(self):
        rows = [{'match_key': 'a|b|c|d'}, {'kickoff_evidence': {'source': 'a_read'}}]
        self.assertEqual(KP.stamp_key_ids_match(rows), 0)
        self.assertNotIn('kickoff_evidence', rows[0])

    def test_the_flag_does_not_rewrite_a_time(self):
        rows = [{'match_key': '2026-12-14|18:00|ys:101745|ys:139526', 'kickoff_utc': '2026-12-14T18:00:00Z',
                 'kickoff_evidence': {'source': 'rejected_legacy_key', 'key': '2026-12-14|18:00|ys:101605|ys:139526'}}]
        KP.stamp_key_ids_match(rows)
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-14T18:00:00Z')
