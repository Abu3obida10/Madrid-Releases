"""A number feed written with «HD» after it is the same feed, not a label the table cannot read.

Owner 2026-12-10: the filgoal channel column names 22 channels, and 8 of them are a numbered feed with «HD»
after the number - `beIN SPORTS 2/4/6/8/9 HD`, `أبو ظبي الرياضية HD 1/2`. The rule in `resolve` wanted the
number at the end of the label, so every one of those came back `no rule for this label` while the registry
already carried the id, and the 54 rows carrying them would land and never show. «تطبيق شاشا» was the same
kind of gap: the same carrier as «منصة شاشا», which maps, spelled as an app.

The rule here is the id, not the count: a label that names a feed the registry does not carry still gets the
refusal, and a label that names no number at all is still nobody's channel.
"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('bsv', os.path.join(ROOT, 'scripts', 'build_match_sat_verified.py'))
bsv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bsv)

IDS = {c: {'channel_id': c} for c in (
    'beinsports1', 'beinsports2', 'beinsports3', 'beinsports4', 'beinsports5', 'beinsports6', 'beinsports7',
    'beinsports8', 'beinsports9', 'beinsportsxtra1', 'abudhabisports', 'abudhabisports2', 'onsportmax')}


class NumberFeedWithHd(unittest.TestCase):
    def test_bein_with_hd_is_the_same_feed_as_without_it(self):
        for n in (2, 4, 6, 8, 9):
            for label in ('beIN SPORTS %d HD' % n, 'beIN SPORTS %d' % n):
                cid, rule = bsv.resolve(label, IDS)
                self.assertEqual((cid, rule), ('beinsports%d' % n, 'name rule'), label)

    def test_the_number_is_read_from_the_label_not_guessed(self):
        self.assertEqual(bsv.resolve('beIN SPORTS 7 HD', IDS)[0], 'beinsports7')
        self.assertEqual(bsv.resolve('beIN SPORTS 1 HD', IDS)[0], 'beinsports1')

    def test_the_turkish_feed_stays_turkey(self):
        ids = dict(IDS, beinsports1turkey={'channel_id': 'beinsports1turkey'})
        self.assertEqual(bsv.resolve('beIN Sports HD 1 TR', ids), ('beinsports1turkey', 'name rule'))

    def test_a_feed_the_registry_does_not_carry_is_still_refused(self):
        cid, rule = bsv.resolve('beIN SPORTS 12 HD', IDS)
        self.assertIsNone(cid)
        self.assertEqual(rule, 'rule matched but no such channel in the layer')

    def test_alkass_with_hd_is_the_same_feed(self):
        ids = dict(IDS, alkassone={'channel_id': 'alkassone'}, alkassthree={'channel_id': 'alkassthree'})
        self.assertEqual(bsv.resolve('الكأس 1 HD', ids), ('alkassone', 'name rule'))
        self.assertEqual(bsv.resolve('الكأس 3 HD', ids), ('alkassthree', 'name rule'))

    def test_a_label_with_no_number_is_nobody_s_channel(self):
        self.assertEqual(bsv.resolve('beIN SPORTS HD', IDS), (None, 'no rule for this label'))

    def test_abu_dhabi_with_hd_before_the_number(self):
        self.assertEqual(bsv.resolve('أبو ظبي الرياضية HD 1', IDS), ('abudhabisports', 'name rule'))
        self.assertEqual(bsv.resolve('أبو ظبي الرياضية HD 2', IDS), ('abudhabisports2', 'name rule'))
        # the spellings that already worked keep working
        self.assertEqual(bsv.resolve('أبو ظبي الرياضية 1', IDS), ('abudhabisports', 'name rule'))
        self.assertEqual(bsv.resolve('أبوظبي HD1', IDS), ('abudhabisports', 'name rule'))


class ShashaNamedAsAnApp(unittest.TestCase):
    def test_the_app_spelling_is_the_same_carrier(self):
        self.assertEqual(bsv.PLATFORMS.get(bsv.clean('تطبيق شاشا').lower()), 'shasha')

    def test_the_spellings_that_already_mapped_still_map(self):
        for label in ('منصة شاشا', 'شاشا', 'Shasha'):
            self.assertEqual(bsv.PLATFORMS.get(bsv.clean(label).lower()), 'shasha', label)


if __name__ == '__main__':
    unittest.main()
