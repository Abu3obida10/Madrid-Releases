#!/usr/bin/env python3
"""A row that says a commentator is announced names somebody, and the step that empties the field moves the state.

2026-12-13 (parent): "announced + اسم فاضي = حالة مستحيلة" - and the rule behind it, that any step which edits a
field edits the state that describes it in the same step. The builder had one step that did not: the rule that
moves a language description out of the name field wrote the state only when the row carried no state at all, so
a row already called `announced` kept the word after the name left the field. Measured on the served file, one
row: `2026-12-10|17:45|ys:9754|ys:9885`, where `commentator_ar` held «تعليق انجليزي».

Two halves are checked here: the step moves the state, and the measurement on the published file reads zero.
"""
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load('build_match_center')
G = _load('guard_announced_needs_a_name')

LANGUAGE = 'تعليق انجليزي'


def row(state='announced', name=LANGUAGE, page_state='page_printed_the_name', read='2026-12-10T20:26:17Z'):
    rec = {'match_key': '2026-12-10|17:45|ys:9754|ys:9885',
           'commentator_ar': name, 'commentator_state': state,
           'commentator_page_state': page_state,
           'commentator_read_at_utc': read, 'read_at_utc': read,
           'commentators': []}
    return rec


class TheStepMovesTheState(unittest.TestCase):
    def test_announced_does_not_survive_the_name_leaving_the_field(self):
        rec = row()
        self.assertEqual(B.a_language_is_not_a_name(rec), 1)
        self.assertIsNone(rec['commentator_ar'])
        self.assertNotEqual(rec['commentator_state'], 'announced')

    def test_the_word_it_carried_is_kept_beside_the_new_one(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_state_was'], 'announced')

    def test_the_page_that_printed_a_language_printed_no_person(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_a_page_with_no_read_clock_is_a_gap_not_a_read(self):
        rec = row(read=None)
        rec.pop('read_at_utc')
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_page_state'], 'never_attempted')

    def test_the_finding_itself_is_kept(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_language_note'], LANGUAGE)

    def test_a_second_run_changes_nothing(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        after = dict(rec)
        self.assertEqual(B.a_language_is_not_a_name(rec), 0)
        self.assertEqual(rec, after)

    def test_a_real_name_is_left_alone(self):
        rec = row(name='فهد عريشي')
        self.assertEqual(B.a_language_is_not_a_name(rec), 0)
        self.assertEqual(rec['commentator_ar'], 'فهد عريشي')
        self.assertEqual(rec['commentator_state'], 'announced')


class TheMeasurementReadsZero(unittest.TestCase):
    def payload(self, *rows):
        return {'matches': list(rows)}

    def test_a_named_announced_row_is_not_a_contradiction(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_state': 'announced',
                                  'commentator_ar': 'فهد عريشي'}))
        self.assertEqual(r['no_name_anywhere'], 0)

    def test_an_announced_row_with_no_name_is_one(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_state': 'announced',
                                  'commentator_ar': None}))
        self.assertEqual(r['no_name_anywhere'], 1)
        self.assertEqual(r['keys'], ['a'])

    def test_a_name_in_the_channel_entries_counts_as_a_name(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_state': 'announced', 'commentator_ar': None,
                                  'commentators': [{'commentator_ar': 'فهد عريشي', 'channel_ar': 'x'}]}))
        self.assertEqual(r['no_name_anywhere'], 0)
        # the card draws the empty field, so the narrower question still says one
        self.assertEqual(r['empty_field'], 1)

    def test_a_row_with_no_state_is_a_different_question(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_ar': None}))
        self.assertEqual(r['no_name_anywhere'], 0)


class AWithdrawnNameTakesItsStateWithIt(unittest.TestCase):
    """The lane stops announcing a name: the name goes, and the word beside it goes in the same step.

    Measured 2026-12-13: the 14:45Z fill file withdrew three names the published centre still carried -
    رياض الحمروني, فهد عريشي, عبدالله الشهري - and the branch that cleared them left `announced` on the row,
    which is the impossible pair this file was written for. Not merged; the branch is fixed and measured here.
    """

    def fill(self, rows):
        import tempfile
        fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'rows': rows}, fh, ensure_ascii=False)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return fh.name

    def centre_row(self, **kw):
        rec = {'match_key': '2026-12-13|14:30|ys:9905|ys:8358', 'commentator_ar': 'رياض الحمروني',
               'commentator_state': 'announced', 'commentator_source': 'commentator_fill.json:announced',
               'commentator_page_state': 'page_printed_the_name',
               'commentator_read_at_utc': '2026-12-12T10:04:47Z'}
        rec.update(kw)
        return rec

    def withdrawn_by_a_read(self):
        """A fill row that says the lane read the fixture's page and the page printed nobody.

        2026-12-14 (parent): this fixture used to be a row with no name and no read at all, and the branch was
        asserted to withdraw the name off it. A row that has not looked says nothing about a name another lane
        read, so the withdrawal now has to stand on a read: the page, the moment, and the block that came back
        empty. The state bookkeeping this class was written for is unchanged.
        """
        return [{'match_key': '2026-12-13|14:30|ys:9905|ys:8358', 'state': 'not_published_yet',
                 'read_at': '2026-12-13T14:45:00Z',
                 'page_url': 'https://www.ysscores.com/ar/match/5868163/Al-Riyadh-vs-Al-Hilal',
                 'name_checked_no_name': {'source_url': 'https://www.ysscores.com/ar/match/5868163/Al-Riyadh-vs-Al-Hilal',
                                          'read_at_utc': '2026-12-13T14:45:00Z', 'read_from': 'commentator_lane'}}]

    def test_a_row_that_never_looked_does_not_withdraw_the_name(self):
        path = self.fill([{'match_key': '2026-12-13|14:30|ys:9905|ys:8358', 'state': 'not_published_yet'}])
        rec = self.centre_row()
        B.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_ar'], 'رياض الحمروني')
        self.assertEqual(rec['commentator_state'], 'announced')
        self.assertIn('no_page', rec['commentator_absence_refused']['why'])

    def test_a_withdrawal_does_not_leave_announced_on_an_empty_field(self):
        path = self.fill(self.withdrawn_by_a_read())
        rec = self.centre_row()
        B.apply_announced_commentators([rec], path)
        self.assertIsNone(rec['commentator_ar'])
        self.assertEqual(rec['commentator_state'], 'not_listed')

    def test_the_word_and_the_name_it_took_off_are_both_kept(self):
        path = self.fill(self.withdrawn_by_a_read())
        rec = self.centre_row()
        B.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_state_was'], 'announced')
        self.assertEqual(rec['commentator_was'], 'رياض الحمروني')
        self.assertEqual(rec['commentator_source_was'], 'commentator_fill.json:announced')

    def test_the_page_stops_claiming_it_printed_the_name(self):
        path = self.fill(self.withdrawn_by_a_read())
        rec = self.centre_row()
        B.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_a_row_with_no_read_clock_is_a_gap_not_a_read(self):
        path = self.fill(self.withdrawn_by_a_read())
        rec = self.centre_row(commentator_read_at_utc=None)
        rec.pop('read_at_utc', None)
        B.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_page_state'], 'never_attempted')

    def test_a_name_the_file_still_announces_is_written_with_its_state(self):
        path = self.fill([{'match_key': '2026-12-13|14:30|ys:9905|ys:8358', 'state': 'announced',
                           'commentator_ar': 'فهد عريشي'}])
        rec = self.centre_row(commentator_ar=None, commentator_state='not_listed')
        B.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_ar'], 'فهد عريشي')
        self.assertEqual(rec['commentator_state'], 'announced')


if __name__ == '__main__':
    unittest.main()
