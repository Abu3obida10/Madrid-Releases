"""The owner's own words, turned into rules: no «شاهد» pointers, and no casualty story dressed as an injury.

Owner 2026-12-07 (parent): "لا شاهد ولا فيديو ولا الحوارات دي تكون موجوده في الاخبار". The شاهد rule runs on
the title. The injury veto exists because «إصابة» is the only sport-context word in a coal-mine explosion and
in a tent collapse in Gaza, and both reached the served file. Every negative case here is a real headline that
must survive.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402


class ShahedPointerTest(unittest.TestCase):
    """«شاهد» opening a line is a pointer at a clip, not a headline."""

    def test_the_three_real_ones_are_dropped(self):
        for title in (
            'شاهد.. نيمار يخطف الأنظار بمراوغة طريفة في مباراة خيرية',
            'شاهد.. مقاتل يقلّد احتفالية رونالدو وآخر يشيد به في "يو إف سي" بالرياض',
            'شاهد.. شباب بلوزداد الجزائري يخسر برباعية قاسية في الكونفدرالية الأفريقية',
        ):
            self.assertEqual(B.clip_reason(title), 'watch', title)

    def test_the_other_shapes_are_dropped(self):
        for title in ('شاهد | هدف رائع في الدوري الإسباني',
                      'شاهدوا هدف الأهلي الثاني في شباك الزمالك',
                      'شاهد الفيديو: مراوغة تشعل السوشيال ميديا',
                      'شاهد بالفيديو هدف قاتل في الدرجة الثانية'):
            self.assertEqual(B.clip_reason(title), 'watch', title)

    def test_the_eyewitness_is_a_person_not_a_video(self):
        self.assertIsNone(B.clip_reason('شاهد عيان يروي تفاصيل الحادث'))
        self.assertIsNone(B.clip_reason('شهود عيان: اللاعب غادر الملعب متأخرا'))

    def test_a_real_headline_survives(self):
        self.assertIsNone(B.clip_reason('رافينيا.. من دكة تشافي إلى مجد الـ100 هدف مع برشلونة'))


class InjuryVetoTest(unittest.TestCase):
    """An injury word alone is not sport context when the line names a non-sport event."""

    def test_the_coal_mine_is_not_sport(self):
        self.assertFalse(B.is_sport('تركيا.. إصابة 14 عاملا على الأقل في انفجار بمنجم للفحم', strict=True))

    def test_the_tent_collapse_is_not_sport(self):
        self.assertFalse(B.is_sport(
            'وفاة فلسطينية وإصابة آخرين جراء انهيار جدران على خيام نازحين بمدينة غزة', strict=True))

    def test_real_injury_stories_survive(self):
        for title in ('الإصابة تبعد توفيق محمد عن الأهلي لمدة 15 يومًا',
                      'بوتشيتينو يهاجم "البريمييرليغ" والسبب إصابة مدافع اليونايتد',
                      'تقرير: فولتيماده يتعرض لإصابة في الركبة',
                      'فالنسيا يعلن تفاصيل إصابة أليو ديانج بعد مواجهة ريال خاين'):
            self.assertTrue(B.is_sport(title, strict=True), title)

    def test_the_event_list_comes_from_a_file(self):
        self.assertTrue(B.NONSPORT_EVENTS, 'data/news_nonsport_events.json did not load')
        self.assertIn('انفجار', B.NONSPORT_EVENTS)
        path = os.path.join(B.ROOT, 'data', 'news_nonsport_events.json')
        self.assertTrue(os.path.exists(path))

    def test_a_line_with_real_context_is_untouched(self):
        self.assertTrue(B.is_sport('الأهلي يفوز على الزمالك في قمة الدوري', strict=True))


if __name__ == '__main__':
    unittest.main()


class ShahedSurvivesTheTeaserStripTest(unittest.TestCase):
    """headline() removes a leading «شاهد..» as decoration, so the check has to run on the raw line."""

    def test_a_shahed_post_does_not_publish_as_a_plain_headline(self):
        stats, clips = {}, {}
        out = B.build({'chan': [
            ('2026-12-07T17:50:00Z', 'شاهد.. نيمار يخطف الأنظار بمراوغة طريفة في مباراة خيرية')]},
            B.dt.datetime(2026, 12, 7, 18, 0, tzinfo=B.dt.timezone.utc), clips=clips, stats=stats)
        items = out[0] if isinstance(out, tuple) else out
        self.assertEqual(list(items), [])
        self.assertEqual(clips.get('chan'), 1)

    def test_a_normal_post_still_publishes(self):
        out = B.build({'chan': [
            ('2026-12-07T17:50:00Z', 'رافينيا يقود برشلونة للفوز على مانشستر سيتي في دوري الأبطال')]},
            B.dt.datetime(2026, 12, 7, 18, 0, tzinfo=B.dt.timezone.utc))
        items = out[0] if isinstance(out, tuple) else out
        self.assertEqual(len(items), 1)


class VideoTagStripTest(unittest.TestCase):
    """«(فيديو)» comes off the words; it never decides what enters the file."""

    def test_the_trailing_tag_comes_off(self):
        self.assertEqual(
            B.headline('رقم غير مسبوق ونتيجة غابت 75 عاما عن الدوري الإسباني (فيديو)'),
            'رقم غير مسبوق ونتيجة غابت 75 عاما عن الدوري الإسباني')

    def test_the_other_shapes_come_off(self):
        self.assertEqual(B.headline('هدف قاتل في الدرجة الثانية [فيديو]'), 'هدف قاتل في الدرجة الثانية')
        self.assertEqual(B.headline('مراوغة تشعل السوشيال ميديا (بالفيديو)'), 'مراوغة تشعل السوشيال ميديا')

    def test_a_title_that_is_only_the_tag_is_left_alone(self):
        self.assertEqual(B.strip_video_tag('(فيديو)'), '(فيديو)')

    def test_the_word_inside_a_line_is_not_touched(self):
        title = 'معسكر لمنح رخص تقنية الفيديو لـ25 حكما مصريا'
        self.assertEqual(B.strip_video_tag(title), title)


class NextMatchCardTest(unittest.TestCase):
    """A graphic announcing the next fixture is a listing. A preview story that mentions it is news."""

    def test_the_cards_are_listings(self):
        for title in ('المباراة القادمة',
                      'المباراة القادمة: 𝐍𝐄𝐗𝐓 𝐌𝐀𝐓𝐂𝐇 أرسنال ريال مدريد',
                      '#المباراة القادمة | #NEXT_MATCH',
                      'المباراه القادمه ريال مدريد ارسنال'):
            self.assertEqual(B.clip_reason(title), 'listing', title)

    def test_a_preview_story_survives(self):
        self.assertIsNone(B.clip_reason('ريال مدريد يستعد للمباراة القادمة أمام أرسنال بغيابات مؤثرة'))


class BroadcastMarkerOnTheRawLineTest(unittest.TestCase):
    """A card whose «جدول البث» sits on the second line is still the TV guide."""

    def test_the_card_from_owsr_is_a_listing(self):
        raw = ('‌ ‌ ‌ ‌ ‌ | دوري أبطال أوروبا | الجولة (6) | 8–9 ديسمبر | جدول البثS.K.Y | تفاصيل أكثر')
        self.assertEqual(B._raw_pointer_reason(raw), 'listing')

    def test_the_marker_on_a_later_line_counts(self):
        raw = 'دوري أبطال أوروبا الجولة (6)\nجدول البث والقنوات\nتفاصيل أكثر'
        self.assertEqual(B._raw_pointer_reason(raw), 'listing')

    def test_the_daily_guide_is_still_caught(self):
        self.assertEqual(B._raw_pointer_reason('جدول القنوات العربية والعالمية الناقلة لمباريات الاثنين'), 'listing')

    def test_a_real_multi_line_post_is_kept(self):
        raw = 'الأهلي يفوز على الزمالك في قمة الدوري\nسجل الهدف محمد شريف في الدقيقة 67'
        self.assertIsNone(B._raw_pointer_reason(raw))


class CarryCannotResurrectARawDroppedItemTest(unittest.TestCase):
    """The carry has only the cleaned title, so a raw-line drop has to be remembered for the rest of the run."""

    def test_the_card_does_not_come_back_through_the_carry(self):
        now = B.dt.datetime(2026, 12, 7, 18, 0, tzinfo=B.dt.timezone.utc)
        title = 'دوري أبطال أوروبا الجولة (6)'
        prev = [{'id': B.item_id(title), 'title_ar': title, 'published_at': '2026-12-07T17:31:50Z',
                 'source': 'OWSR_3', 'url': 'https://t.me/OWSR_3/1522'}]
        raw = '\u200c | دوري أبطال أوروبا\n| الجولة (6)\n| 8–9 ديسمبر\n| جدول البثS.K.Y\n| تفاصيل أكثر'
        out = B.build({'OWSR_3': [('2026-12-07T17:31:50Z', raw)]}, now, prev_items=prev)
        items = out[0] if isinstance(out, tuple) else out
        self.assertEqual([i for i in items if i['id'] == prev[0]['id']], [])


class RoundFixturesTest(unittest.TestCase):
    """A fixtures list is a listing; a results round-up is news, and the results word is the guard."""

    def test_the_fixtures_list_is_a_listing(self):
        for title in ('إليكم مُباريات الجولة ال 10 من بطولة الدوري المصري.',
                      'مباريات الجولة العاشرة تنطلق غدا'):
            self.assertEqual(B.clip_reason(title), 'listing', title)

    def test_the_round_up_survives(self):
        for title in ('نتائج مباريات الجولة العاشرة من الدوري المصري',
                      'ملخص مباريات الجولة العاشرة',
                      'أهداف مباريات الجولة العاشرة'):
            self.assertIsNone(B.clip_reason(title), title)


class StandingsCardTest(unittest.TestCase):
    """A table snapshot is not a story: it opens with ترتيب and says بعد الجولة."""

    def test_the_five_that_were_on_the_strip_are_listings(self):
        for title in ('جدول ترتيب الدوريات الخمسة الكبرى بعد نهاية الجولات الأسبوعية.',
                      'ترتيب الاسباني بعد الجولة: 15',
                      'جدول ترتيب الدوري الإسباني بعد نهاية الجولة الـ15',
                      'ترتيب الايطالي بعد الجولة: 14',
                      'ترتيب دورى المحترفين بعد نهاية الجولة الخامسة عشرة من المسابقة',
                      'ترتيب مباريات الجولة بعد نهاية الجولة العاشرة'):
            self.assertEqual(B.clip_reason(title), 'listing', title)

    def test_a_standing_that_is_a_story_survives(self):
        self.assertIsNone(B.clip_reason('ترتيب الأهلي في صدارة الدوري بعد الفوز على الزمالك'))


class TitleCapTest(unittest.TestCase):
    """The strip shows one line and does not ellipsize, so the cut has to happen here, and say so."""

    def test_a_long_line_is_cut_at_a_word_with_an_ellipsis(self):
        long = ('أحمد عبدالباسط: الاهلي هيغير الاستراتيجية بتاعته في التعاقد مع المحترفين، فكرة انك تجيب '
                'لعيب من اوروبا ويكون شبع وخلص وياخد فلوس كبيرة')
        out = B.cap_title(long)
        self.assertLessEqual(len(out), B.TITLE_MAX)
        self.assertTrue(out.endswith('...'))
        self.assertFalse(out.rstrip('...').endswith(' '))

    def test_a_short_line_is_untouched(self):
        self.assertEqual(B.cap_title('الأهلي يفوز على الزمالك'), 'الأهلي يفوز على الزمالك')


class EmptyBracketTest(unittest.TestCase):
    """Owner 2026-12-08 (parent): a bracket left empty by the Latin strip is a rendering bug, not a judgement call."""

    def test_the_three_lines_on_the_strip_lose_the_hole(self):
        for title, kept in (('حساب النادي عبرَ ال [ ]: ⏩ المباراة القادمة.', 'حساب النادي'),
                            ('نادي لايبزيغ يُهنئ يان ديوماندي بفوزه بجائزة أفضل لاعب شاب أفريقي للعام عبرَ ال [ ]', 'لايبزيغ'),
                            ('رودري [ ]: لاعب الوسط المحوري يجب أن يكون بمثابة مدرب داخل الملعب.', 'رودري')):
            out = B.drop_empty_brackets(title)
            self.assertNotIn('[', out)
            self.assertNotIn(']', out)
            self.assertIn(kept, out)
            self.assertNotIn('  ', out)

    def test_a_real_parenthesis_is_kept(self):
        self.assertEqual(B.drop_empty_brackets('ميسي (الأرجنتين) يصل إلى 800 هدف'),
                         'ميسي (الأرجنتين) يصل إلى 800 هدف')


class GlyphlessSeparatorTest(unittest.TestCase):
    """Owner 2026-12-08 (parent): the data should not carry a character the app's font may not have a glyph for."""

    def test_the_pipe_and_the_dash_become_a_comma(self):
        self.assertEqual(
            B.safe_separators('مباراة فريقي سوانزي سيتي و بولتون واندررز في بطولة الدوري الإنجليزي | الدرجة الأولى - الأسبوع 20'),
            'مباراة فريقي سوانزي سيتي و بولتون واندررز في بطولة الدوري الإنجليزي، الدرجة الأولى، الأسبوع 20')
        self.assertEqual(B.safe_separators('رسميََا - قائمة فريق الطائرة بالأهلي'), 'رسميََا، قائمة فريق الطائرة بالأهلي')
        self.assertEqual(B.safe_separators('مسعود أوزيل ||: أتمنى لكريستيانو كل التوفيق'), 'مسعود أوزيل: أتمنى لكريستيانو كل التوفيق')

    def test_numbers_are_not_touched(self):
        self.assertEqual(B.safe_separators('فوز ريال مدريد 2-1 على برشلونة'), 'فوز ريال مدريد 2-1 على برشلونة')
        self.assertEqual(B.safe_separators('نتائج قرعة الدور الثالث موسم 2026/27'), 'نتائج قرعة الدور الثالث موسم 2026/27')

    def test_a_slash_between_words_becomes_a_comma(self):
        self.assertEqual(B.safe_separators('مباشر/هذا هو الزلزولي'), 'مباشر، هذا هو الزلزولي')


class RankingTest(unittest.TestCase):
    """Owner 2026-12-08 (parent): a per-source cap in the head, corroboration first, and a ceiling on quote lines."""

    def _items(self, spec):
        out = []
        for n, (src, hhmm, title) in enumerate(spec):
            out.append({'id': 'i%d' % n, 'source': src, 'title_ar': title,
                        'published_at': '2026-12-07T%s:00Z' % hhmm, 'url': 'u'})
        return out

    def test_one_desk_cannot_own_the_head(self):
        spec = [('chatty', '22:%02d' % (59 - n), 'خبر رقم %d عن مباراة الأهلي' % n) for n in range(6)]
        spec += [('other%d' % n, '22:%02d' % (40 - n), 'خبر من مكتب آخر رقم %d' % n) for n in range(14)]
        ranked, _ = B.rank_items(self._items(spec))
        head = ranked[:B.HEAD]
        self.assertLessEqual(sum(1 for it in head if it['source'] == 'chatty'), B.PER_SOURCE_HEAD)

    def test_a_corroborated_story_outranks_a_single_desk_item_of_the_same_hour(self):
        items = self._items([('one', '22:50', 'خبر من مكتب واحد عن مباراة'),
                             ('two', '22:10', 'خبر عليه شاهد من مكتبين')])
        items[1]['corroborated_by'] = ['two', 'three']
        ranked, _ = B.rank_items(items)
        self.assertEqual(ranked[0]['source'], 'two')

    def test_a_quote_line_is_never_in_the_first_five(self):
        spec = [('a', '22:%02d' % (59 - n), 'أحمد عبدالباسط: كلام رقم %d' % n) for n in range(6)]
        spec += [('b%d' % n, '22:%02d' % (30 - n), 'نتيجة مباراة رقم %d' % n) for n in range(6)]
        ranked, _ = B.rank_items(self._items(spec))
        for it in ranked[:B.QUOTE_FREE_HEAD]:
            self.assertFalse(B.is_quote_lead(it['title_ar']), it['title_ar'])

    def test_quote_lines_are_capped_on_the_file(self):
        spec = [('a', '22:%02d' % (59 - n), 'أحمد عبدالباسط: كلام رقم %d' % n) for n in range(30)]
        spec += [('b%d' % n, '21:%02d' % (59 - n), 'نتيجة مباراة رقم %d' % n) for n in range(30)]
        ranked, dropped = B.rank_items(self._items(spec))
        quotes = sum(1 for it in ranked if B.is_quote_lead(it['title_ar']))
        self.assertLessEqual(quotes, int((len(ranked) + dropped) * B.QUOTE_CAP))
        self.assertGreater(dropped, 0)


class CardMarkerTest(unittest.TestCase):
    """Owner 2026-12-08 (parent): two more costumes, as markers, plus a ranking lock behind them."""

    def test_a_fixture_card_is_a_listing(self):
        self.assertEqual(B.clip_reason('مباراة فريقي سوانزي سيتي و بولتون واندررز في بطولة الدوري الإنجليزي، الدرجة الأولى، الأسبوع 20'), 'listing')
        self.assertEqual(B.clip_reason('مباراة فريقي الأهلي والزمالك في الجولة العاشرة'), 'listing')

    def test_a_match_between_two_teams_without_a_round_is_still_news(self):
        self.assertIsNone(B.clip_reason('مباراة فريقي الأهلي والزمالك تنتهي بفوز الأحمر بثلاثية'))

    def test_the_channel_card_boilerplate_is_a_listing(self):
        self.assertEqual(B.clip_reason('حساب النادي عبرَ: ⏩ المباراة القادمة.'), 'listing')

    def test_a_listing_never_takes_a_head_slot(self):
        spec = [('a', '22:%02d' % (59 - n), 'خبر رقم %d عن مباراة الأهلي' % n) for n in range(6)]
        spec += [('b%d' % n, '22:%02d' % (30 - n), 'نتيجة مباراة رقم %d' % n) for n in range(6)]
        items = []
        for n, (src, hhmm, title) in enumerate(spec):
            items.append({'id': 'i%d' % n, 'source': src, 'title_ar': title,
                          'published_at': '2026-12-07T%s:00Z' % hhmm, 'url': 'u'})
        items[0]['title_ar'] = 'مباراة فريقي سوانزي سيتي و بولتون واندررز، الأسبوع 20'
        items[0]['corroborated_by'] = ['a', 'b1', 'b2']
        ranked, _ = B.rank_items(items)
        self.assertNotEqual(ranked[0]['id'], 'i0')


class GlyphSweepTest(unittest.TestCase):
    """Owner 2026-12-08 (parent): the data should not carry a character the app's font may not have a glyph for."""

    def test_a_decorative_rule_becomes_a_comma(self):
        self.assertEqual(B.safe_separators('غلاف صحيفة ━━━ لاعب أرسنال يستعرض صيفه'), 'غلاف صحيفة، لاعب أرسنال يستعرض صيفه')

    def test_stray_symbols_and_zero_width_go(self):
        self.assertEqual(B.safe_separators('خبر * مهم\u200b عن المباراة'), 'خبر مهم عن المباراة')
        self.assertEqual(B.safe_separators('نتيجة ⋫ المباراة'), 'نتيجة المباراة')

    def test_a_stray_definite_article_goes_with_the_word_it_hung_on(self):
        self.assertEqual(B.safe_separators('غلاف صحيفة، ال لاعب أرسنال'), 'غلاف صحيفة، لاعب أرسنال')


class CoverAndBulletinTest(unittest.TestCase):
    """Owner 2026-12-08 (parent): covers and bulletin indices are cards, and they come in costumes."""

    def test_a_newspaper_cover_is_a_listing(self):
        self.assertEqual(B.clip_reason('غلاف صحيفة لاعب أرسنال يستعرض صيفه الحافل بلقبين'), 'listing')
        self.assertEqual(B.clip_reason('غلاف صحيفة ريال مدريد اليوم'), 'listing')

    def test_a_bulletin_index_is_a_listing(self):
        self.assertEqual(B.clip_reason('نشرة الرياضة (3) الاثنين 07-12-2026'), 'listing')
        self.assertEqual(B.clip_reason('نشرة أخبار 7/12/2026'), 'listing')

    def test_a_bulletin_with_a_story_in_it_survives(self):
        self.assertIsNone(B.clip_reason('نشرة الرياضة: ريال مدريد يتعاقد مع ظهير جديد'))


class QueueThreeTest(unittest.TestCase):
    """The three entries the queue was holding: long quote leads, a nameless fixture line, a desk's own index."""

    def test_a_long_lead_that_names_a_role_is_a_quote(self):
        self.assertTrue(B.is_quote_lead('عصام عبد الفتاح، رئيس لجنة الحكام: محاول إعداد محمود وفا نفسيًا'))
        self.assertTrue(B.is_quote_lead('مدرب العين قبل مواجهة الهلال: نفتقد سفيان رحيمي'))

    def test_a_long_lead_that_is_already_two_headlines_is_news(self):
        self.assertFalse(B.is_quote_lead('مدرب الأهلي السابق.. تقارير: سواريش مرشح لتدريب فيتوريا جيماريش'))

    def test_a_fixture_line_that_names_no_round(self):
        self.assertEqual(B.clip_reason('اليوم يلعب برشلونة دوري أبطال أوروبا، مرحلة الدوري 6، مانشستر سيتي'), 'listing')

    def test_a_desks_own_index_is_a_listing(self):
        self.assertEqual(B.clip_reason('ملف يلا كورة.. أزمات الزمالك المالية.. تحركات الأهلي الشتوية.. وعرض المريخ'), 'listing')

    def test_a_single_story_called_a_file_survives(self):
        self.assertIsNone(B.clip_reason('ملف الأهلي: كيف يستعد لمواجهة الزمالك'))


class StandingsBeforeTheRoundTest(unittest.TestCase):
    """A standings card is a card whichever way the round is named."""

    def test_before_the_round_is_a_listing_too(self):
        self.assertEqual(B.clip_reason('ترتيب الدوري المصري قبل الجولة العاشرة.. بيراميدز على القمة والزمالك'), 'listing')
        self.assertEqual(B.clip_reason('جدول ترتيب الدوري الإسباني قبل نهاية الجولة'), 'listing')
