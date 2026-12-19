"""The photo counter describes the document it is published in, and names the rows it counts.

Owner 2026-12-19 (parent 17:37 EET): `competition_scorers.json` published `photos_absent: 103` at 15:07:44Z while
none of its 1,369 rows lacked a photo. The number came from `mark_photo_absent`, which runs in the 365 pass, and
`fill_photos_from_ys` filled the photos after it - a count of one moment published beside a document from another.
The owner's rule: a number without a list is not published, and the number is taken from the rows at write time.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


def doc_with(*competitions):
    return {'competitions': {name: {'scorers': rows, 'assists': []} for name, rows in competitions}}


class TheCounterDescribesTheDocument(unittest.TestCase):
    def test_a_row_with_no_photo_is_counted_and_named(self):
        doc = doc_with(('كأس ألمانيا', [{'player_ar': 'أ', 'photo': None, 'photo_absent': 'not_in_source'}]))
        n, _ = B.count_photo_absence(doc)
        self.assertEqual(n, 1)
        self.assertIsInstance(doc['photos_absent'], list, 'a number without a list is not published')
        self.assertEqual(doc['photos_absent_n'], 1)
        self.assertEqual(doc['photos_absent_by_competition'], {'كأس ألمانيا': 1})
        self.assertEqual(doc['photos_absent'][0]['competition'], 'كأس ألمانيا')
        self.assertEqual(doc['photos_absent'][0]['why'], 'not_in_source')

    def test_a_photo_filled_after_the_365_pass_is_not_counted_as_absent(self):
        """The published defect: the 365 pass marked the row absent, the ys pass filled it, the count stayed wrong."""
        doc = doc_with(('كأس ألمانيا', [{'player_ar': 'ب', 'photo': 'https://imgs.ysscores.com/player/1.png',
                                         'photo_absent': 'not_looked_up', 'ys_player_id': '947901'}]))
        n, _ = B.count_photo_absence(doc)
        self.assertEqual(n, 0, 'the row carries a photo now')
        self.assertEqual(doc['photos_absent'], [])
        self.assertEqual(doc['photos_absent_n'], 0)
        self.assertEqual(doc['photos_absent_by_competition'], {})

    def test_a_photo_built_from_the_ys_id_does_not_hide_the_missing_365_id(self):
        doc = doc_with(('دوري الدرجة الأولى الإنجليزي',
                        [{'player_ar': 'ويل لانكشير', 'photo': 'https://imagecache.365scores.com/.../Athletes/177214',
                          'player_id': None, 'ys_player_id': '1417094'}]))
        _, no_pid = B.count_photo_absence(doc)
        self.assertEqual(no_pid, 1)
        self.assertEqual(doc['player_id_absent_by_competition'], {'دوري الدرجة الأولى الإنجليزي': 1})
        self.assertEqual(doc['player_id_absent_n'], 1)

    def test_the_count_equals_the_rows_it_names(self):
        doc = doc_with(('أ', [{'player_ar': 'x', 'photo': None}, {'player_ar': 'y', 'photo': 'u'}]),
                       ('ب', [{'player_ar': 'z', 'photo': None}]))
        B.count_photo_absence(doc)
        self.assertEqual(doc['photos_absent_n'], len(doc['photos_absent']))
        self.assertEqual(sum(doc['photos_absent_by_competition'].values()), doc['photos_absent_n'])
        self.assertEqual(doc['photos_absent_by_competition'], {'أ': 1, 'ب': 1})
