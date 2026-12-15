"""A broken link on a later row does not cancel the logo an earlier row carries.

Owner 2026-12-15 11:46 Cairo (parent): the logo column takes the last non-empty `tvg-logo` per channel name, which is
what the app does, so the file matches what is on screen. But a later row holding a broken link (`HIDDENrakuten-...`)
cancelled a good one before it: 5 names (10 rows) lost their logo that way - |FR| FIFA+ FHD, ALERTE COBRA HD,
Z NATION HD, LES ROUTES DU PARADIS HD, UN SI GRAND SOLEIL HD. Measured on the real index: 2363 -> 2368 of 5762.

The rule pinned here: the last row still wins when it survives the filters; when it does not, the nearest earlier row
that does is the one the name keeps; a name whose rows are all broken keeps nothing.
"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULE = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'logo_column.py')

GOOD = 'https://img.example.test/logo.png'
BROKEN = 'https://tvlogos.sytes.net/HIDDENrakuten-x.png'   # a host the column drops
DROP = 'https://img.example.test/logo.svg'                  # a format BitmapFactory cannot read


def load():
    spec = importlib.util.spec_from_file_location('logo_column', MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ABrokenLaterLinkDoesNotCancelAGoodLogo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load()

    def column(self, rows):
        column, _shared = self.mod.build(rows, set(), set())
        return dict(column)

    def test_a_broken_last_row_gives_way_to_the_good_one_before_it(self):
        rows = [('|FR| FIFA+ FHD', GOOD), ('|FR| FIFA+ FHD', BROKEN)]
        self.assertEqual(GOOD, self.column(rows)['|FR| FIFA+ FHD'])

    def test_a_dropped_host_on_the_last_row_gives_way_too(self):
        rows = [('Z NATION HD', GOOD), ('Z NATION HD', DROP)]
        self.assertEqual(GOOD, self.column(rows)['Z NATION HD'])

    def test_the_last_row_still_wins_when_it_survives(self):
        other = 'https://img.example.test/other.png'
        rows = [('ALERTE COBRA HD', GOOD), ('ALERTE COBRA HD', other)]
        self.assertEqual(other, self.column(rows)['ALERTE COBRA HD'])

    def test_a_name_whose_rows_are_all_broken_keeps_nothing(self):
        rows = [('UN SI GRAND SOLEIL HD', BROKEN), ('UN SI GRAND SOLEIL HD', DROP)]
        self.assertEqual('', self.column(rows)['UN SI GRAND SOLEIL HD'])

    def test_a_name_with_one_good_row_is_unchanged(self):
        rows = [('LES ROUTES DU PARADIS HD', GOOD)]
        self.assertEqual(GOOD, self.column(rows)['LES ROUTES DU PARADIS HD'])


if __name__ == '__main__':
    unittest.main()
