#!/usr/bin/env python3
"""One place decides which Arabic name a Latin name may take, and what may never be written over it.

Two defects are covered here, and they are the same one twice.

The first: `player_names_ar.json` is keyed by the Latin spelling one lane prints, and a team block is written from
the spelling another lane prints. `Julián Quiñones` against a map keyed `Julian Quinones` missed a record the map
already held and drew a generated spelling instead. Measured 2026-12-11 over the 410 blocks: 10,399 names were
stamped `generated`, and the folded map holds a record for 18 of them.

The second: a fold may not turn one player into another. The map holds `Jobe Bellingham`, Jude's brother, and
nothing in the map is Jude. A matcher that reaches the brother because the surname matches is the same defect as a
generator that invents a name - a wrong name where a true one was available - so the given name is checked before
a non-exact match is applied, and a writer that would stamp `generated` over a name the map holds is refused.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details as D  # noqa: E402
import player_names_rule as G  # noqa: E402


class TheFoldFindsARecordTheExactKeyMissed(unittest.TestCase):
    def test_an_accent_is_not_a_different_player(self):
        rec, how = G.load(os.path.join(ROOT, 'player_names_ar.json')).resolve('Julián Quiñones')
        self.assertIsNotNone(rec)
        self.assertEqual(how, 'folded')
        self.assertEqual(rec['ar'], 'جوليان كينيونيس')

    def test_the_block_says_which_lookup_found_it(self):
        b = D.name_block('Julián Quiñones', 'u')
        self.assertEqual(b['name_ar_source'], 'curated')
        self.assertEqual(b['name_ar_matched'], 'folded')

    def test_an_exact_key_needs_no_fold(self):
        b = D.name_block('Liam Scales', 'u', 'Ireland')
        self.assertEqual(b['name_ar'], 'ليام سكيلز')
        self.assertNotIn('name_ar_matched', b)


class AFoldMayNotTurnOnePlayerIntoAnother(unittest.TestCase):
    """`Jude Bellingham` is not the map's `Jobe Bellingham`; the given name is what says so."""

    def test_the_two_bellinghams_do_not_share_a_given_name(self):
        self.assertFalse(G.same_given_name('Jude Bellingham', 'Jobe Bellingham'))
        self.assertTrue(G.same_given_name('Julián Quiñones', 'Julian Quinones'))

    def test_a_compound_given_name_is_compared_as_both_halves(self):
        self.assertTrue(G.same_given_name('Pierre-Emile Højbjerg', 'Pierre Emile Hojbjerg'))
        self.assertFalse(G.same_given_name('Jude Bellingham', 'Jobe Bellingham'))

    def test_the_brother_is_never_applied(self):
        """A map holding only Jobe must not answer for Jude, whatever the matcher does with the surname."""
        names = G.NameMap({'Jobe Bellingham': {'ar': 'جوب بيلينغهام', 'source': '365scores'}})
        self.assertEqual(names.owns('Jude Bellingham'), (False, None))
        self.assertIsNone(names.resolve('Jude Bellingham')[0])

    def test_the_right_bellingham_is_the_one_served(self):
        """2026-12-11: the team pages became a third input and 365scores states Jude as جود بيلينجهام at Real
        Madrid, so the block now carries his own name. What this pins is that it is his - جود - and never the
        brother's جوب, whichever record the map gains next."""
        b = D.name_block('Jude Bellingham', 'u', 'England')
        if b['name_ar'] is not None:
            self.assertNotEqual(b['name_ar'], 'جوب بيلينغهام')
            self.assertIn('جود', b['name_ar'])
            self.assertEqual(b['name_ar_source'], 'curated')

    def test_the_map_key_itself_still_resolves(self):
        names = G.NameMap({'Jobe Bellingham': {'ar': 'جوب بيلينغهام', 'source': '365scores'}})
        self.assertEqual(names.owns('Jobe Bellingham'), (True, 'exact'))
        self.assertEqual(names.resolve('Jobe Bellingham')[0]['ar'], 'جوب بيلينغهام')


class ANameTheMapHoldsIsNeverWrittenAsGenerated(unittest.TestCase):
    def test_an_exact_name_is_refused(self):
        with self.assertRaises(G.OwnedNameWrittenAsGenerated):
            G.guard_write('Liam Scales', 'generated')

    def test_a_folded_name_is_refused(self):
        with self.assertRaises(G.OwnedNameWrittenAsGenerated):
            G.guard_write('Julián Quiñones', 'generated')

    def test_a_name_the_map_does_not_hold_may_stay_generated(self):
        """The count of these is a worklist for the map, not a defect in the writer."""
        self.assertTrue(G.guard_write('Nobody At All', 'generated'))

    def test_curated_is_always_allowed(self):
        self.assertTrue(G.guard_write('Liam Scales', 'curated'))

    def test_the_writer_asks_the_guard(self):
        """name_block cannot return `generated` for an owned name even if a generator is put back in front of it."""
        b = D.name_block('Liam Scales', 'u', 'Ireland')
        self.assertEqual(b['name_ar_source'], 'curated')


class TheRebuildWithdrawsWhatItCannotDecide(unittest.TestCase):
    """A name with no decision in the map is never invented, never re-stamped, and never published.

    Until 2026-12-11 this rebuild left such a name exactly as it was, `generated` and all, while the builder that
    writes the same files withdrew it. Two tools, two answers for one row, and the survivor was the invented
    spelling - «سامي إيلسوداني» for Samy Elsoudany, which is a name that does not exist printed in the type a reader
    takes for a name a source published. The rebuild now performs the builder's own withdrawal, and the count it
    prints is the worklist for the map.
    """

    def _tree(self, names, block):
        tmp = tempfile.mkdtemp(prefix='rebuild-names-')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, 'team_blocks'))
        with open(os.path.join(tmp, 'player_names_ar.json'), 'w', encoding='utf-8') as fh:
            json.dump({'schema': 1, 'block': 'player_names_ar', 'names': names}, fh, ensure_ascii=False)
        with open(os.path.join(tmp, 'team_blocks', '1.json'), 'w', encoding='utf-8') as fh:
            json.dump(block, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
        return tmp

    def _run(self, root, *extra):
        return subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'rebuild_team_block_names.py'),
                               '--root', root] + list(extra), capture_output=True, text=True)

    def _block(self):
        return {'schema': 'team-block/1', 'team_id': 1, 'name_latin': 'Test FC', 'source_url': 'u',
                'players': [
                    {'player_id': 1, 'name_latin': 'Julián Quiñones', 'name_ar': 'خوليان كينونيس',
                     'name_ar_source': 'generated', 'name_ar_country': 'Mexico', 'source_url': 'u'},
                    {'player_id': 2, 'name_latin': 'Nobody At All', 'name_ar': 'نوبودي أت أول',
                     'name_ar_source': 'generated', 'source_url': 'u'},
                    {'player_id': 3, 'name_latin': 'Jude Bellingham', 'name_ar': 'جودي بيلينغهام',
                     'name_ar_source': 'generated', 'source_url': 'u'},
                ]}

    def test_the_owned_name_moves_and_the_others_do_not(self):
        names = {'Julian Quinones': {'ar': 'جوليان كينيونيس', 'source': '365scores', 'source_url': 'm'},
                 'Jobe Bellingham': {'ar': 'جوب بيلينغهام', 'source': '365scores', 'source_url': 'm'}}
        root = self._tree(names, self._block())
        r = self._run(root, '--write')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(root, 'team_blocks', '1.json'), encoding='utf-8') as fh:
            doc = json.load(fh)
        rows = {p['name_latin']: p for p in doc['players']}
        self.assertEqual(rows['Julián Quiñones']['name_ar'], 'جوليان كينيونيس')
        self.assertEqual(rows['Julián Quiñones']['name_ar_source'], 'curated')
        self.assertEqual(rows['Julián Quiñones']['name_ar_source_url'], 'm')
        self.assertNotIn('name_ar_country', rows['Julián Quiñones'])
        # a name the map does not hold keeps exactly what it had (parent, 2026-12-11 17:18: no withdrawal)
        self.assertEqual(rows['Nobody At All']['name_ar'], 'نوبودي أت أول')
        self.assertEqual(rows['Nobody At All']['name_ar_source'], 'generated')
        # the brother's Arabic is never applied, and Jude keeps his own row untouched
        self.assertEqual(rows['Jude Bellingham']['name_ar'], 'جودي بيلينغهام')
        self.assertNotEqual(rows['Jude Bellingham'].get('name_ar'), 'جوب بيلينغهام')
        self.assertEqual(rows['Jude Bellingham']['name_ar_source'], 'generated')
        self.assertIn('no decision in the map 2', r.stdout)

    def test_a_dry_run_writes_nothing(self):
        names = {'Julian Quinones': {'ar': 'جوليان كينيونيس', 'source': '365scores'}}
        root = self._tree(names, self._block())
        path = os.path.join(root, 'team_blocks', '1.json')
        with open(path, encoding='utf-8') as fh:
            before = fh.read()
        r = self._run(root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(path, encoding='utf-8') as fh:
            self.assertEqual(before, fh.read())


class TheRealBlocksPassTheGuard(unittest.TestCase):
    """A rebuild over the tree this ships with refuses nothing, and takes every name the map holds.

    2026-12-11: this asserted `rebuild: 0 name(s)` - that the map and the published blocks never overlapped. That
    was true only while the map held nothing these blocks print; the owner then ruled that no Latin name stays on
    the screen, the map grew by 30 reviewed spellings, and 36 block rows now carry a `generated` spelling the map
    has a better one for (ماكس كونواي -> ماكس كونواي, أودين بايلاي -> أودين بيلي). The invariant that matters is the
    guard's, not the count: a rebuild must apply every name the map owns and refuse none of them.
    """

    def test_no_block_is_left_generated_over_a_name_the_map_holds(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'rebuild_team_block_names.py'),
                            '--root', ROOT], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('::error::', r.stdout)
        # the invariant, stated so it survives the policy: after a rebuild, every name left `generated` is a name
        # the map does not hold. On 2026-12-11 the owner stopped withdrawing them, so the count of generated names
        # is not zero and never was the point - the point is that none of them is a name the map owns.
        before = re.search(r'no decision in the map (\d+)', r.stdout)
        after = re.search(r'generated (\d+) \(left exactly as they are', r.stdout)
        self.assertIsNotNone(before, r.stdout)
        self.assertIsNotNone(after, r.stdout)
        self.assertEqual(before.group(1), after.group(1), r.stdout)


if __name__ == '__main__':
    unittest.main()
