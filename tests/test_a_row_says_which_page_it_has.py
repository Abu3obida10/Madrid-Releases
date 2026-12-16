#!/usr/bin/env python3
"""One label said "no page" about eight different situations. Each one now says what it is.

2026-12-10: `page_not_recorded` counted the names with no page and said nothing about
why, so a page that was read and printed nobody, a page that failed to read, a page a committed file holds but
which does not match the pair, a source that publishes no commentator for a finished match, and a fixture with no
page at all all read the same. The row now carries `commentator_page_state` and the page behind it, so the
question "why has this match no commentator?" has an answer on the row.
"""
import importlib.util
import io
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

KEY = '2026-12-05|15:00|ys:8463|ys:9902'
NAME = 'محمد بركات'
PAGE = 'https://www.filgoal.com/matches/374223'
WHEN = '2026-12-09T22:58:31Z'
YS = 'https://www.ysscores.com/ar/match/5795550/Leeds-United-vs-Ipswich-Town'


def row(**kw):
    rec = {'match_key': KEY, 'commentator_ar': NAME, 'status': 'finished', 'source_url': YS,
           'read_at_utc': WHEN, 'commentator_provenance': {'source': 'match_channels'}}
    rec.update(kw)
    return rec


def page(**kw):
    out = {'name_ar': '', 'source_url': PAGE, 'read_at_utc': WHEN, 'error': '',
           'read_from': 'data/filgoal_match_pages.json'}
    out.update(kw)
    return out


class TheEightStates(unittest.TestCase):
    def test_a_page_that_printed_the_same_name_is_a_confirmation(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page(name_ar=NAME)})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')
        self.assertEqual(rec['commentator_page_evidence']['name_ar'], NAME)

    def test_a_page_that_printed_another_name_keeps_both_names(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page(name_ar='جواد بده')})
        self.assertEqual(rec['commentator_page_state'], 'sources_disagree')
        ev = rec['commentator_page_evidence']
        self.assertEqual(ev['name_on_the_card'], NAME)
        self.assertEqual(ev['name_on_the_page'], 'جواد بده')

    def test_a_page_that_printed_nobody_says_so_with_its_time(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page()})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')
        self.assertEqual(rec['commentator_page_evidence']['read_at_utc'], WHEN)

    def test_a_failed_read_keeps_the_error(self):
        rec = row(source_url='https://www.kooora.com/?m=1')
        B.settle_commentator_page_state(rec, {}, {KEY: page(error='HTTP 503')})
        self.assertEqual(rec['commentator_page_state'], 'page_read_failed')
        self.assertEqual(rec['commentator_page_evidence']['error'], 'HTTP 503')

    def test_a_page_in_a_store_that_could_not_be_attached_is_not_a_missing_page(self):
        rec = row(source_url='')
        B.settle_commentator_page_state(
            rec, {KEY: [(B.person_name.norm(NAME), 'https://x/1', WHEN, 'pipeline/channel_evidence.json',
                         'source', 'commentator')]}, {})
        self.assertEqual(rec['commentator_page_state'], 'page_in_store_not_attached')
        self.assertEqual(rec['commentator_page_evidence']['read_from'], 'pipeline/channel_evidence.json')

    def test_a_source_that_publishes_no_commentator_for_a_finished_match_says_that(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')
        self.assertIn('no broadcaster', rec['commentator_page_evidence']['why'])

    def test_a_fixture_with_no_page_at_all_says_no_link(self):
        rec = row(source_url='')
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'no_link')

    def test_a_fixture_whose_own_page_carries_no_name_says_so(self):
        rec = row(source_url='https://www.kooora.com/?m=1')
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'fixture_page_carries_no_name')

    def test_a_row_that_has_the_page_for_its_name_says_so(self):
        # 2026-12-10: popping the state left 108 published rows with none, so a reader could not tell a row whose
        # page was read from a row nobody had looked at. The page is the statement - so the row states it.
        rec = row(commentator_provenance={'source_url': PAGE, 'read_at_utc': WHEN},
                  commentator_page_state='fixture_page_carries_no_name', commentator_page_evidence={'x': 1})
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')
        self.assertNotIn('commentator_page_evidence', rec)

    def test_the_state_does_not_move_once_the_page_is_the_statement(self):
        rec = row(commentator_provenance={'source_url': PAGE, 'read_at_utc': WHEN})
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')
        self.assertEqual(B.settle_commentator_page_state(rec, {}, {}), 0)

    def test_a_row_with_no_name_says_what_happened_to_its_page(self):
        # 2026-12-10: this used to assert no state, which is how 425 rows ended up unable to say whether anybody
        # had looked. A row read at a time says so; a row nobody tried says `not_attempted`.
        rec = row(commentator_ar=None)
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_a_legacy_key_finds_the_page(self):
        rec = row(match_key='2026-12-05|15:00|ys:1|ys:2', legacy_keys=['old|key'])
        B.settle_commentator_page_state(rec, {}, {'old|key': page()})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_the_state_moves_when_the_page_arrives(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')
        B.settle_commentator_page_state(rec, {}, {KEY: page(name_ar=NAME)})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')


class TheLineCountsTheStates(unittest.TestCase):
    def test_every_state_is_counted_on_the_line(self):
        rows = [row(commentator_page_state='page_read_no_name'),
                row(commentator_page_state='page_read_no_name'),
                row(commentator_page_state='page_read_failed'),
                row(commentator_provenance={'source_url': PAGE, 'read_at_utc': WHEN}),
                {'commentator_ar': None}]
        line = B.commentator_provenance_line(rows)
        self.assertIn('4 named', line)
        self.assertIn('page_read_no_name 2', line)
        self.assertIn('page_read_failed 1', line)

    def test_the_states_are_the_documented_ones(self):
        # 2026-12-13 (parent): `never_attempted` is the word for a row nobody tried, and it sits beside
        # `page_read_no_name` so the read case and the gap of ours are never one number again. `not_attempted` is
        # still read on older files but this file no longer writes it.
        self.assertIn('never_attempted', B.COMMENTATOR_PAGE_STATES)
        self.assertEqual(len(B.COMMENTATOR_PAGE_STATES), len(set(B.COMMENTATOR_PAGE_STATES)))


class ARowWithNoNameSaysWhetherAnybodyLooked(unittest.TestCase):
    """The state was written only for rows that had a name, so 425 rows could not say if anybody had looked."""

    def test_a_row_with_a_read_time_was_read_and_named_nobody(self):
        rec = row(commentator_ar=None, read_at_utc=WHEN)
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_a_row_with_no_read_time_says_never_attempted_not_no_link(self):
        rec = row(commentator_ar=None, read_at_utc='')
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'never_attempted')

    def test_a_row_that_already_says_which_it_is_also_says_which_the_page_is(self):
        """Two fields, two facts - owner 2026-12-13 07:00: the collector's label and the page's own state.

        This test used to assert the opposite: a row carrying a flat `commentator_state` was left alone, so the page
        field was never written beside it. The owner reversed that after seeing what it would cost - 733 of the 806
        served rows carry both fields, and `commentator_page_state` is the only one that says whether the page was ever
        opened. Removing it to avoid a repeated label would lose a measurement, not a duplicate: `announced` sits beside
        six different page states on the served file (page_printed_the_name 159, page_read_no_name 98,
        source_publishes_no_commentator 73, no_link 19, page_read_failed 5, fixture_page_carries_no_name 2), so neither
        field is derived from the other and neither can stand for both.
        """
        rec = row(commentator_ar=None, commentator_state='not_listed', read_at_utc=WHEN)
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_state'], 'not_listed')
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_a_row_that_says_only_which_the_page_is_does_not_get_the_collector_label(self):
        # the separation runs both ways: this function owns the page's state and never invents the collector's label
        rec = row(commentator_ar=None, commentator_page_state='page_read_no_name')
        rec.pop('commentator_state', None)
        B.settle_commentator_page_state(rec, {}, {})
        self.assertIsNone(rec.get('commentator_state'))
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')


class NoReadTimeWithoutTheStoreItCameFrom(unittest.TestCase):
    """A read time with no store behind it is a claim nobody can check.

    `source_url` says a page exists and `read_from` says a page came out of a store and was read. The two were
    sharing one field, so a row could say it read a page at a moment and never say where the page came from.
    Every branch is walked here, because a guard that only passes on the branches someone remembered is not a
    guard.
    """

    def branches(self):
        return [
            (row(), {}, {KEY: page(name_ar=NAME)}),
            (row(), {}, {KEY: page(name_ar='جواد بده')}),
            (row(), {}, {KEY: page()}),
            (row(source_url='https://www.kooora.com/?m=1'), {}, {KEY: page(error='HTTP 503')}),
            (row(source_url=''),
             {KEY: [(B.person_name.norm(NAME), 'https://x/1', WHEN, 'pipeline/channel_evidence.json', 'source',
                     'commentator')]}, {}),
            (row(), {}, {KEY: {'source_url': '', 'read_at_utc': '', 'error': 'no_candidate_page_verified',
                               'read_from': 'data/filgoal_match_pages.json'}}),
            (row(), {}, {}),
            (row(source_url='https://www.kooora.com/?m=1'), {}, {}),
            (row(source_url=''), {}, {}),
            (row(commentator_ar=None), {}, {}),                      # read, and printed nobody
            (row(commentator_ar=None, read_at_utc=''), {}, {}),      # nobody looked: the row says so
            # 2026-12-14 (parent): a page that printed the name in a table and one that printed it in a block are
            # two different reads, and the state says which. Every word in the closed set is reached by a branch.
            (row(commentator_page_layout='block',
                 commentator_provenance={'source': 'match_channels', 'source_url': PAGE, 'read_at_utc': WHEN}), {}, {}),
            (row(commentator_page_layout='table',
                 commentator_provenance={'source': 'match_channels', 'source_url': PAGE, 'read_at_utc': WHEN}), {}, {}),
        ]

    def test_the_branches_reach_every_state_in_the_closed_set(self):
        seen = set()
        for rec, index, pages in self.branches():
            B.settle_commentator_page_state(rec, index, pages)
            seen.add(rec.get('commentator_page_state'))
        self.assertEqual(seen, set(B.COMMENTATOR_PAGE_STATES))

    def test_a_read_time_always_names_the_store_it_came_from(self):
        for rec, index, pages in self.branches():
            B.settle_commentator_page_state(rec, index, pages)
            ev = rec.get('commentator_page_evidence') or {}
            if (ev.get('read_at_utc') or '').strip():
                self.assertTrue((ev.get('read_from') or '').strip(),
                                '%s claims a read at %s and names no store'
                                % (rec.get('commentator_page_state'), ev.get('read_at_utc')))

    def test_the_store_it_names_is_a_file_in_the_repo(self):
        for rec, index, pages in self.branches():
            B.settle_commentator_page_state(rec, index, pages)
            ev = rec.get('commentator_page_evidence') or {}
            src = (ev.get('read_from') or '').strip()
            if src:
                self.assertTrue(os.path.exists(os.path.join(ROOT, src)), src)


class AFailedAttemptOnOneStoreSaysNothingAboutTheRowsOwnPage(unittest.TestCase):
    """The page store's own failure is not a verdict on the page the row carries."""

    STORE_FAILURE = {'source_url': '', 'read_at_utc': '', 'error': 'no_candidate_page_verified',
                     'read_from': 'data/filgoal_match_pages.json'}

    def test_a_finished_match_on_the_ysscores_page_says_the_source_publishes_none(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: dict(self.STORE_FAILURE)})
        self.assertEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')
        ev = rec['commentator_page_evidence']
        self.assertEqual(ev['page_store_error'], 'no_candidate_page_verified')
        self.assertNotIn('read_at_utc', ev)

    def test_a_fixture_with_no_page_anywhere_says_no_link_even_after_a_failed_attempt(self):
        rec = row(source_url='')
        B.settle_commentator_page_state(rec, {}, {KEY: dict(self.STORE_FAILURE)})
        self.assertEqual(rec['commentator_page_state'], 'no_link')
        self.assertNotIn('commentator_page_evidence', rec)

    def test_a_page_that_was_read_beats_the_source_rule(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page()})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_the_page_the_row_carries_is_not_a_page_we_read(self):
        rec = row(source_url='https://www.kooora.com/?m=1')
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'fixture_page_carries_no_name')
        self.assertNotIn('read_at_utc', rec['commentator_page_evidence'])


class ASourcePageReadInFullSaysWhetherItCarriesACommentator(unittest.TestCase):
    """A page walked in full is a stronger answer than a sample, and it is spent only on the page it read."""

    STORE = 'data/source_page_reads.json'
    URL = 'https://webws.365scores.com/web/game/?gameId=4886688'
    KEY365 = '2026-11-29|13:00|ys:165086|ys:7866'

    def reads(self, page_over=None, **finding_over):
        page = {'match_key': self.KEY365, 'game_id': '4886688', 'source_url': self.URL,
                'read_at_utc': WHEN, 'nodes': 1256, 'matching_keys': 0}
        page.update(page_over or {})
        finding = {'claim': 'the 365scores match page carries no commentator field',
                   'evidence': '4 pages, full payload walked, 0 keys, positive control on .game.venue and .game.officials',
                   'pages': {self.KEY365: page}}
        finding.update(finding_over)
        return {'webws.365scores.com': finding}

    def test_the_row_names_the_page_the_time_and_the_store(self):
        rec = row(source_url=self.URL, match_key=self.KEY365)
        B.settle_commentator_page_state(rec, {}, {}, self.reads())
        self.assertEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')
        ev = rec['commentator_page_evidence']
        self.assertEqual(ev['read_from'], self.STORE)
        self.assertEqual(ev['read_at_utc'], WHEN)
        self.assertIn('no commentator field', ev['why'])
        self.assertIn('positive control', ev['evidence'])

    def test_a_fixture_whose_page_was_not_read_borrows_nothing(self):
        rec = row(source_url=self.URL, match_key='2026-12-01|10:00|ys:1|ys:2')
        B.settle_commentator_page_state(rec, {}, {}, self.reads())
        self.assertNotEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')

    def test_a_read_of_another_page_on_the_same_host_does_not_apply(self):
        rec = row(source_url='https://webws.365scores.com/web/game/?gameId=999999', match_key=self.KEY365)
        B.settle_commentator_page_state(rec, {}, {}, self.reads())
        self.assertNotEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')

    def test_a_match_that_has_not_finished_borrows_nothing(self):
        rec = row(source_url=self.URL, match_key=self.KEY365, status='not_started')
        B.settle_commentator_page_state(rec, {}, {}, self.reads())
        self.assertNotEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')

    def test_the_store_on_disk_carries_the_size_of_its_own_evidence(self):
        doc = json.load(io.open(os.path.join(ROOT, self.STORE), encoding='utf-8'))
        self.assertTrue(doc['findings'])
        for host, finding in doc['findings'].items():
            self.assertTrue(finding.get('claim'), host)
            self.assertIn('positive control', finding.get('evidence', ''), host)
            self.assertTrue(finding['pages'], host)
            for page in finding['pages']:
                self.assertTrue(page.get('read_at_utc'), host)
                self.assertTrue(page.get('game_id'), host)
                self.assertEqual(page.get('matching_keys'), 0, host)
                self.assertGreater(page.get('nodes') or 0, 0, host)
                control = ' '.join(page.get('positive_control') or {})
                self.assertIn('venue', control, host)
                self.assertIn('officials', control, host)


class AnEntryThatOnlySaysErrorIsNotAResult(unittest.TestCase):
    """The search stops at a result, not at the first key that happens to have an entry."""

    def test_a_failed_entry_under_the_rows_own_key_does_not_shadow_the_page_under_a_legacy_key(self):
        rec = row(match_key='new|key', legacy_keys=['old|key'])
        B.settle_commentator_page_state(rec, {}, {'new|key': page(name_ar='', source_url='', read_at_utc='',
                                                                 error='no_candidate_page_verified'),
                                                  'old|key': page(name_ar=NAME)})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')
        self.assertEqual(rec['commentator_page_evidence']['name_ar'], NAME)

    def test_a_page_read_with_no_name_under_a_legacy_key_is_still_found(self):
        rec = row(match_key='new|key', legacy_keys=['old|key'])
        B.settle_commentator_page_state(rec, {}, {'new|key': page(name_ar='', source_url='', read_at_utc='',
                                                                 error='no_candidate_page_verified'),
                                                  'old|key': page()})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_an_error_with_nothing_else_still_says_the_read_failed(self):
        rec = row(match_key='new|key', source_url='https://www.kooora.com/?m=1')
        B.settle_commentator_page_state(rec, {}, {'new|key': page(name_ar='', source_url='', read_at_utc='',
                                                                 error='HTTP 503')})
        self.assertEqual(rec['commentator_page_state'], 'page_read_failed')
        self.assertEqual(rec['commentator_page_evidence']['error'], 'HTTP 503')


class AChannelPageIsNotEvidenceAboutACommentator(unittest.TestCase):
    """A page fetched to answer the channel question may not answer the commentator one."""

    CHANNEL = ('', 'https://www.flysat.com/channel/28154', WHEN, 'data/channel_fill.json', 'source', 'channel')
    PRINTED = (B.person_name.norm(NAME), 'https://www.filgoal.com/matches/375623', WHEN,
               'data/filgoal_match_pages.json', 'source', 'commentator')

    def test_a_channel_page_alone_does_not_say_a_commentator_page_sits_in_the_store(self):
        rec = row()
        B.settle_commentator_page_state(rec, {KEY: [self.CHANNEL]}, {})
        self.assertNotEqual(rec['commentator_page_state'], 'page_in_store_not_attached')
        self.assertEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')
        self.assertNotIn('name_in_store', rec['commentator_page_evidence'])

    def test_a_channel_page_alone_is_not_a_page_read_that_printed_nobody(self):
        rec = row(source_url='')
        B.settle_commentator_page_state(rec, {KEY: [self.CHANNEL]}, {})
        self.assertNotEqual(rec['commentator_page_state'], 'page_read_no_name')
        self.assertEqual(rec['commentator_page_state'], 'no_link')

    def test_a_row_holding_a_channel_page_and_a_commentator_page_takes_the_commentator(self):
        rec = row(source_url='')
        B.settle_commentator_page_state(rec, {KEY: [self.CHANNEL, self.PRINTED]}, {})
        self.assertEqual(rec['commentator_page_state'], 'page_in_store_not_attached')
        self.assertEqual(rec['commentator_page_evidence']['read_from'], 'data/filgoal_match_pages.json')
        self.assertEqual(rec['commentator_page_evidence']['source_url'], self.PRINTED[1])

    def test_a_page_we_read_outranks_a_channel_page_in_the_store(self):
        rec = row()
        B.settle_commentator_page_state(rec, {KEY: [self.CHANNEL]}, {KEY: page(name_ar=NAME)})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')
        self.assertEqual(rec['commentator_page_evidence']['read_from'], 'data/filgoal_match_pages.json')

    def test_the_provenance_line_does_not_read_a_channel_page_as_a_check_that_printed_nobody(self):
        rec = row(source_url='')
        B.settle_commentator_provenance(rec, {'pairs': []}, {KEY: [self.CHANNEL]})
        self.assertNotIn('name_checked_no_name', rec['commentator_provenance'])


class TheIndexSaysWhichQuestionEachPageAnswered(unittest.TestCase):
    """`page_kind` comes from the file and from whether the entry carries the name."""

    def build(self, files):
        real = B.load
        B.load = lambda p: files.get(os.path.basename(p), {})
        try:
            return B.load_commentator_page_index()
        finally:
            B.load = real

    def test_a_channel_file_entry_without_a_name_is_a_channel_page(self):
        idx = self.build({'channel_fill.json': {'rows': [{'match_key': KEY, 'commentator_ar': '',
                                                          'source_url': 'https://x/1', 'checked_at': WHEN}]}})
        self.assertEqual(idx[KEY][0][5], 'channel')

    def test_a_channel_file_entry_that_carries_the_name_is_a_commentator_page(self):
        idx = self.build({'channel_fill.json': {'rows': [{'match_key': KEY, 'commentator_ar': NAME,
                                                          'source_url': 'https://x/1', 'checked_at': WHEN}]}})
        self.assertEqual(idx[KEY][0][5], 'commentator')

    def test_a_filgoal_page_that_printed_nobody_is_still_a_commentator_page(self):
        idx = self.build({'filgoal_match_pages.json': {'matches': {KEY: {
            'source_url': 'https://www.filgoal.com/matches/1', 'read_at_utc': WHEN, 'aux': {}}}}})
        self.assertEqual(idx[KEY][0][5], 'commentator')


if __name__ == '__main__':
    unittest.main()
