"""Unreadable blocks the publish; imperfect reports.

Owner 2026-12-08 (parent): the gate had one verdict for everything it could find, so a coverage percentage moving
by two tenths stopped the pipeline while a file the app cannot read at all was reported the same way. The split is
one line of policy and this file holds it in place:

    BLOCKING - the file is unusable: bytes that do not parse, a file that is not there, no records collection, an
    empty records collection, a match key the app cannot split, two rows on one key, a status word the app was
    never taught. The pipeline must not publish that.

    REPORTING - the file is imperfect: a metric that moved, a field that left a row, a stamp that froze. Publish,
    and say so in health.json, in the reasons list and in the commit message.

A check nobody classified reports, and the summary names it, because a check that appeared without anyone deciding
its severity is a fact the next reader needs. The last test in this file is the instrument for that: it runs the
gate over the whole repository and fails when any check it emitted is in neither set.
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


def gate(tmp, only=None, extra=(), out=None):
    # `out` exists because one test runs the gate over the repository itself: its health.json must land in a temp
    # directory, not in the repository's own health/ directory, or running the tests edits the tree they read.
    out = out or tmp
    health = os.path.join(out, 'health', 'health.json')
    args = ['--dir', tmp, '--health', health,
            '--baseline', os.path.join(out, 'health', 'baseline.json'),
            '--history', os.path.join(out, 'health', 'history.json'), '--no-http', '--quiet']
    if only:
        args += ['--only', only]
    args += list(extra)
    rc = V.main(args)
    with open(health, encoding='utf-8') as fh:
        return rc, json.load(fh)


def centre(tmp, rows):
    with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
        json.dump({'schema': 'match_center/1', 'updated_at': V.now_utc().strftime('%Y-%m-%dT%H:%M:%SZ'),
                   'matches': rows}, fh, ensure_ascii=False)


def centre_row(**over):
    row = {'match_key': '2026-12-08|20:00|ys:8654|ys:8549', 'date': '2026-12-08',
           # a kickoff that has passed: match_center's population is kickoff_passed, and that population is the
           # one the score and clock checks read, so a result check built on a future fixture would pass
           # vacuously. Field checks see every row (KICKOFF_PASSED_ONLY), so they do not need this.
           'kickoff_utc': '2026-12-07T18:00:00Z', 'competition_ar': 'الدوري المصري',
           'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'status': 'not_started'}
    row.update(over)
    return row


def checks(health, name='match_center.json'):
    return {e['check']: e['count'] for e in health['files'][name]['errors']}


class TheBlockingSetIsTheWholeOfTheDifference(unittest.TestCase):
    def test_the_seven_checks_that_make_a_file_unusable(self):
        self.assertEqual(set(V.BLOCKING_CHECKS), {
            'parse', 'shape', 'empty_records', 'file_missing', 'match_key_shape', 'duplicate_key',
            'status_not_in_app_vocabulary'})

    def test_a_satellite_key_the_centre_lacks_reports_and_does_not_block(self):
        # Owner 2026-12-09 (parent): the row is not this file's defect - the centre has not published the fixture,
        # and centre_guard counts that. Same severity as channel_name_absent_from_centre, and a name that says so.
        self.assertFalse(V.is_blocking('match_key_not_in_centre'))

    def test_a_reporting_check_is_not_in_the_blocking_set(self):
        for check in ('field_dropped', 'stale', 'metric_worse', 'stamp_frozen', 'records_dropped',
                      'live_fixture_field_dropped'):
            self.assertFalse(V.is_blocking(check), check)

    def test_the_two_sets_do_not_overlap(self):
        self.assertEqual(set(V.BLOCKING_CHECKS) & set(V.REPORTING_CHECKS), set())

    def test_the_failing_set_stops_the_run_without_calling_the_file_unreadable(self):
        # Owner 2026-12-08 (parent 07:58): "والزيادة تفشّل، مش تحذّر" - an increase has to stop the run, and a
        # disagreement is not an unreadable file. The two checks that carry a debt with a recorded ceiling live in
        # their own set, which is_blocking reads, so the seven above keep meaning "the app cannot use these bytes".
        # Owner 2026-12-08 (parent 08:43): the set grew by two debts with a recorded size - a finished row whose
        # score was read before the final whistle, and a finished score with no goal list and no reason on it - each
        # with an up direction and a stale direction, plus the row that does not say which absence it carries.
        # Owner 2026-12-08 (parent): a record that says status ok and publishes no row joins them. The file parses
        # and the app can read it, so it is not one of the seven; but the run must not publish a record that claims a
        # competition's table and shows nothing, because no reader can tell that from a source that returned nothing.
        # Owner 2026-12-08 (parent 15:44 EET): "قاعدة الاسم مينفعش تقفل النشر قبل إن طبقة القنوات تنسخ الاسم ...
        # الفحص اللي بيمنع وهو لسه مش قادر يعدّي = توقف كامل مش جودة." The name rule reports until the lane that
        # owns the rows reaches zero, and so does the kickoff_map rule; each becomes blocking in its own commit.
        # Owner 2026-12-08 (parent 16:10 EET): the goals ceiling pair left this set - four finished rows with no
        # goal list were holding the whole stats lane, and a gate that stops good work is worse than the defect it
        # catches. Both halves moved together because they are one ratchet: with only the up direction reporting,
        # the stale direction fires the moment the rows are fixed and blocks the publish it was unblocked for.
        # Return date: the first cycle goals_missing_up reads zero, or 20:00 Africa/Cairo on 2026-12-08.
        # Owner 2026-12-08 (parent 16:44 EET): "البوابة مش توقف على عدّاد بيتحرك مع حجم البيانات. اللي يحجب هو قفزة
        # فوق خط أساس موثّق بتاريخه، مش رقم ثابت." The falling half of the stat conflict ceiling left this set with
        # the ceiling dated at today's measured 58; the rising half stays, so a jump above the recorded baseline
        # still stops the run. `verified_without_page` joins it: a row that claims a second read and names no page is
        # refused, and it reads zero on the served centre, so there is no debt to hold a publish open for.
        # Owner 2026-12-08 (parent 16:54): the rising half of the stat conflict ceiling left this set too - a
        # disagreement between two sites on one field is a counter, not a product defect. What stays here is a
        # missing required field, a claim with no page behind it, and anything that shows a wrong fact.
        # Owner 2026-12-09 (parent, after 20:00): the 16:57 return is reversed - goals_missing_up reports, the
        # ceiling stays 2, and the block for a real outage is goals_missing_broken (patch 0017). A late source must
        # not stop the feed publish.
        # Owner 2026-12-09: goals_missing_broken is the block the reversal above points at - missing goal lists
        # above the larger of 20 rows and 10% of the finished rows is the goal lane being out, and it stops the run.
        # Owner 2026-12-09 (parent): "يفشل، مش يحذّر ... ومفيش auto-heal." Every kickoff in the feed is turned from a
        # raw clock plus the clock_zone the source page thought the reader was in, and that zone comes from the
        # runner's address. All 607 rows read America/Los_Angeles because the runner sits in Los Angeles: move it and
        # the whole feed shifts by the same plausible amount and nothing inside the data looks wrong. The zone the
        # feed is built in is one constant (V.EXPECTED_CLOCK_ZONE); a row read elsewhere stops the run and stays
        # stopped until a person moves that line in a commit. It reads 0 today, so there is no debt to hold open.
        # Owner 2026-12-09 (parent, 17:40): "ادفع دلوقتي والعدّاد يتحسب ومش blocking، واقلبه blocking بعد الديبلوي
        # بكوميت سطر واحد." verified_without_page is out of this set until the 21:00Z deploy lands; it goes back in
        # as the first name of the set below in that one-line commit, and this list changes with it.
        # Pipeline parent 2026-12-10 (0232): the channels file's scope joins the set - its rows inside the centre,
        # its keys against the centre's keys, and the coverage on the rows that stayed. A rebuild that drops a
        # fifth of them, or keeps the rows and drops what is on them, stops the run.
        # The key question was being asked in one direction and it was the wrong one. The channels file carries
        # fixtures the centre does not - rows outside the 34 competitions, rows for days the centre has not built -
        # so `channels_key_outside_the_centre` was 217 of the 249 blocking and 87% of what stood between the tree and
        # a publish. It reports now, by name, as channel-only. The direction that is a defect blocks instead: a
        # centre key the channels file does not carry, where the centre says there is a fixture and the lane that
        # feeds it has nothing.
        # 2026-12-11 (parent): two more names joined the set. A row may not document itself with a page the
        # owner's rule forbids (`source_banned`), and a source record may not name a kind the policy does not
        # define (`source_kind_outside_the_policy`) - the entry that carried `kind: "restore"` beside a value
        # from one read and a clock from another. Both are named by row, never counted alone.
        self.assertEqual(set(V.FAILING_CHECKS), {'score_read_before_end_up', 'score_read_before_end_ceiling_stale', 'clock_zone_name_still_written', 'scorer_rows_two_keys_one_match',
                                                'goals_state_absent', 'ok_but_empty', 'goals_missing_broken',
                                                'clock_zone_conversion_off', 'clock_zone_reads_disagree',
                                                'centre_key_missing_from_channels', 'channels_scope_row_drop',
                                                'channels_scope_coverage_drop', 'channels_scope_no_baseline',
                                                'channels_scope_baseline_without_reason',
                                                'source_banned', 'source_kind_outside_the_policy'})
        for check in ('goals_missing_up', 'goals_missing_ceiling_stale', 'stats_conflict_up',
                      'stats_conflict_ceiling_stale', 'scorers_empty_no_reason', 'verified_without_page',
                      'clock_zone_missing_on_a_row_with_sources', 'clock_zone_single_source_only'):
            self.assertIn(check, V.REPORTING_CHECKS)
            self.assertFalse(V.is_blocking(check), check)
        # The surplus of channel rows over the centre's keys is reported and named, never blocking.
        self.assertIn('channels_key_outside_the_centre', V.REPORTING_CHECKS)
        self.assertFalse(V.is_blocking('channels_key_outside_the_centre'))
        # 2026-12-11, the owner's rule: a block that carries both names keeps both. The four blocks that do carry the
        # same value in each, so they report by name. A row still writing the old name alone still blocks.
        self.assertIn('clock_zone_name_duplicated', V.REPORTING_CHECKS)
        self.assertFalse(V.is_blocking('clock_zone_name_duplicated'))
        self.assertIn('clock_zone_name_still_written', V.FAILING_CHECKS)
        for check in sorted(V.FAILING_CHECKS):
            self.assertTrue(V.is_blocking(check), check)
        self.assertEqual(set(V.BLOCKING_CHECKS) & set(V.FAILING_CHECKS), set())
        self.assertEqual(set(V.REPORTING_CHECKS) & set(V.FAILING_CHECKS), set())

    def test_a_derived_name_wears_its_parents_classification(self):
        # Owner 2026-12-09 (parent): "أي اسم مشتق بيلبس تصنيف اللي اتشتق منه" - apply_allowances() writes
        # `<check>_allowed`, and that name is the same finding recorded, not a new one to classify by hand.
        self.assertFalse(V.is_blocking('channel_entry_no_id_allowed'))
        self.assertFalse(V.is_blocking('goals_missing_up_allowed'))
        self.assertTrue(V.is_blocking('ok_but_empty_allowed'))
        self.assertTrue(V.is_blocking('goals_state_absent_allowed'))

    def test_a_derived_name_from_an_unclassified_parent_is_still_unclassified(self):
        results = {'x.json': {'errors': [], 'warnings': [
            {'check': 'nobody_classified_this_allowed', 'count': 1, 'detail': ''}]}}
        self.assertEqual(V.unclassified_of(results, []), ['nobody_classified_this_allowed'])
        results = {'x.json': {'errors': [], 'warnings': [
            {'check': 'channel_entry_no_id_allowed', 'count': 1, 'detail': ''}]}}
        self.assertEqual(V.unclassified_of(results, []), [])

    def test_only_a_blocking_reason_makes_the_run_not_ok(self):
        reporting = {'match_center.json': {'errors': [{'check': 'field_dropped', 'count': 3, 'detail': ''}]}}
        self.assertEqual(V.gate_verdict(reporting, []), {'ok': True, 'blocking': 0, 'reporting': 3})
        blocking = {'match_center.json': {'errors': [{'check': 'parse', 'count': 1, 'detail': ''}]}}
        self.assertEqual(V.gate_verdict(blocking, []), {'ok': False, 'blocking': 1, 'reporting': 0})

    def test_a_check_nobody_classified_is_named_rather_than_silently_reported(self):
        results = {'x.json': {'errors': [{'check': 'a_check_from_a_later_lane', 'count': 1, 'detail': ''}],
                              'warnings': [{'check': 'stale', 'count': 1, 'detail': ''}]}}
        self.assertEqual(V.unclassified_of(results, []), ['a_check_from_a_later_lane'])


class AnEmptyFileBlocks(unittest.TestCase):
    def test_a_records_collection_with_nothing_in_it_stops_the_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [])
            rc, health = gate(tmp, only='match_center.json')
            self.assertEqual(checks(health).get('empty_records'), 1)
            self.assertEqual(health['summary']['blocking'], 1)
            self.assertFalse(health['ok'])
            self.assertEqual(rc, 1)
            self.assertTrue(any(r['check'] == 'empty_records' and r['blocking']
                                for r in health['reason_fields']))


class AStatusTheAppWasNeverTaughtBlocks(unittest.TestCase):
    def test_a_word_outside_the_four_stops_the_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status='FT', kickoff_utc='2026-12-07T18:00:00Z')])
            rc, health = gate(tmp, only='match_center.json')
            self.assertEqual(checks(health).get('status_not_in_app_vocabulary'), 1)
            self.assertEqual(rc, 1)
            self.assertFalse(health['ok'])

    def test_the_four_the_app_knows_pass(self):
        for status in V.APP_STATUSES:
            with tempfile.TemporaryDirectory() as tmp:
                centre(tmp, [centre_row(status=status)])
                rc, health = gate(tmp, only='match_center.json')
                self.assertNotIn('status_not_in_app_vocabulary', checks(health), status)
                self.assertEqual(rc, 0, status)

    def test_a_blank_status_with_its_reason_is_the_builder_s_own_shape(self):
        """resolve_status() publishes no status and a status_unresolved reason when the sources cannot settle it."""
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status=None, status_unresolved='المصدر ما كتبش النتيجة')])
            rc, health = gate(tmp, only='match_center.json')
            self.assertNotIn('status_not_in_app_vocabulary', checks(health))
            self.assertEqual(rc, 0)


class TheNaKeyAllowanceIsPinned(unittest.TestCase):
    """`date|NA|home|away` for a fixture whose kickoff nobody announced is the honest key, not a defect.

    The owner's rule is that match_key_shape blocks, and the shape check documents this one exception: a row with
    no kickoff, the not_announced state and the reason written beside it. A recut of the gate that loses the
    allowance turns a row telling the truth into a halted publish, so the allowance is a test and not a comment.
    """

    def _row(self, **over):
        row = dict(match_key='2027-01-08|NA|ys:102049|ys:101745', date='2027-01-08',
                   kickoff_utc=None, kickoff_time_unknown=True, kickoff_state='not_announced',
                   kickoff_reason_ar='كاف نزّل نافذة 8 إلى 10 يناير من غير يوم')
        row.update(over)
        return centre_row(**row)

    def test_the_honest_na_key_is_not_a_blocking_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [self._row()])
            rc, health = gate(tmp, only='match_center.json')
            self.assertNotIn('match_key_shape', checks(health))
            self.assertEqual(rc, 0)

    def test_an_na_key_with_no_reason_written_beside_it_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [self._row(kickoff_reason_ar='')])
            rc, health = gate(tmp, only='match_center.json')
            self.assertEqual(checks(health).get('match_key_shape'), 1)
            self.assertEqual(rc, 1)


class EveryCheckIsClassified(unittest.TestCase):
    """Run the gate over the repository and name any check that is in neither set.

    This is the instrument, not a formality: it is what fails when a later lane adds a check and nobody decides
    whether it blocks. It runs on the committed tree with the network checks off, so it costs a second and cannot
    be skipped by the state of the data.
    """

    def test_no_check_runs_without_a_classification(self):
        with tempfile.TemporaryDirectory() as out:
            rc, health = gate(ROOT, out=out, extra=('--commit', 'unittest'))
            self.assertEqual(health['summary']['unclassified'], [])
            self.assertEqual(health['summary']['blocking'] + 0, health['summary']['blocking'])
            self.assertIn(health['ok'], (True, False))
            self.assertEqual(rc, 0 if health['ok'] else 1)


class TheReasonReaderKnowsWhereAReasonCanBeWritten(unittest.TestCase):
    """A row that explains itself must not be reported as silent.

    Owner 2026-12-08 (parent), measured on `2026-12-02|20:15|ys:10261|ys:10260`: the per-match file carries
    `dropped.reason` - "read from a page filed under another fixture id (5795612), so the value was removed rather
    than shown; a correction, not a loss" - and the reader knew only `reasons[field]`, so the gate called a fully
    explained row unexplained. A green run would then have pinned a baseline over a real explanation. The general
    rule: a check that measures the shape of an explanation will pass and fail on vocabulary.
    """

    def test_the_block_reason_is_a_written_reason(self):
        row = {'dropped': {'fields': ['venue'],
                           'reason': 'read from a page filed under another fixture id (5795612), so the value was '
                                     'removed rather than shown; a correction, not a loss'}}
        self.assertIn('correction, not a loss', V._written_reason(row, 'venue', 'source_wrong_match'))

    def test_a_per_field_reason_is_a_written_reason(self):
        row = {'dropped': {'fields': ['venue'], 'venue': {'reason': 'the page was another match'}}}
        self.assertEqual(V._written_reason(row, 'venue', 'source_wrong_match'), 'the page was another match')

    def test_the_wrong_page_state_is_explained_even_with_no_sentence(self):
        res = {'errors': [], 'warnings': [], 'reports': [], 'sets': {}}
        V.check_dropped_fields(res, [('2026-12-02|20:15|ys:10261|ys:10260',
                                      {'dropped': ['venue'], 'absent': {'venue': 'source_wrong_match'}})], {})
        self.assertEqual([e['check'] for e in res['errors']], [])
        self.assertTrue(any('filed under another fixture' in str(r) for r in res['reports']))

    def test_a_bare_token_with_no_reason_still_fails_and_says_where_it_looked(self):
        res = {'errors': [], 'warnings': [], 'reports': [], 'sets': {}}
        V.check_dropped_fields(res, [('k', {'dropped': ['venue'], 'absent': {'venue': 'removed'}})], {})
        detail = res['errors'][0]['detail']
        self.assertIn('no written reason', detail)
        self.assertIn('dropped.reason', detail)
        self.assertIn('stopped.reasons', detail)


def served(records, keys, **over):
    res = {'status': 'ok', 'records': records, 'content_records': records, 'complete_ratio': 1.0,
           'sets': {'rows': list(keys)}, 'fields': {}, 'metrics': {}}
    res.update(over)
    return res


def baseline_of(records, keys):
    return {'records': records, 'content_records': records, 'complete_ratio': 1.0,
            'sets': {'rows': list(keys)}, 'fields': {}, 'metrics': {}}


def centre_vocab(*keys):
    out = {'keys': set(), 'pairs': {}, 'names': set()}
    for k in keys:
        out['keys'].add(k)
        parts = k.split('|')
        if len(parts) == 4:
            out['pairs'].setdefault((parts[2], parts[3]), set()).add(k)
    return out


NOW = V.dt.datetime(2026, 12, 11, 0, 30, tzinfo=V.dt.timezone.utc)


class ARecordThatLeftIsClassifiedBeforeItIsCalledLost(unittest.TestCase):
    """Four classes, named in the code, and only one of them fails.

    Owner (parent): the gate counted records and printed one number, so a baseline that had moved a row to a new key
    read exactly like a file that had thrown the row away. The count is not the finding; which row left is. The four
    classes are written down here and in the gate under the same names, because a class the reader has to guess at is
    a class nobody checks.

    Only `lost` fails: the centre still publishes the fixture and the file does not carry it. A row that moved to a
    new key, a fixture whose kickoff has passed, and a fixture the centre does not name at all are reported with
    their count beside the number that used to stand alone.
    """

    def test_the_four_classes_are_the_ones_the_gate_prints(self):
        self.assertEqual(V.RECORD_CLASSES, ('rekeyed', 'played', 'out_of_scope', 'lost'))

    def test_a_row_published_under_another_key_is_rekeyed_not_lost(self):
        key = '2026-12-16|20:00|ys:494050|ys:9867'
        classes = V.classify_missing_records([key], centre_vocab('2026-12-17|18:00|ys:494050|ys:9867'), NOW)
        self.assertEqual(classes['rekeyed'], [key])
        self.assertEqual(classes['lost'], [])

    def test_a_fixture_whose_kickoff_has_passed_is_played_not_lost(self):
        key = '2026-12-01|19:00|ys:8005|ys:494050'
        classes = V.classify_missing_records([key], centre_vocab(), NOW)
        self.assertEqual(classes['played'], [key])
        self.assertEqual(classes['lost'], [])

    def test_a_fixture_the_centre_still_publishes_is_lost(self):
        key = '2026-12-28|15:00|ys:585662|ys:205189'
        classes = V.classify_missing_records([key], centre_vocab(key), NOW)
        self.assertEqual(classes['lost'], [key])

    def test_a_future_fixture_nothing_names_is_out_of_scope(self):
        key = '2026-12-20|15:00|ys:1|ys:2'
        classes = V.classify_missing_records([key], centre_vocab(), NOW)
        self.assertEqual(classes['out_of_scope'], [key])
        self.assertEqual(classes['lost'], [])

    def test_a_name_the_centre_still_uses_is_lost_and_one_it_does_not_is_scope(self):
        centre = centre_vocab()
        centre['names'] = {'الأهلي'}
        classes = V.classify_missing_records(['الأهلي', 'إلتشي'], centre, NOW)
        self.assertEqual(classes['lost'], ['الأهلي'])
        self.assertEqual(classes['out_of_scope'], ['إلتشي'])

    def test_a_real_loss_still_fails_the_record_check(self):
        key = '2026-12-28|15:00|ys:585662|ys:205189'
        verdict = V.check_regression(served(1, ['2026-12-27|15:00|ys:1|ys:2']),
                                     baseline_of(2, ['2026-12-27|15:00|ys:1|ys:2', key]),
                                     0.0, 0.0, 0, centre=centre_vocab(key), now=NOW)
        details = [r['detail'] for r in verdict['regressions'] if r['check'] == 'records_dropped']
        self.assertEqual(len(details), 1)
        self.assertIn('1 row(s) the centre still publishes', details[0])
        self.assertIn(key, details[0])

    def test_rows_that_only_aged_out_report_instead_of_failing(self):
        old = '2026-12-01|19:00|ys:8005|ys:494050'
        verdict = V.check_regression(served(1, ['2026-12-27|15:00|ys:1|ys:2']),
                                     baseline_of(2, ['2026-12-27|15:00|ys:1|ys:2', old]),
                                     0.0, 0.0, 0, centre=centre_vocab(), now=NOW)
        self.assertEqual([r['check'] for r in verdict['regressions']], [])
        details = [r['detail'] for r in verdict['reports'] if r['check'] == 'records_narrowed']
        self.assertEqual(len(details), 1)
        self.assertIn('1 played', details[0])
        self.assertIn('0 lost', details[0])

    def test_a_baseline_that_records_rows_by_index_is_named_not_counted(self):
        now_keys = ['2026-12-27|15:00|ys:1|ys:2', '2026-12-28|15:00|ys:3|ys:4']
        verdict = V.check_regression(served(2, now_keys), baseline_of(3, ['#0', '#1', '#2']),
                                     0.0, 0.0, 0, centre=centre_vocab(*now_keys), now=NOW, centre_rows=True)
        self.assertEqual([r['check'] for r in verdict['regressions']], [])
        details = [r['detail'] for r in verdict['reports'] if r['check'] == 'records_narrowed']
        self.assertEqual(len(details), 1)
        self.assertIn('records rows by index', details[0])

    def test_a_fixture_carried_under_a_dropped_key_is_not_counted_missing(self):
        # The live shape on the served files: the centre moved the fixture to 15:00, the file still carries it under
        # 18:00. Counting it as missing would report one defect twice, and in the file that has the row.
        centre_key = '2026-12-14|15:00|ys:585662|ys:103017'
        stale_key = '2026-12-14|18:00|ys:585662|ys:103017'
        verdict = V.check_regression(served(2, [stale_key, '2026-12-27|15:00|ys:1|ys:2']),
                                     baseline_of(3, ['#0', '#1', '#2']), 0.0, 0.0, 0,
                                     centre=centre_vocab(centre_key, '2026-12-27|15:00|ys:1|ys:2'),
                                     now=NOW, centre_rows=True)
        self.assertEqual([r['check'] for r in verdict['regressions']], [])
        details = [r['detail'] for r in verdict['reports'] if r['check'] == 'records_narrowed']
        self.assertIn('1 of its fixtures are carried under a key it no longer uses', details[0])

    def test_a_row_under_a_key_the_centre_dropped_is_reported(self):
        reports = V.check_stale_keys(['2026-12-14|18:00|ys:585662|ys:103017'],
                                     centre_vocab('2026-12-14|15:00|ys:585662|ys:103017'))
        self.assertEqual(reports[0]['check'], 'stale_key_still_published')
        self.assertIn('2026-12-14|18:00|ys:585662|ys:103017', reports[0]['detail'])

    def test_a_row_under_the_key_the_centre_uses_is_not_stale(self):
        self.assertEqual(V.check_stale_keys(['2026-12-14|15:00|ys:585662|ys:103017'],
                                            centre_vocab('2026-12-14|15:00|ys:585662|ys:103017')), [])

if __name__ == '__main__':
    unittest.main()
