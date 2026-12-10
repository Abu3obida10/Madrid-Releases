"""The sources page lists the addresses that were read, and counts the family it cannot read.

Owner 2026-12-10 (parent): the block built https://t.me/s/<name> and the label `telegram` for every row in `per`,
and `per` holds the fifteen X profiles under names prefixed `x:`. So fifteen rows published a telegram address that
was never the source - every one of them reads 403 to anyone who checks it - and the family that was actually
refused (x.com, 403 on every profile) was invisible. X does not ship until there is a route that is not a login.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_news_ticker as T  # noqa: E402


class ASourceIsReadWhereItLives(unittest.TestCase):

    def test_a_telegram_channel_is_read_at_its_preview(self):
        self.assertEqual(T.source_url('AlNassr', 'telegram'), 'https://t.me/s/AlNassr')

    def test_an_x_profile_is_not_a_telegram_path(self):
        self.assertEqual(T.source_url('x:Fotball_Today', 'x'), 'https://x.com/Fotball_Today')
        # the prefix alone is enough: the name is the namespace, the kind is the same fact stated
        self.assertEqual(T.source_url('x:Fotball_Today'), 'https://x.com/Fotball_Today')

    def test_the_published_list_holds_the_sources_that_were_read(self):
        per = {'AlNassr': {'ok': True, 'kind': 'telegram', 'posts': 3, 'items_kept': 2, 'newest': 't'},
               'x:Fotball_Today': {'ok': False, 'kind': 'x', 'error': 'HTTPError: HTTP Error 403: Forbidden',
                                   'blocked': True, 'state': 'blocked', 'attempts': 3,
                                   'first_seen': '2026-12-08T00:00:00Z', 'last_seen': '2026-12-10T22:00:00Z'}}
        sources, not_carried = T.publish_sources(per)
        self.assertEqual([s['name'] for s in sources], ['AlNassr'])
        self.assertEqual(sources[0]['url'], 'https://t.me/s/AlNassr')
        self.assertEqual(sources[0]['kind'], 'telegram')
        self.assertTrue(sources[0]['ok'])
        self.assertEqual(not_carried['x']['count'], 1)
        # the block state travels with the count: "refused, three attempts, since the 8th" is a fact
        self.assertEqual(not_carried['x']['attempts'], 3)
        self.assertEqual(not_carried['x']['first_seen'], '2026-12-08T00:00:00Z')
        self.assertIn('x.com', not_carried['x']['why'])

    def test_a_row_says_which_kind_it_is_even_when_the_map_does_not(self):
        per = {'x:7ASRI_SPORTS': {'ok': True, 'posts': 0}}
        sources, not_carried = T.publish_sources(per)
        self.assertEqual(sources, [])
        self.assertEqual(not_carried['x']['count'], 1)

    def test_the_summary_is_a_count_of_what_works(self):
        per = {'AlNassr': {'ok': True, 'kind': 'telegram', 'posts': 3},
               'x:Fotball_Today': {'ok': False, 'kind': 'x', 'state': 'blocked', 'attempts': 2},
               'x:7ASRI_SPORTS': {'ok': False, 'kind': 'x', 'state': 'blocked', 'attempts': 2}}
        sources, not_carried = T.publish_sources(per)
        summary = T.sources_summary(sources, not_carried)
        self.assertEqual(summary['read'], 1)
        # Arabic numerals, the same shape the rest of the file states a number in
        self.assertEqual(summary['line_ar'], '١ مصدر شغال')
        # one collapsed line for the family, not one row per address
        self.assertEqual(summary['not_carried_line_ar'], 'و٢ حساب X مش متقرا')
        self.assertEqual(summary['not_carried'][0]['count'], 2)
        self.assertEqual(sorted(summary['not_carried'][0]['names']), ['7ASRI_SPORTS', 'Fotball_Today'])

    def test_nothing_is_collapsed_when_every_source_is_read(self):
        sources, not_carried = T.publish_sources({'AlNassr': {'ok': True, 'kind': 'telegram', 'posts': 1}})
        summary = T.sources_summary(sources, not_carried)
        self.assertIsNone(summary['not_carried_line_ar'])
        self.assertEqual(summary['not_carried'], [])


if __name__ == '__main__':
    unittest.main()
