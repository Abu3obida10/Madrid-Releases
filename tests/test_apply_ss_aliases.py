"""The step that writes the settled entries into data/ss_aliases.json.

The map is a tracked file, so this step has to be safe to run twice, safe to run on a proposal it has already
applied, and loud about a name it disagrees with instead of overwriting it.
"""
import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import apply_ss_aliases as apply  # noqa: E402


def entry(name, new_id, **kw):
    e = {'name_ar': name, 'id': new_id, 'witness': {'page_club': 'Petrol-Asyut'}}
    e.update(kw)
    return e


class WhatGoesIn(unittest.TestCase):
    def test_a_new_name_is_added(self):
        added, already, refused = apply.apply_proposal({}, {'applied': [entry('بترول أسيوط', 370883)]})
        self.assertEqual([(a['name_ar'], a['id']) for a in added], [('بترول أسيوط', 370883)])
        self.assertEqual((already, refused), ([], []))

    def test_the_same_entry_twice_is_already_there_not_a_second_add(self):
        aliases = {'بترول أسيوط': [370883]}
        added, already, refused = apply.apply_proposal(aliases, {'applied': [entry('بترول أسيوط', 370883)]})
        self.assertEqual((added, refused), ([], []))
        self.assertEqual(len(already), 1)

    def test_a_name_the_map_disagrees_with_is_refused_not_overwritten(self):
        aliases = {'ميلان': [2692]}
        added, already, refused = apply.apply_proposal(aliases, {'applied': [entry('ميلان', 111289)]})
        self.assertEqual(added, [])
        self.assertEqual(len(refused), 1)
        self.assertIn('2692', refused[0][1])

    def test_an_entry_with_no_id_is_refused(self):
        added, _, refused = apply.apply_proposal({}, {'applied': [entry('نادي', None)]})
        self.assertEqual(added, [])
        self.assertEqual(len(refused), 1)

    def test_the_guard_runs_again_before_the_write(self):
        """A proposal is a file on disk; by the time it is applied it may be older than the rule it was made under.
        «AC Sparta Praha» is a futsal club, and a stale proposal must not be able to write it."""
        e = entry('سبارتا براغ', 111289,
                  candidates=[{'id': 111289, 'name': 'AC Sparta Praha', 'sport': 'Futsal'}])
        added, _, refused = apply.apply_proposal({}, {'applied': [e]})
        self.assertEqual(added, [])
        self.assertIn('futsal', refused[0][1])

    def test_a_reserve_side_is_refused_the_same_way(self):
        e = entry('أياكس أمستردام', 511245,
                  candidates=[{'id': 511245, 'name': 'Ajax Amsterdam Xi'}])
        added, _, refused = apply.apply_proposal({}, {'applied': [e]})
        self.assertEqual(added, [])
        self.assertEqual(len(refused), 1)


class TheFileItself(unittest.TestCase):
    def setUp(self):
        import json
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.proposal = os.path.join(self.tmp, 'p.json')
        self.aliases = os.path.join(self.tmp, 'a.json')
        with open(self.proposal, 'w', encoding='utf-8') as fh:
            json.dump({'applied': [entry('بترول أسيوط', 370883)]}, fh, ensure_ascii=False)
        with open(self.aliases, 'w', encoding='utf-8') as fh:
            json.dump({'ميلان': [2692]}, fh, ensure_ascii=False)

    def test_check_writes_nothing_and_says_the_map_is_behind(self):
        import json
        code = apply.main(['--proposal', self.proposal, '--aliases', self.aliases, '--check'])
        self.assertEqual(code, 1)
        self.assertEqual(json.load(open(self.aliases, encoding='utf-8')), {'ميلان': [2692]})

    def test_a_real_run_writes_the_entry_and_a_second_run_is_quiet(self):
        import json
        self.assertEqual(apply.main(['--proposal', self.proposal, '--aliases', self.aliases]), 0)
        written = json.load(open(self.aliases, encoding='utf-8'))
        self.assertEqual(written['بترول أسيوط'], [370883])
        self.assertEqual(written['ميلان'], [2692])
        self.assertEqual(apply.main(['--proposal', self.proposal, '--aliases', self.aliases, '--check']), 0)

    def test_the_map_is_written_sorted_and_utf8(self):
        import json
        apply.main(['--proposal', self.proposal, '--aliases', self.aliases])
        raw = open(self.aliases, encoding='utf-8').read()
        self.assertIn('بترول أسيوط', raw)
        self.assertTrue(raw.endswith('\n'))
        keys = list(json.load(open(self.aliases, encoding='utf-8')))
        self.assertEqual(keys, sorted(keys))

    def test_no_proposal_is_an_error_not_an_empty_success(self):
        self.assertEqual(apply.main(['--proposal', os.path.join(self.tmp, 'nope.json'),
                                     '--aliases', self.aliases]), 2)


if __name__ == '__main__':
    unittest.main()
