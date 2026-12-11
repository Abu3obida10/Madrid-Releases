"""A row that names a commentator has to say whether anyone confirmed it.

Pipeline parent 2026-12-11: `2026-12-11|17:30|ys:8577|ys:2530` published the name خالد المديفر from the tvguide
pair and carried no `commentator_state` at all, so the file said "here is a commentator" and hid whether a source
stood behind the name. On the file this patch replaces, 735 of 1051 rows carried no state: a card could not tell
"not announced yet" from "nobody looked", which is the same distinction the channel lane already had to draw.

The state is derived from what the row itself carries, and it is never absent:
  a name with a recorded source           -> announced
  a name nobody recorded a source for     -> unknown   (a name you cannot re-check is not a confirmation)
  a list read that printed nobody         -> not_listed
  a page read that named no commentator   -> not_announced_yet
  nothing recorded at all                 -> unknown
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('cm_comm_state', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)


def row(key='k', name=None, source=None, pairs=None, read_at=None, state=None):
    r = {'match_key': key}
    if name is not None:
        r['commentator_ar'] = name
    if source is not None:
        r['commentator_ar_source'] = source
    if pairs is not None:
        r['pairs'] = pairs
    if read_at:
        r['read_attempted_at'] = read_at
    if state is not None:
        r['commentator_state'] = state
    return r


def pair(name=None, label=None, sources=None):
    p = {'channel': 'قناة'}
    if name is not None:
        p['commentator'] = name
    if label is not None:
        p['source_label'] = label
    if sources is not None:
        p['sources'] = sources
    return p


class TheStateFollowsTheEvidence(unittest.TestCase):
    def test_a_name_with_a_recorded_source_is_announced(self):
        # the row this patch was built for: the name came from the tvguide pair and nothing wrote a state
        r = row(name='خالد المديفر', pairs=[pair(name='خالد المديفر', label='live-feed.net/tv-guide',
                                                 sources=['live-feed.net/tv-guide (read 2026-12-10T23:38:36Z)'])])
        cm.write_commentator_state([r])
        self.assertEqual(r['commentator_state'], 'announced')

    def test_a_name_with_no_recorded_source_is_unknown_not_announced(self):
        # a name nobody can re-check is not a confirmation: the row says so instead of borrowing the word
        r = row(name='محمد نضال', pairs=[pair(name='محمد نضال')])
        out = cm.write_commentator_state([r])
        self.assertEqual(r['commentator_state'], 'unknown')
        self.assertEqual(out['before'], {'absent': 1})

    def test_a_list_read_that_named_nobody_is_not_listed(self):
        r = row(pairs=[pair()])
        cm.write_commentator_state([r])
        self.assertEqual(r['commentator_state'], 'not_listed')

    def test_a_page_read_that_named_no_commentator_is_not_announced_yet(self):
        r = row()
        cm.write_commentator_state([r], {'k': {'read_at_utc': '2026-12-11T04:51:55Z'}})
        self.assertEqual(r['commentator_state'], 'not_announced_yet')

    def test_nothing_recorded_is_unknown(self):
        r = row()
        cm.write_commentator_state([r])
        self.assertEqual(r['commentator_state'], 'unknown')

    def test_a_word_for_having_nothing_is_not_a_name(self):
        r = row(name='غير مدرج', source='ysscores')
        cm.write_commentator_state([r])
        self.assertEqual(r['commentator_state'], 'unknown')


class AnnouncedIsNotInherited(unittest.TestCase):
    def test_a_carried_announced_with_no_name_is_refused(self):
        # the centre's 2026-12-10 rule, run on this file: a state written by an earlier build outlived every
        # rebuild that had no name for the row, so a row with no name never keeps the word
        r = row(state='announced')
        out = cm.write_commentator_state([r])
        self.assertEqual(r['commentator_state'], 'unknown')
        self.assertEqual(out['refused_announced'], 1)

    def test_a_carried_read_survives_this_runs_silence(self):
        # a build that says nothing about a fixture does not undo a read an earlier build recorded
        r = row(state='not_announced_yet')
        cm.write_commentator_state([r])
        self.assertEqual(r['commentator_state'], 'not_announced_yet')


class NoRowLeavesWithoutOne(unittest.TestCase):
    def test_every_row_ends_with_a_state_in_the_vocabulary(self):
        rows = [row('a', name='س', source='ysscores'), row('b', name='س'), row('c', pairs=[pair()]),
                row('d'), row('e', state='announced')]
        out = cm.write_commentator_state(rows, {'d': {'read_at_utc': '2026-12-11T04:51:55Z'}})
        for r in rows:
            self.assertIn(r['commentator_state'], cm.COMMENTATOR_STATES, r['match_key'])
        self.assertEqual(sum(out['after'].values()), len(rows))
        self.assertNotIn('absent', out['after'])


if __name__ == '__main__':
    unittest.main()
