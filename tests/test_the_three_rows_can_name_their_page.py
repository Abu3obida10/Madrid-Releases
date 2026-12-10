"""A row that keeps a time has to be able to name the page that states it, and the repair has to still apply.

Three fixtures carried a kickoff with nothing behind it: kickoff_state unrecorded, no kickoff_sources, and no
fixture_layer_source. Two of them are clubs the lane watches, so a wrong time there is found by the person reading
the card before it is found here. Each was read on its own match page and the page's own GMT stamp matched the
published minute, so the time stays and the read is recorded against it.

A repair only lands on a row whose published time is the time the page was read for. That is the guard, and it is
also how a repair goes quiet: the row moves, the entry stops applying, and the count says skipped_value_differs to
nobody. So the shipped entries are checked against the published file here.
"""
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
REPAIRS = os.path.join(REPO, 'data', 'kickoff_record_repairs.json')
ZED = os.path.join(REPO, 'data', 'match_channels_patch_20261210_zed.json')
WATCHED = ('2026-12-13|20:00|ys:8633|ys:8371',
           '2026-12-14|18:00|ys:101745|ys:139526',
           '2026-12-13|19:00|ys:9826|ys:10260')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


class TheThreeRowsCanNameTheirPage(unittest.TestCase):

    def setUp(self):
        self.centre = {r.get('match_key'): r for r in load(os.path.join(REPO, 'match_center.json'))['matches']}
        self.repairs = {e['match_key']: e for e in load(REPAIRS)['repairs']}

    def test_each_watched_row_has_a_repair_whose_value_is_the_published_minute(self):
        for k in WATCHED:
            self.assertIn(k, self.repairs, 'no recorded read for %s' % k)
            self.assertIn(k, self.centre)
            self.assertEqual(self.repairs[k]['value_utc'], self.centre[k]['kickoff_utc'],
                             '%s would be skipped as value_differs' % k)

    def test_each_repair_names_a_page_and_a_read_time(self):
        for k in WATCHED:
            e = self.repairs[k]
            self.assertTrue(str(e['url']).startswith('https://'))
            self.assertTrue(e.get('read_at_utc'))
            self.assertTrue(e.get('prose'))

    def test_the_zed_correction_replaces_an_unsourced_pin_with_the_page(self):
        c = load(ZED)['corrections'][0]
        self.assertEqual(c['row']['kickoff_utc'], '2026-12-14T18:00:00Z')
        self.assertEqual(c['row']['kickoff_corrected_from'], '2026-12-14T15:00:00Z')
        self.assertIn('5996784', c['row']['kickoff_source'])
        self.assertTrue(c['row']['kickoff_sources'][0].get('identity_checked'))


if __name__ == '__main__':
    unittest.main()
