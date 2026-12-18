"""The number a card prints is the number the publisher states, and a run proves it changed no stored value.

Owner 2026-12-07 (parent): the app reads channels_frequencies.json and takes the frequency as frequency_tune_mhz
with frequency_mhz as the fallback. The registry carried neither name. The tune value lived only on the 21 lines
where a transponder listing published an integer; the rest carried the two-decimal centre, and a card reading the
centre prints a frequency no receiver accepts as typed (dubaisports2: the channel states 12418 H and 12130 V, the
listings print 12417.7 and 12131.2 for the same two transponders).
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import set_primary_lines as P  # noqa: E402

FREQ = os.path.join(ROOT, 'channels_frequencies.json')


class Rule(unittest.TestCase):
    def test_seven_west_leads_26_east(self):
        self.assertLess(P.position_rank('7.0W'), P.position_rank('7.3W'))
        self.assertLess(P.position_rank('7.3W'), P.position_rank('8.0W'))
        self.assertLess(P.position_rank('8.0W'), P.position_rank('26.0E'))
        self.assertLess(P.position_rank('26.0E'), P.position_rank('19.2E'))

    def test_inside_one_position_more_sources_then_lower_frequency(self):
        a = {'position': '8.0W', 'frequency': 11013, 'sources': ['x']}
        b = {'position': '8.0W', 'frequency': 11054, 'sources': ['x', 'y']}
        self.assertIs(sorted([a, b], key=P.order_key)[0], b)
        c = {'position': '8.0W', 'frequency': 11054, 'sources': ['x']}
        self.assertIs(sorted([a, c], key=P.order_key)[0], a)


class ServedRegistry(unittest.TestCase):
    def setUp(self):
        with open(FREQ, encoding='utf-8') as f:
            self.doc = json.load(f)

    def test_every_line_carries_the_number_a_viewer_types(self):
        bad = []
        for c in self.doc['channels']:
            for s in c.get('satellites') or []:
                want = P.tune_value(s)
                if s.get('frequency_tune_mhz') != want:
                    bad.append((c.get('channel_id'), s.get('frequency'), s.get('frequency_tune'),
                                s.get('frequency_tune_mhz'), want))
        self.assertEqual(bad, [])

    def test_a_stated_value_never_poses_as_a_measurement(self):
        bad = []
        for c in self.doc['channels']:
            for s in c.get('satellites') or []:
                kind = s.get('frequency_tune_kind')
                # Owner 2026-12-18 (parent 09:27 Cairo): a line with no number has to say so. `absent` is the third
                # word, and it is only honest with the reason beside it - the file used to carry neither, so "no
                # number" and "the number was lost" read the same.
                if kind == 'absent':
                    if not str(s.get('frequency_tune_absent_reason') or '').strip():
                        bad.append((c.get('channel_id'), s.get('satellite'), 'absent with no reason'))
                    continue
                if kind not in ('stated', 'measured'):
                    bad.append((c.get('channel_id'), s.get('satellite'), kind))
                elif kind == 'stated' and s.get('frequency_tune') is None:
                    bad.append((c.get('channel_id'), s.get('satellite'), 'stated with no stated value'))
                elif kind == 'measured' and s.get('frequency_tune_mhz') != s.get('frequency'):
                    bad.append((c.get('channel_id'), s.get('satellite'), 'measured but the number is not the centre'))
        self.assertEqual(bad, [])

    def test_the_registry_tune_agrees_with_the_published_layer(self):
        """The card prints the layer's number; the app reads the registry's. One fact, one value."""
        layer = json.load(open(os.path.join(ROOT, 'match_satellite_verified.json'), encoding='utf-8'))
        served = {}
        for r in layer.get('matches') or layer.get('rows') or []:
            for b in r.get('broadcasts') or []:
                if b.get('frequency_tune_mhz') is None:
                    continue
                served[(b.get('channel_id'), b.get('satellite'), b.get('position'),
                        b.get('frequency_centre_mhz'))] = b['frequency_tune_mhz']
        ours = {}
        for c in self.doc['channels']:
            for s in c.get('satellites') or []:
                if s.get('frequency_tune_mhz') is None:
                    continue
                ours[(c.get('channel_id'), s.get('satellite'), s.get('position'),
                      s.get('frequency'))] = s['frequency_tune_mhz']
        shared = set(served) & set(ours)
        self.assertGreater(len(shared), 60, 'the two files stopped describing the same lines')
        disagree = [(k, served[k], ours[k]) for k in shared if served[k] != ours[k]]
        self.assertEqual(disagree, [])

    def test_every_channel_with_a_line_carries_exactly_one_primary(self):
        bad = []
        for c in self.doc['channels']:
            live = P.publishable(c)
            if not live:
                continue
            n = sum(1 for s in live if s.get('primary_line') is True)
            if n != 1:
                bad.append((c.get('channel_id'), n))
        self.assertEqual(bad, [])

    # A source that names a transponder outranks the position rule. The rule orders lines by position and,
    # inside one position, by source count then lower frequency; it is a default, not a verdict. When a
    # broadcaster's own page names a channel on a transponder the rule would not pick, the flag moves and the
    # reason is recorded here by channel id, never as a count or a pattern.
    STATED_PRIMARY = {
        # 2026-12-14 (parent, audit): beIN 1 and 2 were already flagged on 8.0W 11013 H with no reason recorded, which
        # is what this dict is for. beIN's own frequencies page, read 2026-12-14, names both of them in the 8.0W
        # 11013 H block - the same first-party statement that carries beIN 5, 7, 9 and Xtra 2.
        'beinsports1': "beIN's own frequencies page names beIN SPORTS 1 in the 8.0W 11013 H block (read 2026-12-14); "
                       'the position rule ranks the 7.3W 12245.2 V line first on position alone',
        'beinsports2': "beIN's own frequencies page names beIN SPORTS 2 in the 8.0W 11013 H block (read 2026-12-14); "
                       'the position rule ranks the 7.3W 12245.2 V line first on position alone',
        'beinsports5': "beIN's own frequencies page names beIN 5 on 26.0E 10810 H and has no 7.3W section "
                       '(registry_patch_2026-12-07-dc2f04e4); its 7.3W 12245 V line keeps four sources against '
                       'three on 26.0E, so the source-count tiebreak still ranks 7.3W first',
        'beinsports7': "beIN's own frequencies page names beIN 7 on 26.0E 10850 V and has no 7.3W section "
                       '(registry_patch_2026-12-07-dc2f04e4); the rule ranks 7.3W ahead of 26.0E on position alone',
        'beinsports9': "beIN's own frequencies page names beIN 9 on 26.0E 10850 V and has no 7.3W section "
                       '(registry_patch_2026-12-07-dc2f04e4); the rule ranks 7.3W ahead of 26.0E on position alone',
        'beinsportsxtra2': "beIN's own frequencies page names beIN SPORTS XTRA 2 on 26.0E 10850 H and has no "
                           '7.3W section (registry_patch_2026-12-07-dc2f04e4); the rule ranks 7.3W ahead of 26.0E '
                           'on position alone',
    }

    def test_the_primary_is_the_one_the_rule_names_or_a_stated_override(self):
        bad = []
        for c in self.doc['channels']:
            live = P.publishable(c)
            if not live:
                continue
            want = sorted(live, key=P.order_key)[0]
            got = [s for s in live if s.get('primary_line') is True]
            if len(got) != 1:
                bad.append((c.get('channel_id'), 'primaries', len(got)))
            elif got[0] is not want and c.get('channel_id') not in self.STATED_PRIMARY:
                bad.append((c.get('channel_id'), want.get('frequency'), got[0].get('frequency')))
        self.assertEqual(bad, [])

    def test_every_stated_override_still_overrides(self):
        """An override the rule now agrees with is a stale note, not a decision, and it has to leave."""
        stale = []
        for cid in self.STATED_PRIMARY:
            c = next((x for x in self.doc['channels'] if x.get('channel_id') == cid), None)
            live = P.publishable(c) if c else []
            got = [s for s in live if s.get('primary_line') is True]
            want = sorted(live, key=P.order_key)[0] if live else None
            if not got or got[0] is want:
                stale.append(cid)
        self.assertEqual(stale, [])

    def test_the_card_line_is_the_primary_the_registry_states(self):
        """The layer prints one line per channel; it has to be the line the registry marks primary.

        The layer used to pick by source count, which put beinsports5's card line on 7.3W 12245 V while the
        registry stated 26.0E 10810 H. A stated primary outranks a count, so the two files must agree.
        """
        layer = json.load(open(os.path.join(ROOT, 'match_satellite_verified.json'), encoding='utf-8'))
        stated = {}
        for c in self.doc['channels']:
            for s in c.get('satellites') or []:
                if s.get('primary_line') is True:
                    stated[c['channel_id']] = (s.get('position'), s.get('frequency_tune_mhz'))
        bad = []
        for r in layer.get('matches') or []:
            for b in r.get('broadcasts') or []:
                if b.get('access') != 'satellite' or b.get('primary_line') is not True:
                    continue
                want = stated.get(b.get('channel_id'))
                if want and (b.get('position'), b.get('frequency_tune_mhz')) != want:
                    bad.append((b.get('channel_id'), want, b.get('position'), b.get('frequency_tune_mhz')))
        self.assertEqual(bad, [])

    def test_a_run_changes_no_stored_value(self):
        before = P.values(json.loads(json.dumps(self.doc)))
        copy = json.loads(json.dumps(self.doc))
        for c in copy['channels']:
            P.tune(c)
        self.assertEqual(P.values(copy), before)


class Guard(unittest.TestCase):
    def test_the_tool_refuses_to_revert_a_stated_primary(self):
        """set_primary_lines.py --write re-derives every flag; it must refuse while a stated one differs."""
        import io as _io
        import shutil
        import subprocess
        import tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, 'scripts'))
        shutil.copy(os.path.join(ROOT, 'scripts', 'set_primary_lines.py'), os.path.join(tmp, 'scripts'))
        # the script reads a line's sources through freq_sources, so the mini-tree carries it too
        shutil.copy(os.path.join(ROOT, 'scripts', 'freq_sources.py'), os.path.join(tmp, 'scripts'))
        shutil.copy(FREQ, tmp)
        target = os.path.join(tmp, 'channels_frequencies.json')
        before = _io.open(target, encoding='utf-8').read()
        r = subprocess.run([sys.executable, os.path.join(tmp, 'scripts', 'set_primary_lines.py'), '--write', '--flags'],
                           capture_output=True, text=True)
        after = _io.open(target, encoding='utf-8').read()
        self.assertNotEqual(r.returncode, 0, 'the tool wrote over a stated primary')
        self.assertIn('REFUSED', r.stdout)
        self.assertIn('beinsports5', r.stdout)
        self.assertEqual(before, after, 'the refused run still changed the file')
class OneVersionMarker(unittest.TestCase):
    """this tool wrote the book itself and moved `updated_at` alone, so any --write put
    the two names back out of step. A writer of a published file goes through the one stamp writer: the marker moves
    only when the body moves, and both names carry the same instant."""

    def _tree(self):
        import shutil
        import tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, 'scripts'))
        # 2026-12-11: feed_stamp imports merge_log_identity, and the fixture copies the scripts it runs, not their
        # imports - so the step died with ModuleNotFoundError inside the temp tree, not on the assertion this test is
        # about. A fixture has to carry what the step imports, or it proves the import graph and nothing else.
        for name in ('set_primary_lines.py', 'freq_sources.py', 'feed_stamp.py', 'stamp_fields.py',
                     'merge_log_identity.py'):
            shutil.copy(os.path.join(ROOT, 'scripts', name), os.path.join(tmp, 'scripts'))
        shutil.copy(FREQ, tmp)
        return tmp

    def _run(self, tmp):
        import subprocess
        return subprocess.run([sys.executable, os.path.join(tmp, 'scripts', 'set_primary_lines.py'), '--write'],
                              capture_output=True, text=True)

    def _stamps(self, tmp):
        with open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8') as f:
            doc = json.load(f)
        return doc.get('updated'), doc.get('updated_at')

    def test_a_run_that_changes_nothing_keeps_both_stamps_where_they_were(self):
        tmp = self._tree()
        before = self._stamps(tmp)
        self.assertIsNotNone(before[0])
        for _ in range(2):
            r = self._run(tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(self._stamps(tmp), before, 'a no-op run moved a version marker')

    def test_a_change_moves_both_names_to_one_instant(self):
        tmp = self._tree()
        path = os.path.join(tmp, 'channels_frequencies.json')
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        line = next(s for c in doc['channels'] for s in c.get('satellites') or [] if s.get('frequency_tune'))
        line.pop('frequency_tune')  # the tool fills it back from the centre, so the body moves
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        r = self._run(tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        up, up_at = self._stamps(tmp)
        self.assertIsNotNone(up)
        self.assertEqual(up, up_at)


if __name__ == '__main__':
    unittest.main()
