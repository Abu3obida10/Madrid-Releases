"""A row that breaks a per-row rule is held back on its own; the rest of the file publishes.

Owner 2026-12-09 (parent 10:22). Replaces the QuarantineGate class that lived in test_center_status_vocabulary.py,
which tested a gate that wrote a null status over the row and found the row by parsing the test's printed output.
Every behaviour that class covered is covered here on the new road: a status the app cannot read, a null status with
no reason, a row the app already reads is left alone, and a failure that cannot be localised still stops the run.
All of it runs on documents the test builds; none of it reads the served file.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import centre_row_checks as C  # noqa: E402
import quarantine_centre_rows as Q  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 12, 0, 0, tzinfo=dt.timezone.utc)
FAMILY = set()


def row(key, status='live', **kw):
    r = {'match_key': key, 'status': status, 'channel_ar': 'بي إن 1'}
    r.update(kw)
    return r


def run(built, published=None, channels=None, old=None, now=NOW):
    return Q.quarantine({'matches': built}, None if published is None else {'matches': published},
                        channels or {'matches': []}, FAMILY, old, now)


class TheRowKeepsItsPublishedState(unittest.TestCase):
    def test_a_status_the_app_cannot_read_keeps_the_published_row(self):
        doc, st = run([row('a|1', 'two-source'), row('b|2')], published=[row('a|1', 'finished'), row('b|2')])
        by = {r['match_key']: r for r in doc['matches']}
        self.assertEqual(by['a|1']['status'], 'finished')
        self.assertEqual(by['b|2']['status'], 'live')
        self.assertEqual(st['held_back'], 1)
        self.assertEqual(st['rows'][0]['held'], Q.HELD_PUBLISHED)

    def test_the_record_names_the_test_the_wanted_state_and_the_missing_evidence(self):
        _, st = run([row('a|1', 'two-source')], published=[row('a|1', 'finished')])
        r = st['rows'][0]
        self.assertIn(C.STATUS_VOCABULARY, r['tests'])
        self.assertEqual(r['wanted'][C.STATUS_VOCABULARY], {'status': 'two-source'})
        self.assertTrue(r['missing_evidence'])
        self.assertEqual((r['first_seen'], r['count']), ('2026-12-09T12:00:00Z', 1))

    def test_a_null_status_with_no_reason_is_held(self):
        doc, st = run([row('c|3', None)], published=[row('c|3', 'not_started')])
        self.assertEqual(doc['matches'][0]['status'], 'not_started')
        self.assertIn(C.STATUS_UNRESOLVED_REASON, st['rows'][0]['tests'])

    def test_a_row_the_app_reads_is_left_alone(self):
        doc, st = run([row('d|4', 'finished')], published=[row('d|4', 'live')])
        self.assertEqual(doc['matches'][0]['status'], 'finished')
        self.assertEqual(st['held_back'], 0)

    def test_an_unresolved_row_with_a_reason_is_not_a_failure(self):
        _, st = run([row('e|5', None, status_unresolved='no kickoff time')])
        self.assertEqual(st['held_back'], 0)

    def test_the_channel_rule_fills_the_field_instead_of_holding_the_row(self):
        """Blocking belongs to a field, not to a row: the lane's name fills the column and the match stays."""
        ch = {'matches': [{'match_key': 'f|6', 'channel': 'بي إن 1'}]}
        doc, st = run([row('f|6', channel_ar=''), row('g|7')], published=[row('f|6'), row('g|7')], channels=ch)
        self.assertEqual(doc['matches'][0]['channel_ar'], 'بي إن 1')
        self.assertEqual(doc['matches'][0]['channel_source'], 'match_channels')
        self.assertEqual(st['rows'], [], 'no row is held for a channel field')
        self.assertEqual(st['held_for_a_field'], [])


class ARowWithNoPublishedStateIsNotPublished(unittest.TestCase):
    def test_no_published_row_means_it_is_left_out_and_named(self):
        doc, st = run([row('h|8', 'two-source'), row('i|9')], published=[row('i|9')])
        self.assertEqual([r['match_key'] for r in doc['matches']], ['i|9'])
        self.assertEqual((st['rows'][0]['match_key'], st['rows'][0]['held']), ('h|8', Q.HELD_UNPUBLISHED))
        self.assertEqual(st['not_published'], 1)

    def test_no_published_file_at_all_is_the_same(self):
        doc, st = run([row('h|8', 'two-source')], published=None)
        self.assertEqual(doc['matches'], [])
        self.assertEqual(st['not_published'], 1)

    def test_a_published_row_that_breaks_the_same_rule_is_not_trusted(self):
        doc, st = run([row('j|1', 'two-source')], published=[row('j|1', 'two-source')])
        self.assertEqual(doc['matches'], [])
        self.assertEqual(st['rows'][0]['held'], Q.HELD_UNPUBLISHED)

    def test_no_status_is_ever_invented(self):
        doc, _ = run([row('k|2', 'two-source')], published=None)
        self.assertEqual([r.get('status') for r in doc['matches']], [])


class TheBudgetFailsLoudly(unittest.TestCase):
    def test_two_rows_is_inside_the_budget(self):
        _, st = run([row('a|1', 'x'), row('b|2', 'x')], published=[row('a|1'), row('b|2')])
        self.assertEqual((st['held_back'], st['over_budget']), (2, False))

    def test_three_rows_is_over_it(self):
        built = [row('a|1', 'x'), row('b|2', 'x'), row('c|3', 'x')]
        _, st = run(built, published=[row('a|1'), row('b|2'), row('c|3')])
        self.assertTrue(st['over_budget'])

    def test_a_row_held_past_six_hours_is_over_it(self):
        old = {'rows': [{'match_key': 'a|1', 'first_seen': '2026-12-09T05:59:00Z', 'count': 40}]}
        _, st = run([row('a|1', 'x')], published=[row('a|1')], old=old)
        self.assertTrue(st['over_budget'])
        self.assertEqual(st['rows_over_hours'], ['a|1'])
        self.assertEqual(st['rows'][0]['count'], 41)

    def test_a_row_held_five_hours_is_not(self):
        old = {'rows': [{'match_key': 'a|1', 'first_seen': '2026-12-09T07:00:00Z', 'count': 40}]}
        _, st = run([row('a|1', 'x')], published=[row('a|1')], old=old)
        self.assertFalse(st['over_budget'])
        self.assertEqual(st['rows'][0]['first_seen'], '2026-12-09T07:00:00Z')

    def test_a_row_that_recovers_leaves_the_record(self):
        old = {'rows': [{'match_key': 'a|1', 'first_seen': '2026-12-09T05:00:00Z', 'count': 9}]}
        _, st = run([row('a|1')], published=[row('a|1')], old=old)
        self.assertEqual((st['held_back'], st['rows']), (0, []))


class AFailureThatCannotBeLocalisedStillStops(unittest.TestCase):
    def test_an_unreadable_centre_exits_nonzero(self):
        original = Q._load
        Q._load = lambda path: None
        try:
            self.assertEqual(Q.main(), 1)
        finally:
            Q._load = original

    def test_the_main_path_exits_nonzero_over_budget(self):
        written, saved = [], []
        orig = (Q._load, Q._published_doc, Q.write_state, Q.checks.load_family_keys)
        built = [row('a|1', 'x'), row('b|2', 'x'), row('c|3', 'x')]
        Q._load = lambda path: ({'matches': built} if path == Q.CENTER else {'matches': []})
        Q._published_doc = lambda: {'matches': [row('a|1'), row('b|2'), row('c|3')]}
        Q.write_state = lambda st: written.append(st)
        Q.checks.load_family_keys = lambda: set()
        try:
            self.assertEqual(Q.main(), 1)
        finally:
            Q._load, Q._published_doc, Q.write_state, Q.checks.load_family_keys = orig
        self.assertTrue(written and written[0]['over_budget'])


class TheRulesAreDataNotText(unittest.TestCase):
    def test_every_failure_names_its_test_wanted_and_evidence(self):
        for r in (row('a|1', 'x'), row('b|2', None), row('c|3', channel_ar='ثمانية'),
                  row('d|4', broadcasts=[]), row('e|5', channel_ar='beIN 1')):
            for f in C.row_failures_of(r, {}, set()):
                self.assertIn(f['test'], C.TESTS)
                self.assertEqual(set(f), {'match_key', 'test', 'wanted', 'missing_evidence'})

    def test_the_quarantine_never_reads_a_printed_message(self):
        import inspect
        src = inspect.getsource(Q)
        for gone in ('offending_keys', 'run_vocab_test', 'capture_output=True, text=True)\n    return p.returncode'):
            self.assertNotIn(gone, src)
        self.assertNotIn('re.findall', src)

    def test_the_served_state_file_is_the_clean_shape(self):
        import json
        with open(os.path.join(ROOT, 'data', 'quarantine.json'), encoding='utf-8') as fh:
            st = json.load(fh)
        # Owner 2026-12-17 (parent 22:50 Cairo): four keys are added on purpose, and this test is where the decision
        # has to be made rather than a stray key slipping in. `cleared_this_run` / `released` say what the run did
        # before pruning, and `window_min` / `window_source` say which window the file was cleaned against - the
        # owner asked for that number to be in the report, and the file is committed before the guard prints its own.
        required = {'schema', 'max_rows', 'max_hours', 'held_back', 'held_for_a_field', 'cleared',
                    'not_published', 'over_budget', 'rows_over_hours', 'rows',
                    'cleared_this_run', 'released', 'window_min', 'window_source'}
        # Owner 2026-12-17 (parent 23:39 Cairo): these two are written by the quarantine step itself, so the copy on
        # main can be one run older than this code and still be a clean shape. They are exercised by
        # tests/test_a_released_row_leaves_only_past_the_window.py; here the rule is "no key that is not on the list".
        measured = {'cleared_max_age_min', 'cleared_max_age_key'}
        self.assertEqual(set(st) - measured, required)
        self.assertTrue(set(st) <= required | measured, 'a key this file does not document is not allowed in')
        self.assertEqual((st['max_rows'], st['max_hours']), (Q.MAX_ROWS, Q.MAX_HOURS))


class TheCountersDescribeTheRowsThatSurvived(unittest.TestCase):
    """A held-back row left the counters naming a row the document does not carry: 1064 in a file of 1063."""

    def test_a_held_back_row_is_not_counted(self):
        built = [row('a|1', 'two-source', kickoff_source_kind='own_read',
                     follow_reason='competition', followed=True),
                 row('b|2', kickoff_source_kind='own_read',
                     follow_reason='competition_not_followed', followed=False)]
        doc = {'matches': built,
               'kickoff_origins': {'rows': 2, 'by_kind': {'own_read': 2}},
               'follow_filter': {'counts': {'rows': 2, 'followed': 1, 'not_followed': 1,
                                            'unclassified': 0, 'reasons': {}}}}
        out, st = Q.quarantine(doc, None, {'matches': []}, FAMILY, None, NOW)
        self.assertEqual(st['held_back'], 1)
        self.assertEqual(len(out['matches']), 1)
        self.assertEqual(out['kickoff_origins']['rows'], len(out['matches']))
        self.assertEqual(sum(out['kickoff_origins']['by_kind'].values()), len(out['matches']))
        counts = out['follow_filter']['counts']
        self.assertEqual(counts['rows'], len(out['matches']))
        self.assertEqual(counts['followed'] + counts['not_followed'] + counts['unclassified'], len(out['matches']))
        self.assertEqual(counts['reasons'], {'competition_not_followed': 1, 'unclassified': 0})


class ALatinChannelNameCostsTheFieldNotTheRow(unittest.TestCase):
    """A match that disappears because its channel name is not Arabic is a worse answer than the match with no channel.

    The row keeps the name it does have, in channel_name_unresolved, so the empty field is a stated fact. The check
    reads that evidence: a row that says it is unresolved without carrying the name is still a failure.
    """

    def test_the_row_publishes_with_the_field_cleared(self):
        built = [row('a|1', channel_ar='beIN Xtra 7', channel_provenance='satellite')]
        doc, st = run(built, published=None)
        self.assertEqual(len(doc['matches']), 1, 'the row was published')
        r = doc['matches'][0]
        self.assertIsNone(r['channel_ar'])
        self.assertEqual(r['channel_name_unresolved'], 'beIN Xtra 7')
        self.assertEqual(st['cleared'], [{'match_key': 'a|1', 'field': 'channel_ar',
                                          'value': 'beIN Xtra 7', 'filled_from': 'match_channels',
                                          'writer': 'satellite', 'state': 'cleared_this_run',
                                          'filled_at': '2026-12-09T12:00:00Z'}])
        self.assertEqual(st['cleared_this_run'], 1)
        self.assertEqual(st['released'], 0)
        self.assertEqual(st['held_back'], 0)

    def test_a_row_that_says_unresolved_without_the_name_still_fails(self):
        f = C.row_failures_of(row('a|1', channel_ar=None, channel_name_unresolved=''),
                              {'a|1': {'match_key': 'a|1', 'channel': 'بي إن 1'}}, FAMILY)
        self.assertEqual([x['test'] for x in f], [C.EMPTY_CHANNEL])
        self.assertEqual(C.row_failures_of(row('a|1', channel_ar=None, channel_name_unresolved='beIN Xtra 7'),
                                           {'a|1': {'match_key': 'a|1', 'channel': 'بي إن 1'}}, FAMILY), [])

    def test_a_row_with_another_failure_is_still_held(self):
        built = [row('a|1', 'two-source', channel_ar='beIN Xtra 7')]
        doc, st = run(built, published=None)
        self.assertEqual(len(doc['matches']), 0)
        self.assertEqual(st['held_back'], 1)

    def test_an_empty_field_with_a_latin_name_in_the_lane_publishes(self):
        """The centre has no name and the channels lane has a Latin one: the row carries that name and publishes.

        An Arabic name in the lane is a field we can fill, so it stays a hold - clearing it would hide a name we have.
        """
        built = [row('a|1', channel_ar=None)]
        doc, st = run(built, published=None, channels={'matches': [{'match_key': 'a|1', 'channel': 'beIN Xtra 7'}]})
        self.assertEqual(len(doc['matches']), 1)
        self.assertEqual(doc['matches'][0]['channel_name_unresolved'], 'beIN Xtra 7')
        self.assertEqual(st['cleared'][0]['value'], 'beIN Xtra 7')
        doc2, st2 = run([row('a|1', channel_ar=None)], published=None,
                        channels={'matches': [{'match_key': 'a|1', 'channel': 'بي إن 1'}]})
        self.assertEqual(len(doc2['matches']), 1, 'a match does not disappear because a channel field was empty')
        self.assertEqual(doc2['matches'][0]['channel_ar'], 'بي إن 1')
        self.assertEqual(doc2['matches'][0]['channel_source'], 'match_channels')
        self.assertEqual(st2['held_back'], 0)
        self.assertEqual(st2['held_for_a_field'], [])

    def test_the_centre_state_is_left_as_the_centre_wrote_it(self):
        """The lane having a name does not make the source have announced one."""
        built = [row('a|1', channel_ar=None, channel_state='not_published_yet')]
        doc, _ = run(built, published=None, channels={'matches': [{'match_key': 'a|1', 'channel': 'ثمانية 2'}]})
        self.assertEqual(doc['matches'][0]['channel_state'], 'not_published_yet')


if __name__ == '__main__':
    unittest.main()
