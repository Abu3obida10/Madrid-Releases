"""A published file has a test that names it, or it is in a baseline that only shrinks.

Parent 2026-12-12: the glyph sweep touched 25 published data files and the push gate could not tell which tests
covered them, so it widened to the whole suite and the push did not fit a window. The answer is not a smaller gate -
it is coverage the gate can name. A file nothing tests is a file a change to it cannot be judged on, and 2498 of the
2580 published files are in that state today; that number is written down here so it can fall, not so it can hide.

A family is a root published file by its own name, and a collection by its directory: one test per lineups row is
not coverage, it is a second copy of the data.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = os.path.join(ROOT, 'scripts', 'published_family_baseline.json')
COLLECTIONS = ('lineups', 'match_details', 'player_stats', 'team_blocks', 'club_profile', 'competitions')


def published_families(root=ROOT):
    """The families the app reads, as {family: how many published files it holds}."""
    fam = {}
    try:
        with open(os.path.join(root, 'manifest.json'), encoding='utf-8') as f:
            for name in json.load(f):
                fam[name] = 1
    except (OSError, ValueError):
        pass
    for d in COLLECTIONS:
        path = os.path.join(root, d)
        if os.path.isdir(path):
            n = len([x for x in os.listdir(path) if x.endswith('.json')])
            if n:
                fam[d] = n
    return fam


def named_families(root=ROOT):
    """The families some test module names in its own source."""
    tests = os.path.join(root, 'tests')
    sources = []
    for name in sorted(os.listdir(tests)):
        if name.startswith('test_') and name.endswith('.py'):
            with open(os.path.join(tests, name), encoding='utf-8') as f:
                sources.append(f.read())
    return {fam for fam in published_families(root) if any(fam in s for s in sources)}


class EveryPublishedFamilyIsNamed(unittest.TestCase):
    def test_a_new_family_comes_with_a_test_or_a_baseline_line(self):
        fams = published_families()
        named = named_families()
        with open(BASELINE, encoding='utf-8') as f:
            baseline = set(json.load(f).get('unnamed') or [])
        unknown = sorted(set(fams) - named - baseline)
        self.assertEqual([], unknown,
                         '%d published family(ies) nothing tests: %s' % (len(unknown), ', '.join(unknown)))

    def test_the_baseline_only_shrinks(self):
        named = named_families()
        with open(BASELINE, encoding='utf-8') as f:
            baseline = set(json.load(f).get('unnamed') or [])
        now_named = sorted(baseline & named)
        self.assertEqual([], now_named,
                         'these families now have a test and must leave the baseline: %s' % ', '.join(now_named))

    def test_the_numbers_are_printed(self):
        fams, named = published_families(), named_families()
        print('published families: %d | named by a test: %d | %d unnamed'
              % (len(fams), len(named), len(set(fams) - named)))


if __name__ == '__main__':
    unittest.main()
