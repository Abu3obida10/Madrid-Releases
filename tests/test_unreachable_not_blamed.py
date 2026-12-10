"""An empty tab never blames the source for our own bad id.

The empty standings entry carried the sentence "the competition is not available at
the source" for all seventeen unreachable competitions. For twelve of them the source does carry the table - the id we
held was wrong, and twelve confirmed ids were already measured against 365 the same night. A screen that tells a
viewer the source has nothing, while the source has the table, is worse than a blank: it is a wrong claim about
someone else, and it makes every other number on the page look unchecked. So the unreachable state says only what we
know - that no id here is confirmed - and it replaces a carried-over sentence instead of keeping it.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402

# the claim this pass exists to stop is that the source has nothing; naming the source while saying a read
# failed is factual and stays allowed.
BLAME = re.compile(r'(مش متاحة عند المصدر|المصدر مالوش|المصدر مش)')
HONEST = {
    B.EMPTY_STATE_TECH_AR['unreachable'],
    'الـid اللي عندنا بيرجّع مسابقة تانية.',
    'محاولة قراءة المصدر فشلت المرة دي.',
}


def entry(status, reason=None, tech=None):
    rec = {'status': status, 'reason_ar': None, 'tables': [], 'row_count': 0}
    if reason is not None:
        rec['reason'] = reason
    if tech is not None:
        rec['reason_tech_ar'] = tech
    return rec


class UnreachableNeverBlamesTheSource(unittest.TestCase):
    def build(self, comps):
        doc = {'competitions': comps}
        B.apply_empty_state_ar(doc)
        return doc

    def test_the_old_blaming_sentence_is_replaced(self):
        doc = self.build({'دوري الاختبار': entry(
            'unreachable', reason='no verified 365 id yet: it stays name-only',
            tech='المسابقة مش متاحة عند المصدر.')})
        got = doc['competitions']['دوري الاختبار']['reason_tech_ar']
        self.assertIsNone(BLAME.search(got), got)
        self.assertEqual(got, B.EMPTY_STATE_TECH_AR['unreachable'])

    def test_no_unreachable_entry_blames_the_source(self):
        doc = self.build({
            'أ': entry('unreachable', reason='no verified 365 id yet'),
            'ب': entry('unreachable', reason='365 answered id 5 with "x", expected "y" - nothing published'),
            'ج': entry('unreachable', reason='GET failed: OSError()'),
            'د': entry('unreachable', reason='365 answers id 7 with "z" at sportId 2, not football'),
        })
        for name, rec in doc['competitions'].items():
            tech = rec['reason_tech_ar']
            self.assertIn(tech, HONEST, name)
            self.assertIsNone(BLAME.search(tech), name)

    def test_a_wrong_name_id_says_the_id_is_wrong(self):
        doc = self.build({'ه': entry('unreachable', reason='365 answered id 9 with "الدوري العراقي", expected "x" - nothing published')})
        self.assertEqual(doc['competitions']['ه']['reason_tech_ar'], 'الـid اللي عندنا بيرجّع مسابقة تانية.')

    def test_a_failed_read_says_the_read_failed(self):
        doc = self.build({'و': entry('unreachable', reason='GET failed: timeout')})
        self.assertEqual(doc['competitions']['و']['reason_tech_ar'], 'محاولة قراءة المصدر فشلت المرة دي.')

    def test_the_viewer_sentence_does_not_blame_either(self):
        doc = self.build({'ز': entry('unreachable', reason='no verified 365 id yet')})
        rec = doc['competitions']['ز']
        self.assertEqual(rec['reason_ar'], B.EMPTY_STATE_AR['unreachable'])
        # the sentence a viewer reads never mentions the source at all, in any wording
        self.assertNotIn('المصدر', rec['reason_ar'])

    def test_a_competition_with_no_table_still_says_the_source_has_none(self):
        # the no-table state is the one place where the source really has no table, so the sentence is allowed to
        # say so; this guard exists so the fix above cannot be applied to the wrong state.
        doc = self.build({'ح': entry('no_table_in_source')})
        self.assertEqual(doc['competitions']['ح']['reason_code'], 'source_has_no_table')


if __name__ == '__main__':
    unittest.main()
