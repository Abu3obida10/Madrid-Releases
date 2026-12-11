#!/usr/bin/env python3
"""The Arabic name rule is closed: no Arabic is built from the Latin, anywhere.

Measured before it was closed: against 3,921 Latin/Arabic pairs a source states (365scores' Arabic athlete
pages) the rule reproduced the published spelling 1,017 times - 25.9%; against 165 grounds the centre states
in Arabic, 3 times - 1.8%. The misses are not spelling mistakes: Arabic does not write the short vowels the
Latin spelling writes ("Rahman" is رحمن, not راهمان), and six Arabic letters are three pairs the Latin does
not distinguish (ع/أ/ا, ح/ه, ط/ت, ص/س, ض/د, ق/ك).

So a name is Arabic when a source states it, and the Latin is published otherwise. "أبديل راهمان أوساما" is
not a worse spelling of a name than "Abdel Rahman Osama"; it is a name that does not exist, printed in the
type a reader takes for the name.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details as D  # noqa: E402
import build_match_details_feed as F  # noqa: E402


class TheRuleIsClosed(unittest.TestCase):
    def test_the_rule_answers_with_no_arabic(self):
        self.assertIsNone(D.translit('Khaled Galal', 'Egypt'))
        self.assertIsNone(D.translit('El Mahalla Stadium'))

    def test_a_name_with_no_source_keeps_its_latin_and_says_why(self):
        # 2026-12-11: this used `Khaled Galal` as the example of a name with no source, and the map now holds him -
        # the team pages became a third input and 365scores states `خالد جلال` for him at his club. That is the
        # outcome this test wanted, not a regression, so the rule is tested against a map that holds nothing
        # instead of against whatever the published map happens to carry today.
        import player_name_guard as G
        with mock.patch.object(D, 'NAMES', G.NameMap({})), mock.patch.object(D, 'CURATED', {}):
            b = D.name_block('Khaled Galal', 'u', 'Egypt')
        self.assertIsNone(b['name_ar'])
        self.assertEqual(b['name_ar_source'], 'missing')
        self.assertEqual(b['name_latin'], 'Khaled Galal')

    def test_a_name_a_source_states_is_kept(self):
        b = D.name_block('Liam Scales', 'u', 'Ireland')
        self.assertEqual(b['name_ar'], 'ليام سكيلز')
        self.assertEqual(b['name_ar_source'], 'curated')

    def test_a_ground_with_no_source_states_no_arabic(self):
        v = D.venue_block('El Mahalla Stadium', 'u', 'El-Mahalla El-Kubra')
        self.assertIsNone(v['name_ar'])
        self.assertEqual(v['name_ar_source'], 'missing')
        self.assertEqual(v['name_latin' if 'name_latin' in v else 'name'], 'El Mahalla Stadium')


class TheCityHasTheSameContract(unittest.TestCase):
    def test_the_city_carries_its_latin_and_its_state(self):
        v = D.venue_block('El Mahalla Stadium', 'u', 'El-Mahalla El-Kubra')
        self.assertEqual(v['city'], 'El-Mahalla El-Kubra')
        self.assertIsNone(v['city_ar'])
        self.assertEqual(v['city_ar_source'], 'missing')

    def test_a_ground_with_no_city_carries_no_city_fields(self):
        v = D.venue_block('Anfield', 'u')
        self.assertNotIn('city', v)
        self.assertNotIn('city_ar', v)

    def test_a_stated_city_arabic_is_published_with_its_source(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'city': 'El-Mahalla El-Kubra',
                        'city_ar': 'المحلة', 'city_ar_source': 'source'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertEqual(v['city_ar'], 'المحلة')
        self.assertEqual(v['city_ar_source'], 'source')
        self.assertIsNone(v['city_ar_absent'])

    def test_a_rule_built_city_arabic_is_not_published(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'city': 'El-Mahalla El-Kubra',
                        'city_ar': 'الماحالة الكوبرة', 'city_ar_source': 'generated'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertIsNone(v['city_ar'])
        self.assertEqual(v['city_ar_absent'], 'not_published')

    def test_a_city_with_no_arabic_says_so(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'city': 'El-Mahalla El-Kubra'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertEqual(v['city_ar_absent'], 'no_source_states_it')


class AStatedNameBeatsARuleBuiltOne(unittest.TestCase):
    """92 of the 363 rows that published a rule-built stadium name had a stated one in the centre, unread."""

    def test_the_centre_stated_arabic_replaces_the_rule_built_one(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'name_ar': 'ملعب إيل ماهالا',
                        'name_ar_source': 'generated', 'city': 'El-Mahalla El-Kubra'},
              'source_url': 'u', 'read_at_utc': 't'}
        rec = {'stadium_ar': 'ملعب المحلة', 'stadium_ar_provenance': {
            'name_source': 'source', 'source_url': 'https://www.filgoal.com/matches/1', 'read_at_utc': 't2'}}
        v = F.build_venue(rec, lu, {}, {})
        self.assertEqual(v['name_ar'], 'ملعب المحلة')
        self.assertEqual(v['name_ar_source'], 'source')
        self.assertIsNone(v['name_ar_absent'])
        self.assertEqual(v['provenance']['name_ar']['source_url'], 'https://www.filgoal.com/matches/1')

    def test_a_rule_built_name_with_no_stated_one_is_not_published(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'name_ar': 'ملعب إيل ماهالا',
                        'name_ar_source': 'generated'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertIsNone(v['name_ar'])
        self.assertEqual(v['name_ar_absent'], 'not_published')

    def test_a_ground_whose_read_states_no_arabic_publishes_the_latin_and_the_reason(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'name_ar': None, 'name_ar_source': 'missing'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertIsNone(v['name_ar'])
        self.assertEqual(v['name_ar_absent'], 'not_published')
        self.assertEqual(v['name_latin'], 'El Mahalla Stadium')


class TheCityHasAStatedNameOrAReason(unittest.TestCase):
    """A Latin city on an Arabic screen is either named in Arabic from a page, or the document says why not."""

    def test_a_city_in_the_table_takes_its_arabic_name_and_the_page(self):
        import build_match_details_feed as b
        table = {'Doha': {'from': 'Doha', 'to': 'الدوحة',
                          'source_url': 'https://ar.wikipedia.org/wiki/Doha',
                          'read_at_utc': '2026-12-11T00:00:00Z'}}
        doc = {'venue': {'name_latin': 'X', 'city': 'Doha'}}
        counts = b.apply_city_names(doc, table=table)
        self.assertEqual(doc['venue']['city_ar'], 'الدوحة')
        self.assertEqual(doc['venue']['city_ar_source'], 'source')
        self.assertEqual(doc['venue']['provenance']['city_ar']['source_url'], table['Doha']['source_url'])
        self.assertEqual(counts['filled'], 1)

    def test_a_city_with_no_page_says_so(self):
        import build_match_details_feed as b
        doc = {'venue': {'name_latin': 'X', 'city': 'Nowhereville'}}
        counts = b.apply_city_names(doc, table={})
        self.assertNotIn('city_ar', doc['venue'])
        self.assertEqual(doc['venue']['city_ar_absent'], 'no_arabic_page')
        self.assertEqual(counts['absent'], 1)

    def test_a_compound_city_matches_its_city_part(self):
        import build_match_details_feed as b
        table = {'Los Angeles': {'from': 'Los Angeles', 'to': 'لوس أنجلوس'}}
        doc = {'venue': {'city': 'Los Angeles, California'}}
        b.apply_city_names(doc, table=table)
        self.assertEqual(doc['venue']['city_ar'], 'لوس أنجلوس')

class TheCountryToo(unittest.TestCase):

    def test_a_country_in_the_table_takes_its_arabic_name(self):
        import build_match_details_feed as b
        table = {'Germany': {'from': 'Germany', 'to': 'ألمانيا', 'source_url': 'https://ar.wikipedia.org/wiki/Germany'}}
        doc = {'venue': {'country': 'Germany'}}
        counts = b.apply_country_names(doc, table=table)
        self.assertEqual(doc['venue']['country_ar'], 'ألمانيا')
        self.assertEqual(counts['filled'], 1)

    def test_a_country_already_arabic_is_left_alone(self):
        import build_match_details_feed as b
        doc = {'venue': {'country': 'ألمانيا'}}
        counts = b.apply_country_names(doc, table={})
        self.assertNotIn('country_ar_absent', doc['venue'])
        self.assertEqual(counts['absent'], 0)

    def test_a_country_with_no_page_says_so(self):
        import build_match_details_feed as b
        doc = {'venue': {'country': 'Atlantis'}}
        b.apply_country_names(doc, table={})
        self.assertEqual(doc['venue']['country_ar_absent'], 'no_arabic_page')

class NoLatinNameWithoutAReason(unittest.TestCase):
    """The column that must read zero: a Latin name published with no Arabic and no written reason."""

    def test_a_latin_name_with_no_arabic_gets_a_reason(self):
        import build_match_details_feed as b
        doc = {'referee': {'name_latin': 'Simon Hooper'},
               'coaches': {'home': {'name_latin': 'Samy Elsoudany'}}}
        counts = b.ensure_name_ar_reason(doc)
        self.assertEqual(doc['referee']['name_ar_absent'], 'not_published')
        self.assertEqual(doc['coaches']['home']['name_ar_absent'], 'not_published')
        self.assertEqual(counts['written'], 2)

    def test_an_arabic_name_gets_no_reason(self):
        import build_match_details_feed as b
        doc = {'venue': {'name_latin': 'X', 'name_ar': 'إكس'}}
        counts = b.ensure_name_ar_reason(doc)
        self.assertNotIn('name_ar_absent', doc['venue'])
        self.assertEqual(counts['written'], 0)

class NothingGeneratedShips(unittest.TestCase):
    """The close reaches the file that ships, not only the builder that writes it.

    `build_venue` stopped writing a rule-built Arabic name on 2026-12-10, and the served file still carried 363
    rows with `name_ar_source: "generated"`: a document this build did not rebuild keeps the block the last build
    published, and a stopped row is carried whole. `strip_generated_names` runs on the document that ships.
    """

    def test_a_carried_ground_loses_the_rule_built_name_and_keeps_the_latin(self):
        doc = {'venue': {'name_latin': 'El Mahalla Stadium', 'name_ar': 'ملعب إيل ماهالا',
                         'name_ar_source': 'generated', 'city': 'El-Mahalla El-Kubra', 'capacity': 29000}}
        counts = F.strip_generated_names(doc)
        self.assertEqual(counts['venue'], 1)
        self.assertNotIn('name_ar', doc['venue'])
        self.assertNotIn('name_ar_source', doc['venue'])
        self.assertEqual(doc['venue']['name_ar_absent'], 'not_published')
        self.assertEqual(doc['venue']['name_latin'], 'El Mahalla Stadium')

    def test_a_rule_built_city_goes_the_same_way(self):
        doc = {'venue': {'name_latin': 'X', 'city': 'Sinsheim', 'city_ar': 'زينسهايم',
                         'city_ar_source': 'generated'}}
        counts = F.strip_generated_names(doc)
        self.assertEqual(counts['city'], 1)
        self.assertNotIn('city_ar', doc['venue'])
        self.assertEqual(doc['venue']['city_ar_absent'], 'not_published')

    def test_the_parked_person_name_is_deleted_not_left_beside_a_null(self):
        doc = {'players': {'home': {'stars': [{'name_latin': 'Marwan Attia',
                                               'name_ar_generated': 'ماروان أتيا',
                                               'name_ar_absent': 'not_published'}]}}}
        counts = F.strip_generated_names(doc)
        self.assertEqual(counts['parked'], 1)
        entry = doc['players']['home']['stars'][0]
        self.assertNotIn('name_ar_generated', entry)
        self.assertEqual(entry['name_ar_absent'], 'not_published')
        self.assertEqual(entry['name_latin'], 'Marwan Attia')

    def test_a_source_marker_with_no_name_under_it_goes_too(self):
        """`name_ar_source: "generated"` on a row with no `name_ar` reads as a name that is still there.

        Measured on the served 2026-12-11T02:13:49Z index: 366 documents carried the marker while none of them
        drew a generated name - 218 of them a referee block whose name the naming rule had already dropped.
        """
        doc = {'referee': {'name_latin': 'Omar Al Ali', 'name_ar_source': 'generated',
                           'country': 'United Arab Emirates'}}
        counts = F.strip_generated_names(doc)
        self.assertEqual(counts['marker'], 1)
        self.assertNotIn('name_ar_source', doc['referee'])
        self.assertEqual(doc['referee']['name_ar_absent'], 'not_published')
        self.assertEqual(doc['referee']['name_latin'], 'Omar Al Ali')

    def test_a_rule_built_alternate_spelling_is_dropped(self):
        doc = {'coaches': {'home': {'name_ar': 'تاي ها بارك', 'name_ar_source': 'source',
                                    'name_ar_alternate': {'value': 'تاي ها بارك', 'name_ar_source': 'generated',
                                                          'source': 'FotMob team page'}}}}
        counts = F.strip_generated_names(doc)
        self.assertEqual(counts['marker'], 1)
        self.assertNotIn('name_ar_alternate', doc['coaches']['home'])
        self.assertEqual(doc['coaches']['home']['name_ar'], 'تاي ها بارك')

    def test_a_refused_person_name_takes_its_marker_with_it(self):
        doc = {'referee': {'name_ar': 'ميتشايل أوليفير', 'name_ar_source': 'generated',
                           'name_latin': 'Michael Oliver'}}
        F.strip_generated_names(doc)
        self.assertNotIn('name_ar_source', doc['referee'])

    def test_a_name_a_source_states_is_not_touched(self):
        doc = {'venue': {'name_latin': 'Villa Park', 'name_ar': 'فيلا بارك', 'name_ar_source': 'source'}}
        counts = F.strip_generated_names(doc)
        self.assertEqual(sum(counts.values()), 0)
        self.assertEqual(doc['venue']['name_ar'], 'فيلا بارك')
        self.assertEqual(doc['venue']['name_ar_source'], 'source')

    def test_the_record_of_a_refused_name_is_kept(self):
        doc = {'renderings': [{'field': 'venue.name_ar',
                               'values': [{'value': 'ملعب إيل ماهالا', 'name_ar_source': 'generated'}]}]}
        F.strip_generated_names(doc)
        self.assertEqual(doc['renderings'][0]['values'][0]['value'], 'ملعب إيل ماهالا')

    def test_a_carried_document_is_rewritten_so_the_close_reaches_it(self):
        """A file the cycle does not rebuild is not in `docs`, so the write loop never sees it."""
        carried = ['a', 'b', 'c']
        store = {
            'a': {'venue': {'name_latin': 'El Mahalla Stadium', 'name_ar': 'ملعب إيل ماهالا',
                            'name_ar_source': 'generated'}},
            'b': {'venue': {'name_latin': 'Villa Park', 'name_ar': 'فيلا بارك', 'name_ar_source': 'source'}},
            'c': {'players': {'home': {'stars': [{'name_latin': 'X', 'name_ar_generated': 'إكس'}]}}},
        }
        docs = {'a': {'venue': {'name_latin': 'rebuilt this cycle'}}}
        wrote = F.strip_generated_in_carried(carried, docs, lambda mk: store.get(mk))
        self.assertEqual(wrote, ['c'])
        self.assertIn('c', docs)
        self.assertNotIn('name_ar_generated', docs['c']['players']['home']['stars'][0])
        self.assertNotIn('b', docs, 'a document with nothing generated is not rewritten')
        self.assertEqual(docs['a']['venue']['name_latin'], 'rebuilt this cycle',
                         'a row the cycle built keeps its built document')



class AStatedGroundCarriesItsPage(unittest.TestCase):
    """A ground name taken from a page publishes the page with it, not just the word "correction"."""

    def test_the_url_and_read_time_reach_the_provenance(self):
        import name_corrections as N
        table = {('stadium_ar', N.norm('Estadio Bernabéu')): {
            'field': 'stadium_ar', 'from': 'Estadio Bernabéu', 'to': 'ملعب سانتياغو برنابيو',
            'method': 'attested', 'source_url': 'https://ar.wikipedia.org/wiki/x',
            'read_at_utc': '2026-12-10T23:38:30Z'}}
        rows = [{'stadium_ar': 'Estadio Bernabéu'}]
        self.assertEqual(N.apply(rows, table=table), 1)
        self.assertEqual(rows[0]['stadium_ar'], 'ملعب سانتياغو برنابيو')
        prov = rows[0]['stadium_ar_provenance']
        self.assertEqual(prov['source_url'], 'https://ar.wikipedia.org/wiki/x')
        self.assertEqual(prov['read_at_utc'], '2026-12-10T23:38:30Z')

    def test_every_attested_ground_correction_names_a_page(self):
        import name_corrections as N
        for (field, _key), c in N.load().items():
            if field != 'stadium_ar' or c.get('method') != 'attested':
                continue
            self.assertTrue(c.get('source_url'), 'no page: %s' % c.get('from'))
            self.assertTrue(c.get('read_at_utc'), 'no read time: %s' % c.get('from'))

    def test_a_transliteration_row_marks_the_value_it_writes(self):
        """A name built by a rule says so on the row, so the strip can refuse it the way it refuses a generated one."""
        import name_corrections as N
        table = {('stadium_ar', N.norm('Some Stadion')): {
            'field': 'stadium_ar', 'from': 'Some Stadion', 'to': 'سوم شتاديون',
            'method': 'transliteration', 'note': 'transliteration'}}
        rows = [{'stadium_ar': 'Some Stadion'}]
        self.assertEqual(N.apply(rows, table=table), 1)
        self.assertEqual(rows[0]['stadium_ar_source'], 'transliteration')
        self.assertEqual(rows[0]['stadium_ar_provenance']['source'], 'name_correction_transliteration')

    def test_the_strip_refuses_a_transliterated_name(self):
        import build_match_details_feed as b
        doc = {'venue': {'name_latin': 'Some Stadion', 'name_ar': 'سوم شتاديون',
                         'name_ar_source': 'transliteration'}}
        counts = b.strip_generated_names(doc)
        self.assertNotIn('name_ar', doc['venue'])
        self.assertEqual(doc['venue']['name_ar_absent'], 'not_published')
        self.assertEqual(counts['venue'], 1)

    def test_no_ground_stores_the_latin_name_in_the_arabic_field(self):
        """A value copied from the Latin column is not an Arabic name; it is the Latin one wearing the Arabic field.

        The table is the one place a name is written by hand, so it is also the place a hand can paste the Latin
        column in and leave a row that looks covered and states nothing.
        """
        import re
        import name_corrections as N
        for (field, _key), c in N.load().items():
            if field != 'stadium_ar':
                continue
            self.assertNotEqual(c.get('to'), c.get('from'), 'latin stored as Arabic: %s' % c.get('from'))
            self.assertTrue(re.search('[\u0600-\u06FF]', c.get('to') or ''),
                            'no Arabic letters: %s' % c.get('from'))

if __name__ == '__main__':
    unittest.main()
