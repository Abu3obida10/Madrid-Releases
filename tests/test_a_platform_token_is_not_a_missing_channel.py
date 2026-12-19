"""An app token is a closed answer, not a channel the served file is missing.

Owner 2026-12-19 (parent 08:39 EET). `channel_name_missing_in_served` counted the centre's «ستارزبلاي · تطبيق» on
`2026-12-20|19:45|ys:8524|ys:9875` as a channel the viewer never saw. The centre was saying «this fixture is on the
StarzPlay app» - the `platform_only` box, which is closed, not missing. A counter that counts something that is not
a defect as one is the same family of error the four boxes exist to end.

The exclusion is deliberately narrow: a token carrying «تطبيق» or «منصة», or one whose word is a platform the owner
named (ستارزبلاي · شاشا · إس تي سي تي في · ثمانية · شاهد) and its Latin spelling. Every other unknown token stays a
missing channel, because a wide exclusion would hide a real absence - that is the second test here.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'pipeline', 'channels_lane', 'code'))
import build_upcoming as B  # noqa: E402


def centre(match_key, channel_ar):
    return {'match_key': match_key, 'channel_ar': channel_ar}


def served(match_key, channel):
    return {'match_key': match_key, 'channel': channel, 'pairs': [{'channel': channel}]}


class APlatformTokenIsNotAMissingChannel(unittest.TestCase):
    def test_an_app_token_is_counted_apart_and_missing_returns_zero(self):
        d = B.channel_name_disagreement([centre('k1', 'ستارزبلاي · تطبيق')], [served('k1', None)])
        self.assertEqual(d['missing_in_served'], 0)
        self.assertEqual(d['platform_token_not_channel'], 1)
        self.assertEqual(d['platform_token_keys'],
                         [{'match_key': 'k1', 'centre': 'ستارزبلاي · تطبيق', 'served': None, 'why': 'marker'}])
        self.assertEqual(d['platform_token_by_reason'], {'marker': 1})
        self.assertEqual(d['missing_keys'], [])

    def test_a_real_channel_still_counts_as_missing(self):
        """The case the counter exists for must still fail after the change."""
        d = B.channel_name_disagreement([centre('k2', 'بي إن سبورت 1')], [served('k2', None)])
        self.assertEqual(d['missing_in_served'], 1)
        self.assertEqual(d['platform_token_not_channel'], 0)
        self.assertEqual(d['missing_keys'], [{'match_key': 'k2', 'centre': 'بي إن سبورت 1'}])

    def test_a_named_platform_is_not_the_same_reason_as_the_word_app(self):
        """The box says which of the two reasons it counted, so a brand name is not hidden inside «تطبيق»."""
        self.assertEqual(B.platform_token_reason('شاهد · تطبيق'), 'marker')
        self.assertEqual(B.platform_token_reason('ثمانية 1'), 'named')
        self.assertEqual(B.platform_token_reason('إس تي سي تي في'), 'named')
        self.assertIsNone(B.platform_token_reason('بي إن سبورت 1'))

    def test_the_exclusion_is_narrow(self):
        # the platforms the owner named, in the spellings the sources print
        for name in ('ستارزبلاي · تطبيق', 'تطبيق شاشا', 'إس تي سي تي في', 'قنوات ثمانية', 'MBC شاهد | رياضة',
                     'StarzPlay · app', 'Thmanyah منصة ثمانية', 'Kuwait 51 منصة'):
            self.assertTrue(B.is_platform_token(name), name)
        # a channel is a channel: an unknown or ordinary name is never swept into the platform box
        for name in ('قناة النيل الرياضية', 'SPOTV', 'بي إن سبورت 1', 'DAZN 5 POR', 'تمازيغت (بث أرضي)',
                     'Arryadia TNT الارضية المغربية', 'المغربية {5} بث أرضي'):
            self.assertFalse(B.is_platform_token(name), name)

    def test_the_boxes_still_add_up_on_a_mixed_page(self):
        d = B.channel_name_disagreement(
            [centre('a', 'ستارزبلاي · تطبيق'), centre('b', 'بي إن سبورت 1'), centre('c', 'بي إن سبورت 2')],
            [served('a', None), served('b', None), served('c', 'بي إن سبورت 2')])
        self.assertEqual(d['compared'], 3)
        self.assertEqual(d['platform_token_not_channel'], 1)
        self.assertEqual(d['missing_in_served'], 1)
        self.assertEqual(d['both_agree'], 1)
        self.assertEqual(d['platform_token_by_reason'], {'marker': 1})


if __name__ == '__main__':
    unittest.main()
