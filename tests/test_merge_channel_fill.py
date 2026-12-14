"""The channel fill: the name never moves, the id space is repaired, a backup broadcaster reaches the data, and a
second run changes nothing.

Owner 2026-12-07. The fill sat in the repo and nothing ran it, so none of its work reached a screen. These tests pin
the three things that would have made running it pointless anyway: a hardcoded 'tv' kind, an ignored alternative
channel, and an id field carrying the Arabic name instead of a registry id.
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import workflow_steps as W  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import merge_channel_fill as M  # noqa: E402

ROW = {'match_key': '2026-12-07|19:00|a|b', 'channel_state': 'announced', 'source': 'flysat',
       'source_url': 'https://flysat.example/1', 'checked_at': '2026-12-07T03:20:00+02:00',
       'channel_ar': 'الجزائرية السادسة', 'network_ar': '', 'commentator_ar': '', 'channel_id': 'algeria-six',
       'channel_id_source': 'channels_frequencies.json registry', 'note': ''}


class Fill(unittest.TestCase):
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

    def run_fill(self, rows, matches, write=True):
        json.dump({'rows': rows}, open(M.FILL, 'w'))
        # the file on disk keeps its version marker between runs, so the fixture has to as well: a run that changes
        # nothing must leave the marker (and the bytes) where the previous run put them
        doc = {'matches': matches}
        try:
            prev = json.load(open(M.CH))
            # 2026-12-13: `generated_utc` is a write marker like the other two (the app measures a file's age by it),
            # so the fixture keeps it between runs for the same reason it keeps the version marker.
            for f in ('updated', 'updated_at', 'generated_utc'):
                if prev.get(f):
                    doc[f] = prev[f]
        except (IOError, OSError, ValueError):
            pass
        json.dump(doc, open(M.CH, 'w'))
        argv = sys.argv
        sys.argv = ['merge_channel_fill.py'] + (['--write'] if write else [])
        try:
            with redirect_stdout(io.StringIO()) as out:
                M.main()
        finally:
            sys.argv = argv
        return out.getvalue(), json.load(open(M.CH))['matches']

    def blank(self, **extra):
        m = {'match_key': '2026-12-07|19:00|a|b', 'pairs': [], 'broadcasts': []}
        m.update(extra)
        return m

    def test_a_name_in_the_id_field_is_replaced_by_the_registry_id(self):
        m = self.blank(pairs=[{'channel': 'الجزائرية السادسة', 'channel_id': 'الجزائرية السادسة', 'sources': ['ys']}])
        _, out = self.run_fill([dict(ROW)], [m])
        p = out[0]['pairs'][0]
        self.assertEqual(p['channel_id'], 'algeria-six')
        self.assertEqual(p['channel_id_previous'], 'الجزائرية السادسة')
        self.assertEqual(p['channel'], 'الجزائرية السادسة')

    def test_the_kind_comes_from_the_registry_not_from_the_fill_row(self):
        """Owner 2026-12-07: a broadcast row's channel_kind must equal that channel's kind in the registry, so the
        fill row's own kind is a proposal and the registry decides. الجزائرية السادسة is terrestrial in the
        registry, so it says terrestrial whether the fill row says app or nothing at all."""
        _, out = self.run_fill([dict(ROW, channel_kind='app')], [self.blank()])
        # the pair carries the registry kind; the broadcast row is built from the pair by build_broadcasts.py,
        # which copies p['channel_kind'], so the published line inherits the same answer.
        self.assertEqual(out[0]['pairs'][0]['channel_kind'], 'terrestrial')
        _, out2 = self.run_fill([dict(ROW, match_key='k2')], [self.blank(match_key='k2')])
        self.assertEqual(out2[0]['pairs'][0]['channel_kind'], 'terrestrial')

    def test_a_name_from_this_row_carries_the_source_that_supplied_it(self):
        """Owner 2026-12-07: the source that supplied the commentator name is known at this write, and it was
        being dropped - the pair kept the name and not where it came from. Provenance only, name unchanged."""
        _, out = self.run_fill([dict(ROW, commentator_ar='حفيظ دراجي', source='btolat (list)')], [self.blank()])
        p = out[0]['pairs'][0]
        self.assertEqual(p['commentator'], 'حفيظ دراجي')
        self.assertEqual(p['commentator_source'], 'btolat')
        # the raw string is kept beside it, so shortening the field loses nothing
        self.assertEqual(p['commentator_sources'], ['btolat (list)'])

    def test_a_row_with_no_name_writes_no_commentator_source(self):
        _, out = self.run_fill([dict(ROW)], [self.blank()])
        self.assertNotIn('commentator_source', out[0]['pairs'][0])

    def test_an_alternative_broadcaster_reaches_the_pair_and_the_broadcast(self):
        row = dict(ROW, alternative_channel_ar='الجزائرية الثالثة', alternative_channel_id='algeria-three',
                   alternative_channel_kind='tv')
        _, out = self.run_fill([row], [self.blank()])
        for rec in (out[0]['pairs'][0], out[0]['broadcasts'][0]):
            self.assertEqual(rec['alternative_channel'], 'الجزائرية الثالثة')
            self.assertEqual(rec['alternative_channel_id'], 'algeria-three')
        self.assertEqual(out[0]['pairs'][0]['channel'], 'الجزائرية السادسة')

    def test_an_alternative_reaches_a_row_that_already_has_a_channel(self):
        m = self.blank(pairs=[{'channel': 'الجزائرية السادسة', 'channel_id': 'algeria-six'}])
        row = dict(ROW, alternative_channel_ar='الجزائرية الثالثة')
        _, out = self.run_fill([row], [m])
        self.assertEqual(out[0]['pairs'][0]['alternative_channel'], 'الجزائرية الثالثة')

    def test_an_id_the_registry_does_not_hold_is_never_written_as_an_id(self):
        _, out = self.run_fill([dict(ROW, channel_id='unknown', channel_ar='قنوات ثمانية')], [self.blank()])
        p = out[0]['pairs'][0]
        self.assertNotIn('channel_id', {k: v for k, v in p.items() if v})
        self.assertEqual(p['channel'], 'قنوات ثمانية')

    def test_a_network_only_row_is_a_note_never_a_channel(self):
        row = dict(ROW, channel_state='needs_channel_id', channel_ar='MBC', network_ar='MBC')
        _, out = self.run_fill([row], [self.blank()])
        self.assertEqual(out[0]['pairs'], [])
        self.assertIn('MBC', out[0]['channel_note'])

    def test_a_second_run_changes_nothing(self):
        m = self.blank(pairs=[{'channel': 'الجزائرية السادسة', 'channel_id': 'الجزائرية السادسة', 'sources': ['ys']}])
        self.run_fill([dict(ROW)], [m])
        first = open(M.CH, 'rb').read()
        self.run_fill([dict(ROW)], json.loads(first)['matches'])
        self.assertEqual(open(M.CH, 'rb').read(), first)

    def test_a_renamed_display_name_still_agrees(self):
        """Owner 2026-12-07 (parent): the resolved registry id decides, and the name only when either side has none.
        «أون سبورت» and «ON Sport» are one channel, and a name comparison called that a dispute on a card that has
        no doubt on it. This is the deliverable; the branch is three lines."""
        json.dump({'channels': [{'channel_id': 'onsport', 'channel_ar': 'أون سبورت', 'kind': 'tv'}]},
                  open(M.REGISTRY, 'w'))
        m = self.blank(pairs=[{'channel': 'أون سبورت', 'channel_id': 'onsport', 'sources': ['ys'],
                               'source_url': 'https://ys.example/9'}])
        _, out = self.run_fill([dict(ROW, channel_ar='ON Sport', channel_id='onsport',
                                     source_url='https://ys.example/9')], [m])
        self.assertFalse(out[0].get('channel_disputed'))
        self.assertNotIn('channel_conflict', out[0])
        self.assertEqual(out[0]['pairs'][0]['channel'], 'أون سبورت')
        self.assertIn('flysat', out[0]['pairs'][0]['sources'])

    def test_a_second_channel_from_the_same_page_is_the_alternative_not_a_dispute(self):
        """One match page names every channel carrying the fixture, each with its own commentator. Two rows from one
        page are two lines of one answer, so the second becomes the alternative and the card is not marked in doubt."""
        m = self.blank(pairs=[{'channel': 'بي إن سبورت 7', 'channel_id': 'beinsports7', 'sources': ['ys'],
                               'source_url': 'https://ys.example/7'}])
        _, out = self.run_fill([dict(ROW, channel_ar='الكأس 8', channel_id='alkass8',
                                     source_url='https://ys.example/7')], [m])
        self.assertFalse(out[0].get('channel_disputed'))
        self.assertEqual(out[0]['channel_second_line']['second'], 'الكأس 8')
        self.assertEqual(out[0]['pairs'][0].get('alternative_channel'), 'الكأس 8')

    def test_a_different_source_naming_another_channel_is_still_a_dispute(self):
        """The same-page rule must not swallow a real disagreement: a different page offering a different channel is
        exactly the case the row keeps its value and records the conflict for."""
        m = self.blank(pairs=[{'channel': 'بي إن سبورت 7', 'channel_id': 'beinsports7', 'sources': ['ys'],
                               'source_url': 'https://ys.example/7'}])
        _, out = self.run_fill([dict(ROW, channel_ar='الكأس 8', channel_id='alkass8',
                                     source_url='https://other.example/7')], [m])
        self.assertTrue(out[0].get('channel_disputed'))
        self.assertEqual(out[0]['channel_conflict']['offered'], 'الكأس 8')


class WiredTest(unittest.TestCase):
    def test_the_channels_workflow_runs_the_fill_before_it_builds_broadcasts(self):
        # 2026-12-07: the lane moved out of refresh-live.yml into refresh-channels-live.yml, so it can hold the
        # match-channels concurrency group; the assertion is unchanged, only the file that carries it. The order is
        # read off the commands, not off the text: a comment naming a script cannot run it.
        for name in ('refresh-channels-30.yml', 'refresh-channels-live.yml'):
            wf = os.path.join(ROOT, '.github', 'workflows', name)

            def where(needle, wf=wf):
                return [(si, li) for si, step in enumerate(W.steps(wf))
                        for li, ln in enumerate(W.command_lines(step['run'] or '')) if needle in ln]

            fill, build = where('merge_channel_fill.py --write'), where('build_broadcasts.py --write')
            self.assertTrue(fill, '%s never runs the fill' % name)
            if build:
                self.assertLess(fill[0], build[0], name)


if __name__ == '__main__':
    unittest.main()


class TheCommentatorsLaneOwnsTheName(unittest.TestCase):
    """Owner 2026-12-11 (parent): three statements, each one row saying one true thing.

    A Thmanyah page names a commentator for each of two channels; a page that names a different man from the centre
    keeps the old one on the row with the moment it changed; a page that names nobody says so in words. An empty row
    and an invented name are both forbidden.
    """

    ROW = {'match_key': 'k', 'home': 'الخلود', 'away': 'الهلال السعودي',
           'pairs': [{'channel': 'ثمانية 2', 'commentator': None},
                     {'channel': 'تطبيق ثمانية', 'commentator': None}]}

    def _fill(self, **kw):
        r = {'match_key': 'k', 'state': 'announced', 'commentator_ar': 'سليمان الشريف',
             'primary': {'channel_ar': 'ثمانية 2', 'commentator_ar': 'سليمان الشريف'},
             'secondary': [{'channel_ar': 'تطبيق ثمانية', 'commentator_ar': 'عبدالله الحربي'}],
             'page_url': 'https://www.ysscores.com/ar/match/1/x', 'read_at': '2026-12-11T12:30:05Z',
             'sources': [{'name': 'ysscores', 'url': 'https://www.ysscores.com/ar/match/1/x',
                          'read_at': '2026-12-11T12:30:05Z', 'said': 'named'}]}
        r.update(kw)
        return r

    def test_both_channels_names_are_recorded_and_neither_is_called_the_truth(self):
        m = json.loads(json.dumps(self.ROW))
        M.merge_commentator_fill_row(m, self._fill())
        self.assertEqual(m['commentator_ar'], 'سليمان الشريف')
        self.assertEqual(m['commentator_state'], 'announced')
        self.assertEqual(m['commentator_secondary'], [{'channel_ar': 'تطبيق ثمانية', 'commentator_ar': 'عبدالله الحربي',
                                                       'source_url': 'https://www.ysscores.com/ar/match/1/x',
                                                       'read_at_utc': '2026-12-11T12:30:05Z'}])
        # the second name lands on its own channel, not on the row's first one
        self.assertEqual(m['pairs'][1]['commentator'], 'عبدالله الحربي')
        self.assertIsNone(m['pairs'][0]['commentator'])
        self.assertNotIn('commentator_conflict', m)

    def test_a_different_name_keeps_the_old_one_and_the_moment_it_changed(self):
        m = json.loads(json.dumps(self.ROW))
        m['commentator_ar'] = 'غازي العمري'
        M.merge_commentator_fill_row(m, self._fill(commentator_ar='حازم عبدالسلام',
                                                   primary={'channel_ar': 'ثمانية 2', 'commentator_ar': 'حازم عبدالسلام'},
                                                   secondary=[]))
        self.assertEqual(m['commentator_ar'], 'حازم عبدالسلام')
        self.assertEqual(m['commentator_previous'], 'غازي العمري')
        self.assertEqual(m['commentator_changed_at'], '2026-12-11T12:30:05Z')

    def test_a_page_that_names_nobody_says_so_in_words(self):
        m = json.loads(json.dumps(self.ROW))
        M.merge_commentator_fill_row(m, {'match_key': 'k', 'state': 'not_published_yet',
                                         'note_ar': 'لم يُعلن المعلق بعد',
                                         'page_url': 'https://www.ysscores.com/ar/match/2/y',
                                         'read_at': '2026-12-11T12:31:00Z',
                                         'read_evidence': {'channel_rows': 2}})
        self.assertEqual(m['commentator_state'], 'not_published_yet')
        self.assertEqual(m['commentator_note_ar'], 'لم يُعلن المعلق بعد')
        self.assertNotIn('commentator_ar', m)

    def test_a_page_with_no_channel_block_says_that_too(self):
        m = json.loads(json.dumps(self.ROW))
        M.merge_commentator_fill_row(m, {'match_key': 'k', 'state': 'not_published_yet',
                                         'note_ar': 'لم يُعلن المعلق بعد', 'read_evidence': {'channel_rows': 0}})
        self.assertIn('بلوك قناة', m['commentator_note_ar'])

    def test_a_pending_page_does_not_erase_a_name_the_row_already_carries(self):
        m = json.loads(json.dumps(self.ROW))
        m['commentator_ar'] = 'غازي العمري'
        wrote = M.merge_commentator_fill_row(m, {'match_key': 'k', 'state': 'not_published_yet',
                                                 'note_ar': 'لم يُعلن المعلق بعد'})
        self.assertEqual(m['commentator_ar'], 'غازي العمري')
        self.assertNotIn('commentator_state', m)
        self.assertEqual(wrote, [])

    def test_the_replaced_name_the_fill_records_travels_with_the_row(self):
        m = json.loads(json.dumps(self.ROW))
        M.merge_commentator_fill_row(m, {'match_key': 'k', 'state': 'announced',
                                         'commentator_previous': 'غازي العمري',
                                         'commentator_changed_at': '2026-12-11T09:00:00Z'})
        self.assertEqual(m['commentator_previous'], 'غازي العمري')
        self.assertEqual(m['commentator_changed_at'], '2026-12-11T09:00:00Z')
