#!/usr/bin/env python3
"""A page's HTML escaping is undone once before a name is published, and the fields are named.

A source hands its text over escaped, so a ground arrived as `استاد الملك عبد الله &quot;الإنماء&quot;` and the
screen drew the entity itself. The value is unescaped in place, once, and the fields it changed are written on the
row so a reader can see what this build altered. Once only: a name that legitimately contains an ampersand must
not be read as an entity twice, and a name with no entity in it is not touched at all.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import build_match_details_feed as F  # noqa: E402


class TheEscapingIsUndoneOnce(unittest.TestCase):
    def test_a_quoted_ground_name_is_unescaped_and_the_field_is_named(self):
        doc = {'venue': {'name_ar': 'استاد الملك عبد الله &quot;الإنماء&quot;'}}
        fixed = F.decode_entities_once(doc)
        self.assertEqual(doc['venue']['name_ar'], 'استاد الملك عبد الله "الإنماء"')
        self.assertEqual(fixed, ['venue.name_ar'])
        self.assertEqual(doc['entities_decoded'], ['venue.name_ar'])

    def test_a_decoded_value_is_not_decoded_again(self):
        # The pass runs on the document built from the page's own string, so the next build starts from the page
        # again and not from the value this build wrote. What it must not do is read a name that carries a literal
        # ampersand as an entity, which is the same test from the other side.
        doc = {'venue': {'name_ar': 'استاد "الإنماء"'}}
        self.assertEqual(F.decode_entities_once(doc), [])
        self.assertEqual(doc['venue']['name_ar'], 'استاد "الإنماء"')
        doc = {'venue': {'name_ar': 'أحمد & علي'}}
        self.assertEqual(F.decode_entities_once(doc), [])
        self.assertEqual(doc['venue']['name_ar'], 'أحمد & علي')

    def test_text_escaped_twice_is_unescaped_until_nothing_is_left(self):
        # Pipeline parent 2026-12-10: the published documents carry `&amp;quot;`, which is the source escaping its
        # text twice. One unescape leaves `&quot;` on the screen, so the pass runs until no entity pattern is left.
        doc = {'coaches': {'home': {'name_ar': 'عمر عبد الربي &amp;quot;كينيا&amp;quot;'}},
               'venue': {'name_ar': 'استاد الملك عبد الله &amp;quot;الإنماء&amp;quot;'}}
        fixed = F.decode_entities_once(doc)
        self.assertEqual(doc['coaches']['home']['name_ar'], 'عمر عبد الربي "كينيا"')
        self.assertEqual(doc['venue']['name_ar'], 'استاد الملك عبد الله "الإنماء"')
        self.assertNotIn('&', doc['venue']['name_ar'])
        self.assertEqual(sorted(fixed), ['coaches.home.name_ar', 'venue.name_ar'])

    def test_the_three_index_marks_are_not_counted_as_stopped_fields(self):
        # Pipeline parent 2026-12-10: shadowed_by, shadowed_reason and no_read_reason_code are keys the row
        # writes about itself. They sat in stopped.fields as if they were fields a page stopped stating.
        doc = {'stopped': {'fields': ['venue.city', 'shadowed_by', 'shadowed_reason', 'no_read_reason_code'],
                           'reasons': {'venue.city': 'x', 'shadowed_by': 'y', 'no_read_reason_code': 'z'}}}
        F.strip_build_stamps(doc)
        self.assertEqual(doc['stopped']['fields'], ['venue.city'])
        self.assertEqual(sorted(doc['stopped']['reasons']), ['venue.city'])

    def test_a_name_with_no_entity_is_not_touched(self):
        doc = {'venue': {'name_ar': 'ملعب فرانسو حريري'}, 'coaches': {'home': {'name_ar': 'ثائر أحمد'}}}
        self.assertEqual(F.decode_entities_once(doc), [])
        self.assertNotIn('entities_decoded', doc)

    def test_a_list_of_names_is_walked(self):
        doc = {'players': {'home': {'stars': [{'name_ar': 'أحمد &amp; علي'}]}}}
        fixed = F.decode_entities_once(doc)
        self.assertEqual(doc['players']['home']['stars'][0]['name_ar'], 'أحمد & علي')
        self.assertEqual(fixed, ['players.home.stars[0].name_ar'])



class TheKeyThisBuildWritesAboutItsOwnWork(unittest.TestCase):
    def test_entities_decoded_is_metadata_for_both_readers(self):
        # The key only exists on a document that had an entity to fix. When the next cycle has nothing to fix it
        # goes away, and a reader that does not know it is this build's own work reads that as a lost field.
        self.assertIn('entities_decoded', F.BUILD_METADATA)
        import os as _os
        import sys as _sys
        _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                                          'scripts', 'feed_gate'))
        import validate_feeds as V
        self.assertIn('entities_decoded', V.BUILD_METADATA_FIELDS)


if __name__ == '__main__':
    unittest.main()
