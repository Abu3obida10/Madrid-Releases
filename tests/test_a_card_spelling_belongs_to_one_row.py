#!/usr/bin/env python3
"""A spelling the card layer writes onto a row must be a spelling that row owns.

Owner 2026-12-16 (refresh-channels-frequencies n127 step 4, exit 2). The lane printed
`keys two rows claim: 2` and named one of them `sporttv2åtv2: sporttv2, sporttv2atv2`. The card layer's
spelling map (`scripts/merge_card_frequencies.py:ALIASES`) said `'Sport TV 2 ( Å TV 2 )'` belongs to
`sporttv2`, so `apply_aliases` wrote the Slovenian row's own name onto the Portuguese row's alias list and
one key was published by two rows.

The registry already carries the right answer: `sporttv2atv2` exists for that label (added 2026-12-15) and
`tests/test_a_label_that_names_two_channels_becomes_two_rows.py` asserts the parenthetical resolves to it.
What was missing is the rule this file pins: every spelling in that map must fold to a key the mapped row
publishes, or to a key no row publishes yet. A spelling that another row already owns is a spelling put on
the wrong row, whatever the map says.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import channel_name_key as nk  # noqa: E402
import merge_card_frequencies as card  # noqa: E402

REGISTRY = os.path.join(ROOT, "channels_frequencies.json")


def published():
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f)


class ACardSpellingHasOneOwner(unittest.TestCase):
    def test_every_spelling_is_put_on_the_row_that_owns_it(self):
        by_key, _conflicts = nk.index(published()['channels'])
        wrong = []
        for spelling, channel_id in card.ALIASES.items():
            owner = by_key.get(nk.key(spelling))
            if owner is not None and owner != channel_id:
                wrong.append('%r is put on %r, but that key is %r\'s name' % (spelling, channel_id, owner))
        self.assertEqual([], wrong, 'the card layer would write a name onto a row that does not own it')

    def test_the_spelling_the_map_names_is_a_key_the_file_publishes(self):
        doc = published()
        by_key, conflicts = nk.index(doc['channels'])
        self.assertEqual({}, {k: v for k, v in conflicts.items() if k in
                              {nk.key(s) for s in card.ALIASES}},
                         'a spelling in the card map is a key two rows claim')

    def test_a_spelling_the_row_already_prints_is_not_written_again(self):
        doc = {"channels": [{"channel_id": "sporttv2atv2", "channel_ar": "Sport TV 2 ( \u00c5 TV 2 )",
                             "aliases_ar": ["\u00c5 TV 2"]}]}
        added = card.apply_aliases(doc, {'Sport TV 2 ( \u00c5 TV 2 )': 'sporttv2atv2'})
        self.assertEqual(0, added, 'a name the row already prints was written onto its alias list')
        self.assertEqual(["\u00c5 TV 2"], doc["channels"][0]["aliases_ar"])

    def test_the_parenthetical_sport_tv_2_is_the_row_created_for_it(self):
        self.assertEqual('sporttv2atv2', card.ALIASES.get('Sport TV 2 ( Å TV 2 )'))


if __name__ == '__main__':
    unittest.main()
