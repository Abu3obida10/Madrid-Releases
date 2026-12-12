"""What the filgoal reader takes off a page, and how it decides a page is this fixture's.

Owner 2026-12-09 (parent): 151 rows of the details index say no page has been read for the fixture, and
two of the three causes are here. The #match-aux block opens with a nested div on the pages that carry
the "توقع المباراة" widget, so a non-greedy `(.*?)</div>` stopped at that inner div and lost the stadium,
the kickoff datetime, the channel, the commentator and the referee - and `verify()` rejects a page with
no datetime, so the fixture could never be attached. And two spellings we hold fail against the source's
own: إيبسويتش against إبسويتش, السويس بتروجيت against "م. السـويس بتروجت".

These tests never touch the network: the page is injected through the reader's own cache directory.
"""
import os
import re
import sys
import tempfile
import unittest

ROOT = tempfile.mkdtemp(prefix='filgoal-pages-')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import fetch_filgoal_pages as F  # noqa: E402

# the reader's own cache directory, not the process environment: MR_ROOT is read by other builders too
# (build_match_details_feed reads it), and a test that set it would move their root as well.
F.ROOT = ROOT
F.CACHE = os.path.join(ROOT, '.fg_cache')


# the shape of page 375953 (السويس بتروجيت x بيراميدز), read on 2026-12-09: the aux block opens with a
# nested stats widget, and every fact we want comes after it
AUX = (
    '<div id="match-aux">\n'
    '            <div class="mi_stats_h">\n'
    '                <div class="mi_stats" data-matchId="375953"><div><svg><use xlink:href="#bars">'
    '</use></svg></div><div>توقع المباراة</div></div>\n'
    '            </div>\n'
    '            <span><svg><use xlink:href="#fb_field"></use></svg>استاد السويس (مصر)</span>\n'
    '        <span><svg><use xlink:href="#fb_calendar"></use></svg>10 ديسمبر 2026 17:00</span>\n'
    '        <span><svg><use xlink:href="#fb_whistle"></use></svg>أحمد الغندور</span>\n'
    '    </div>\n'
    '</div>\n'
)
PAGE = ('<html><body><div class="clubs-info"><h1><a href="/x">الدوري المصري - الأسبوع 10</a></h1></div>'
        + AUX + '</body></html>')
# the page carries both clubs in the two team blocks, spelled the way the source spells them
PAGE_T = PAGE.replace('</body>', '<div class="f"><h2><a>م. السـويس بتروجت</a></h2></div>'
                                '<div class="s"><h2><a>بيراميدز</a></h2></div></body>')


def write_page(fid, body):
    d = os.path.join(F.CACHE)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'm_%s.html' % fid), 'w', encoding='utf-8') as f:
        f.write(body)


class TheAuxBlockIsReadToItsOwnClosingDiv(unittest.TestCase):
    def test_the_old_rule_stopped_at_the_nested_stats_widget(self):
        # this is the defect, written down: the non-greedy capture ends before the first span
        old = re.search(r'<div id="match-aux">(.*?)</div>', AUX, re.S)
        self.assertIsNotNone(old)
        self.assertNotIn('fb_calendar', old.group(1))
        self.assertNotIn('استاد السويس', old.group(1))

    def test_the_block_carries_every_span_after_the_widget(self):
        block = F.aux_block(AUX)
        for icon in ('fb_field', 'fb_calendar', 'fb_whistle'):
            self.assertIn(icon, block)

    def test_a_page_with_no_aux_block_is_none(self):
        self.assertIsNone(F.aux_block('<html><body>nothing here</body></html>'))


class PageFactsReadsTheWholeBlock(unittest.TestCase):
    def test_the_datetime_the_venue_and_the_referee_are_read(self):
        write_page('375953', PAGE)
        facts = F.page_facts('375953')
        self.assertEqual((facts.get('aux') or {}).get('datetime'), '10 ديسمبر 2026 17:00')
        self.assertEqual(facts.get('venue_ar'), 'استاد السويس')
        self.assertEqual(facts.get('venue_country_ar'), 'مصر')
        self.assertEqual((facts.get('aux') or {}).get('referee'), 'أحمد الغندور')
        self.assertEqual(facts.get('competition_round_ar'), 'الدوري المصري - الأسبوع 10')

    def test_a_block_with_no_calendar_span_still_has_no_datetime(self):
        # the guard is unchanged: a page that states no time cannot be attached to a fixture
        write_page('375954', PAGE.replace('fb_calendar', 'fb_something_else'))
        facts = F.page_facts('375954')
        self.assertNotIn('datetime', facts.get('aux') or {})


class TheSpellingsWeHoldMatchTheSource(unittest.TestCase):
    def test_one_letter_apart_is_the_same_club(self):
        self.assertTrue(F.name_in_text('إيبسويتش', F.norm('الدوري الإنجليزي الممتاز - إبسويتش تاون - نيوكاسل')))
        self.assertTrue(F.name_in_text('السويس بتروجيت', F.norm('م. السـويس بتروجت - بيراميدز')))

    def test_the_abbreviation_is_dropped_and_carries_no_name(self):
        self.assertEqual(F.norm('م. السـويس بتروجت'), 'السويس بتروجت')

    def test_a_shared_name_alone_is_not_a_match(self):
        # القادسية exists in Egypt, Saudi Arabia, Kuwait and Morocco: the name alone never attaches a page
        page = F.norm('وداد تمارة - الفتح الرباطي - البطولة المغربية')
        self.assertFalse(F.name_in_text('القادسية السعودي', page))

    def test_an_absent_name_is_still_absent(self):
        self.assertFalse(F.name_in_text('بيراميدز', F.norm('الأهلي - الزمالك')))


class TheReaderSaysWhyItRefusedAPage(unittest.TestCase):
    """Owner 2026-12-09 (parent 13:59): a refusal used to be a bare None, so a fixture that read nothing could
    only say `no_candidate_page_verified`. The reason is what lets the row tell "no page for this match" from
    "a page exists for another match of one club"."""

    def test_the_right_page_is_returned_with_no_reason(self):
        write_page('700004', PAGE_T)
        facts, why = F.verify_page('700004', 'السويس بتروجيت', 'بيراميدز', '2026-12-10T17:00:00')
        self.assertIsNotNone(facts)
        self.assertIsNone(why)
        self.assertEqual(facts['page_kickoff_cairo'], '2026-12-10T17:00:00')

    def test_a_page_for_another_match_says_the_teams_are_absent(self):
        write_page('700001', PAGE_T)
        facts, why = F.verify_page('700001', 'الأهلي', 'الزمالك', '2026-12-10T17:00:00')
        self.assertIsNone(facts)
        self.assertEqual(why, 'teams_absent')

    def test_a_page_with_no_datetime_says_so(self):
        write_page('700002', PAGE_T.replace('fb_calendar', 'fb_other'))
        facts, why = F.verify_page('700002', 'السويس بتروجيت', 'بيراميدز', '2026-12-10T17:00:00')
        self.assertIsNone(facts)
        self.assertEqual(why, 'no_page_datetime')

    def test_a_page_for_another_meeting_says_how_far_the_kickoff_is(self):
        write_page('700003', PAGE_T)
        facts, why = F.verify_page('700003', 'السويس بتروجيت', 'بيراميدز', '2026-12-13T17:00:00')
        self.assertIsNone(facts)
        self.assertTrue(why.startswith('kickoff_differs'), why)
        self.assertIn('-4320min', why)  # the page's time is three days before the one we hold


if __name__ == '__main__':
    unittest.main()


class OneFoldRuleForTheFourShapes(unittest.TestCase):
    """The matcher folds four shapes in one function, and the value written stays the source's own.

    2026-12-12 22:10 (parent): measured on the 38 fixtures inside the week whose page exists and whose two names are
    in the slug but written differently - شتورم غراتس / جراتس, سييلي / سيلجي, نيقوسيا / أومونيا, ديسكالديز / إنتر
    كلوب ديسكالديز. Three of those four are one rule each: ه/ة, ي/ى, غ written as ج, and the club word in front of
    the name. A name the page spells with the city in front and ours without is an alternate name, not a fold, and
    نيقوسيا / أومونيا are two different names - both are left to a decision rather than folded into a match here.
    """

    def test_the_four_shapes_fold(self):
        self.assertEqual(F.match_fold('شتورم غراتس'), F.match_fold('شتورم جراتس'))
        self.assertEqual(F.match_fold('سييلي'), F.match_fold('سيلجي'))
        self.assertEqual(F.match_fold('ديسكالديز'), F.match_fold('إنتر كلوب ديسكالديز'))
        self.assertEqual(F.match_fold('نادي الأهلي'), F.match_fold('الأهلي'))

    def test_two_clubs_are_not_folded_into_one(self):
        self.assertFalse(F.name_in_text('الأهلي', 'الزمالك'))
        self.assertFalse(F.name_in_text('نيقوسيا', 'أومونيا'))
        self.assertFalse(F.name_in_text('شتورم غراتس', 'جراتس'),
                         'a city in front of a club is an alternate name, not one of the fold rules')
