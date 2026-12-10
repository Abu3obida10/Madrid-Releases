"""Every name on his list has a row in the alias table, except the two friendlies, on purpose.

The table answers one question per centre string: which of his 34 competitions it is, and whether it is shown. A
name on his list with no row falls through to the fold, which is a spelling guess. On 2026-12-10 twelve names were
in that state; ten got rows (the capital cup in one patch, nine more in another) and this file keeps them there.

The two friendlies are excluded here, with the reason written down rather than left to a comment elsewhere:
المباريات الودية للأندية and مباراة ودية each carry their own canonical record and sit in unresolved on purpose. A
row in the alias table RESOLVES a string, which is the opposite of what those two records mean. Their absence is
the honest record: "nobody decided" is better than "we decided this is it" when it is not.

This guard is written last on purpose. A guard that fails on eleven names from the day it lands gets switched off in
its first week; it lands when the answer is zero.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The only names allowed to be on his list with no row, and why. Anything else is a gap.
DELIBERATELY_ROW_LESS = {
    'المباريات الودية للأندية': 'its own canonical record, name-keyed and in unresolved: a row would resolve what '
                                'the record says is not resolved',
    'مباراة ودية': 'same: its own canonical record in unresolved, and a row would resolve it',
}


def _table():
    with open(os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8') as f:
        return json.load(f)


class EveryFollowedNameHasARow(unittest.TestCase):
    def test_no_name_on_his_list_is_missing_a_row(self):
        t = _table()
        have = {e.get('centre_string') for e in t['entries']}
        missing = [n for n in t['followed'] if n not in have and n not in DELIBERATELY_ROW_LESS]
        self.assertEqual(missing, [], 'on his list with no row in the table: %s' % ', '.join(missing))

    def test_the_exception_is_still_needed(self):
        # An exception that outlives its reason hides the next gap. If either name ever gets a row, this fails and
        # the exception gets removed rather than sitting here forever.
        t = _table()
        have = {e.get('centre_string') for e in t['entries']}
        for name in DELIBERATELY_ROW_LESS:
            self.assertIn(name, t['followed'], name)
            self.assertNotIn(name, have, '%s now has a row; drop its exception' % name)

    def test_every_exception_states_its_reason(self):
        for name, why in DELIBERATELY_ROW_LESS.items():
            self.assertTrue(why and len(why) > 30, name)


if __name__ == '__main__':
    unittest.main()
