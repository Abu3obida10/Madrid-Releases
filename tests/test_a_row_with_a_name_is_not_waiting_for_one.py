"""A row that carries a commentator is not a row waiting for one.

2026-12-10: four published rows in match_channels.json read `commentator_state: not_announced_yet` with a
commentator named on the same row. The name arrived from one lane and the word from another: the fill wrote its own
row's word - "nothing announced" - onto a row it had not looked at, and nothing in the writer compared the word to
the name beside it. The rule here is one line: a row that names a commentator cannot say nobody has been named yet.
The name stays; the word follows it.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import merge_channel_fill as M  # noqa: E402

ROW = {'match_key': '2026-12-07|19:00|a|b', 'channel_state': 'announced', 'source': 'flysat',
       'source_url': 'https://flysat.example/1', 'checked_at': '2026-12-07T03:20:00+02:00',
       'channel_ar': 'الجزائرية السادسة', 'network_ar': '', 'commentator_ar': '', 'channel_id': 'algeria-six',
       'channel_id_source': 'channels_frequencies.json registry', 'note': ''}

# The four rows as published on 2026-12-10: the name on the row, the word from the fill row beside it.
PUBLISHED = [
    ('2026-12-06|13:00|ys:8371|ys:10268', 'محمد نضال', 'beIN SPORTS 4'),
    ('2026-12-06|14:00|ys:10242|ys:9748', 'جواد بدة', 'beIN Xtra 1'),
    ('2026-12-06|14:00|ys:10261|ys:8472', 'عامر الخوذيري', 'beIN SPORTS 1'),
    ('2026-12-06|14:00|ys:8668|ys:9879', 'محمد السعدي', 'beIN SPORTS 5'),
]


class ANameIsNotAWait(unittest.TestCase):
    def row(self, **extra):
        m = {'match_key': 'k', 'pairs': [{'channel': 'beIN SPORTS 1', 'channel_id': 'beinsports1'}],
             'broadcasts': [{'channel': 'beIN SPORTS 1', 'channel_id': 'beinsports1', 'commentator_ar': None}]}
        m.update(extra)
        return m

    def test_the_state_follows_the_name_on_the_row(self):
        doc = {'matches': [self.row(commentator_ar='عامر الخوذيري', commentator_state='not_announced_yet')]}
        out = M.one_truth_per_row(doc)
        self.assertEqual(doc['matches'][0]['commentator_state'], 'announced')
        self.assertEqual(out['commentator_stated'], 1)
        self.assertEqual(doc['matches'][0]['commentator_ar'], 'عامر الخوذيري')

    def test_the_state_follows_a_name_that_is_only_on_the_pair(self):
        doc = {'matches': [self.row(commentator_state='not_announced_yet')]}
        doc['matches'][0]['pairs'][0]['commentator'] = 'محمد السعدي'
        M.one_truth_per_row(doc)
        self.assertEqual(doc['matches'][0]['commentator_state'], 'announced')

    def test_a_row_with_no_name_keeps_the_word(self):
        """The word is the only way a row says nobody has been named yet. It is not deleted for being alone."""
        doc = {'matches': [self.row(commentator_state='not_announced_yet')]}
        out = M.one_truth_per_row(doc)
        self.assertEqual(doc['matches'][0]['commentator_state'], 'not_announced_yet')
        self.assertEqual(out['commentator_stated'], 0)

    def test_a_row_with_no_state_gets_none(self):
        """No state is not a false statement, so nothing is written over it."""
        doc = {'matches': [self.row(commentator_ar='عامر الخوذيري')]}
        M.one_truth_per_row(doc)
        self.assertNotIn('commentator_state', doc['matches'][0])

    def test_the_four_published_rows_are_repaired(self):
        doc = {'matches': [{'match_key': k, 'commentator_ar': name, 'commentator_state': 'not_announced_yet',
                            'pairs': [{'channel': ch, 'channel_id': None}],
                            'broadcasts': [{'channel': ch, 'channel_id': None, 'commentator_ar': None}]}
                           for k, name, ch in PUBLISHED]}
        out = M.one_truth_per_row(doc)
        self.assertEqual(out['commentator_stated'], 4)
        for m in doc['matches']:
            self.assertEqual(m['commentator_state'], 'announced')
        self.assertEqual([m['commentator_ar'] for m in doc['matches']], [n for _k, n, _c in PUBLISHED])


class TheFillDoesNotSpeakForTheRow(unittest.TestCase):
    """The write itself: a fill row with no name does not put its word on a row that has one."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(os.path.join(self.d, 'data'))
        json.dump({'channels': [{'channel_id': 'algeria-six', 'channel_ar': 'الجزائرية السادسة', 'kind': 'tv'}]},
                  open(os.path.join(self.d, 'channels_frequencies.json'), 'w'))
        self._fill, self._ch, self._reg = M.FILL, M.CH, M.REGISTRY
        M.FILL = os.path.join(self.d, 'data', 'channel_fill.json')
        M.CH = os.path.join(self.d, 'match_channels.json')
        M.REGISTRY = os.path.join(self.d, 'channels_frequencies.json')

    def tearDown(self):
        M.FILL, M.CH, M.REGISTRY = self._fill, self._ch, self._reg

    def run_fill(self, rows, matches):
        json.dump({'rows': rows}, open(M.FILL, 'w'))
        json.dump({'matches': matches}, open(M.CH, 'w'))
        argv = sys.argv
        sys.argv = ['merge_channel_fill.py', '--write']
        try:
            with redirect_stdout(io.StringIO()):
                M.main()
        finally:
            sys.argv = argv
        return json.load(open(M.CH))['matches']

    def test_the_word_does_not_land_on_a_row_that_has_a_name(self):
        m = {'match_key': '2026-12-07|19:00|a|b', 'pairs': [], 'broadcasts': [], 'commentator_ar': 'بلال علام'}
        fill = dict(ROW, commentator_state='not_announced_yet', commentator_ar='')
        out = self.run_fill([fill], [m])
        self.assertEqual(out[0]['commentator_state'], 'announced')
        self.assertEqual(out[0]['commentator_ar'], 'بلال علام')

    def test_the_word_still_lands_on_a_row_that_has_none(self):
        m = {'match_key': '2026-12-07|19:00|a|b', 'pairs': [], 'broadcasts': []}
        fill = dict(ROW, commentator_state='not_announced_yet', commentator_ar='')
        out = self.run_fill([fill], [m])
        self.assertEqual(out[0]['commentator_state'], 'not_announced_yet')


if __name__ == '__main__':
    unittest.main()
