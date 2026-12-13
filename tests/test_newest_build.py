"""One answer to "which build is newest", used by both guards and by whatever writes `update.json`.

Owner 2026-12-13 (parent): `check_update_manifest` said `arda-v0.1.71-39e6aeb9-minified.apk` and `check_provenance`
said `arda-v0.1.229-329-794ab24.apk` about the same branch at the same moment. `v0.1.71` sorts before `v0.1.229`
alphabetically, so one of them was comparing the version as text. That is also why `update.json` has been held at
0.1.192 / versionCode 294: whichever lane writes it compares against a file that is not the newest.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, 'scripts')


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


nb = load('newest_build')

BRANCH = [
    'arda-v0.1.9-9-aaaaaaa.apk',
    'arda-v0.1.71-39e6aeb9-minified.apk',
    'arda-v0.1.229-329-794ab24.apk',
    'provenance.json',
    'update.json',
    'notes.txt',
]


class TheNewestBuild(unittest.TestCase):
    def test_the_version_is_compared_as_numbers_not_as_text(self):
        name, version, code = nb.newest_build(BRANCH)
        self.assertEqual(name, 'arda-v0.1.229-329-794ab24.apk',
                         'v0.1.71 sorted above v0.1.229, which is a text sort')
        self.assertEqual(version, '0.1.229')
        self.assertEqual(code, 329)

    def test_a_file_that_is_not_a_build_is_refused_not_guessed(self):
        self.assertIsNone(nb.parse('provenance.json'))
        self.assertIsNone(nb.parse('arda-latest.apk'))
        self.assertIsNone(nb.parse('arda-v0.1.5.apk'))
        self.assertIsNone(nb.newest_build(['provenance.json', 'notes.txt'])[0])

    def test_the_version_code_is_read_from_the_name_or_derived(self):
        self.assertEqual(nb.parse('arda-v0.1.229-329-794ab24.apk')[1], 329)
        self.assertEqual(nb.parse('arda-v0.1.71-39e6aeb9-minified.apk')[1], 171,
                         'a name without a code derives it the way every build on this branch did')
        self.assertEqual(nb.parse('arda-v0.1.9-9-aaaaaaa.apk')[0], (0, 1, 9))

    def test_a_tie_goes_to_the_higher_code_then_to_the_caller_s_time(self):
        pair = ['arda-v0.1.229-329-794ab24.apk', 'arda-v0.1.229-330-bbbbbbb.apk']
        self.assertEqual(nb.newest_build(pair)[0], 'arda-v0.1.229-330-bbbbbbb.apk')
        same = ['arda-v0.1.229-329-794ab24.apk', 'arda-v0.1.229-329-bbbbbbb.apk']
        self.assertEqual(nb.newest_build(same, times={'arda-v0.1.229-329-bbbbbbb.apk': '2026-12-13T09:00:00Z'})[0],
                         'arda-v0.1.229-329-bbbbbbb.apk')

    def test_both_guards_name_the_same_file(self):
        um = load('check_update_manifest')
        name, version = um.newest_apk(BRANCH)
        self.assertEqual(name, 'arda-v0.1.229-329-794ab24.apk')
        self.assertEqual(version, '0.1.229')
        # and the shared selector gives the same answer to anyone who asks it
        self.assertEqual(nb.newest_build(BRANCH)[0], name)


if __name__ == '__main__':
    unittest.main()
