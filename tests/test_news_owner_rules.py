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
