"""The guard the owner asked for: a pair that is scoped-only cannot be added globally, and the file says why.

Owner 2026-12-10: "خلّي الحارس يمنع من الأساس إن حد يضيفهم لخريطة الـalias العامة - مش بس تعليق في الكود. لو حد
حاول، الملء يفشل ويقول ليه." So the refusal lives in club_aliases.validate(), which every writer calls, and this
test proves it refuses.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import club_aliases  # noqa: E402


def _doc():
    with open(os.path.join(ROOT, 'data', 'club_name_aliases.json'), encoding='utf-8') as f:
        return json.load(f)


class ScopedOnlyPairsCannotGoGlobal(unittest.TestCase):
    def test_the_published_table_validates(self):
        problems = club_aliases.validate(_doc())
        self.assertFalse(problems, 'the alias table refuses itself:\n  ' + '\n  '.join(problems[:10]))

    def test_adding_a_scoped_pair_as_a_global_alias_is_refused_with_a_reason(self):
        doc = _doc()
        scoped_only = doc.get('scoped_only_pairs') or []
        self.assertTrue(scoped_only, 'the table must name the pairs that may only be scoped')
        for pair in scoped_only:
            broken = json.loads(json.dumps(doc))
            for entry in broken['clubs']:
                if entry.get('canonical') == pair['a'] and pair['b'] in (entry.get('aliases') or []):
                    entry.pop('scope', None)
            problems = club_aliases.validate(broken)
            hit = [p for p in problems if 'global' in p or 'scope' in p]
            self.assertTrue(hit, 'removing the scope from %r -> %r was not refused' % (pair['a'], pair['b']))

    def test_a_not_a_pair_is_never_an_alias(self):
        doc = _doc()
        blocked = {(x.get('a'), x.get('b')) for x in (doc.get('do_not_alias') or []) if isinstance(x, dict)}
        self.assertIn(('لينكولن ريد', 'لينكولن'), blocked)
        for entry in doc['clubs']:
            for al in entry.get('aliases') or []:
                self.assertFalse(
                    (al, entry.get('canonical')) in blocked or (entry.get('canonical'), al) in blocked,
                    'a forbidden pair is aliased: %r -> %r' % (al, entry.get('canonical')))

    def test_a_scoped_alias_does_not_apply_outside_its_scope(self):
        doc = _doc()
        inside = club_aliases.canonical_of('الفيصلي السعودي', doc, competition='دوري روشن السعودي')
        outside = club_aliases.canonical_of('الفيصلي السعودي', doc, competition='دوري أبطال آسيا 2')
        self.assertEqual(inside, 'الفيصلي')
        self.assertEqual(outside, 'الفيصلي السعودي',
                         'outside its scope the short name must not be applied')


if __name__ == '__main__':
    unittest.main()
