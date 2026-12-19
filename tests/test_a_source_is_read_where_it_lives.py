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


# Owner 2026-12-19: the owner's rule is Latin digits in every published file and Arabic-Indic in the Quran files
# only. sources_summary used to translate its own counts into Arabic-Indic digits, which is why news.json carried
# them after the general conversion had run - the expectations here now read the Latin digits it writes.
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
        sources, not_carried, carried = T.publish_sources(per)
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
        # the prefix is the namespace: a row that carries no `kind` is still an X profile, and a refused one is not
        # carried. (2026-12-11: this row used to be `ok: True, posts: 0` and was still counted as not carried - the
        # defect this file now pins: an account that answered is not a missing source.)
        per = {'x:7ASRI_SPORTS': {'ok': False, 'error': 'HTTP Error 403: Forbidden'}}
        sources, not_carried, carried = T.publish_sources(per)
        self.assertEqual(sources, [])
        self.assertEqual(not_carried['x']['count'], 1)
        self.assertEqual(carried, 0)

    def test_one_verdict_for_a_family_that_half_answered(self):
        # Measured 2026-12-11 on the build that served 06:25:30Z (commit 6e9325e8): news.json said fifteen X
        # accounts were not read, and health/news_status.json from the same commit said `sources_not_carried: 1`,
        # because fourteen of the fifteen had answered. One run, one answer.
        per = {'AlNassr': {'ok': True, 'kind': 'telegram', 'posts': 3}}
        for i in range(14):
            per['x:handle%d' % i] = {'ok': True, 'kind': 'x', 'posts': 2}
        per['x:Saad_iQ7'] = {'ok': False, 'kind': 'x', 'error': 'HTTP Error 403: Forbidden', 'state': 'blocked'}
        sources, not_carried, carried = T.publish_sources(per)
        summary = T.sources_summary(sources, not_carried, carried)
        # the status file's number and the page's number are the same question, so they are the same function
        report_side = [n for n, v in per.items() if T.not_carried_channel(n, v)]
        self.assertEqual(report_side, ['x:Saad_iQ7'])
        self.assertEqual(summary['not_carried'][0]['count'], len(report_side))
        self.assertEqual(summary['not_carried'][0]['names'], ['Saad_iQ7'])
        self.assertEqual(carried, 14)
        # the telegram channel and the fourteen X accounts that answered
        self.assertEqual(summary['read'], 15)
        self.assertEqual(summary['line_ar'], '15 مصدر شغال')
        self.assertEqual(summary['not_carried_line_ar'], 'و1 حساب X مش متقرا')

    def test_the_summary_is_a_count_of_what_works(self):
        per = {'AlNassr': {'ok': True, 'kind': 'telegram', 'posts': 3},
               'x:Fotball_Today': {'ok': False, 'kind': 'x', 'state': 'blocked', 'attempts': 2},
               'x:7ASRI_SPORTS': {'ok': False, 'kind': 'x', 'state': 'blocked', 'attempts': 2}}
        sources, not_carried, carried = T.publish_sources(per)
        summary = T.sources_summary(sources, not_carried)
        self.assertEqual(summary['read'], 1)
        # Arabic numerals, the same shape the rest of the file states a number in
        self.assertEqual(summary['line_ar'], '1 مصدر شغال')
        # one collapsed line for the family, not one row per address
        self.assertEqual(summary['not_carried_line_ar'], 'و2 حساب X مش متقرا')
        self.assertEqual(summary['not_carried'][0]['count'], 2)
        self.assertEqual(sorted(summary['not_carried'][0]['names']), ['7ASRI_SPORTS', 'Fotball_Today'])

    def test_nothing_is_collapsed_when_every_source_is_read(self):
        sources, not_carried, carried = T.publish_sources({'AlNassr': {'ok': True, 'kind': 'telegram', 'posts': 1}})
        summary = T.sources_summary(sources, not_carried)
        self.assertIsNone(summary['not_carried_line_ar'])
        self.assertEqual(summary['not_carried'], [])


if __name__ == '__main__':
    unittest.main()
