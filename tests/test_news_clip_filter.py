"""The clip filter: a line whose only work is to point at a video or a stream is not a headline.

Owner 2026-12-07 (parent): the owner refused the served file - goal alerts, "شاهدها أونلاين" pieces and
"بث مباشر" pointers. Every case below is a title that was actually on the served file at 18:50Z, or the
same shape with the names changed, and every negative case is a real headline that must survive the filter.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402

NOW = B.dt.datetime(2026, 12, 7, 18, 0, tzinfo=B.dt.timezone.utc)


def posts(*rows):
    return {'chan': list(rows)}


class ClipReasonTests(unittest.TestCase):
    def test_goal_alert_with_score_in_brackets(self):
        for title in ('هدف أول ل السد ضد القوة الجوية. [1-0]',
                      'هدف ثالث ل الوصل ضد الإتحاد. [3-1]',
                      'هدف أول الوصل في مرمى الاتحاد. [1-0] أدريلسون سيلفا. نيكولاس خيمينيز.'):
            self.assertEqual(B.clip_reason(title), 'score', title)

    def test_bracket_score_pair_without_a_dash(self):
        self.assertEqual(B.clip_reason('الوصل [2] [0] الاتحاد مهدي طارمي سياكا سيديبي'), 'score')

    def test_goal_posted_as_a_clip(self):
        for title in ('هدف السد الثاني بالكامل.', 'هدف الوصل الأول بالكامل.', 'إعادة الهدف.', 'الإعادة.'):
            self.assertEqual(B.clip_reason(title), 'clip', title)

    def test_goal_ordinal_with_no_bracket(self):
        for title in ('هدف أول ل الشمال ضد القادسية', 'هدف ثاني الشمال في مرمى القادسية'):
            self.assertEqual(B.clip_reason(title), 'goal', title)

    def test_match_phase_markers(self):
        for title in ('بداية المُباراتين [دوري أبطال آسيا للنخبة - الجولة السادسة]: [ ] الهلال العين [ ]',
                      'نهاية المُباراة [دوري أبطال آسيا للنخبة - الجولة السادسة]: [ ] الوصل 4-2 الاتحاد [ ]',
                      'بداية الشوط الثاني [دوري أبطال آسيا للنخبة - الجولة السادسة]: [ ] الوصل 2-0 الاتحاد [ ]'):
            self.assertEqual(B.clip_reason(title), 'phase', title)

    def test_stream_and_watch_guides(self):
        for title in ('بث مباشر مباراة الاتحاد والوصل',
                      'بث مباشر للمباراة الهلال × العين',
                      'روابط اليوم بث',
                      'ما القنوات الناقلة لمباراة الغرافة والنصر في دوري أبطال آسيا للنخبة 2026-2027؟',
                      'موعد مباراة الزمالك والمصري في الدوري.. القناة الناقلة والمعلق',
                      'مباشر مباراة الهلال والعين اليوم في بطولة دوري أبطال آسيا للنخبة',
                      'موعد مباراة الزمالك والمصري فى الدوري الممتاز والقنوات الناقلة'):
            self.assertEqual(B.clip_reason(title), 'watch', title)

    def test_lineup_card_that_names_no_player(self):
        for title in ('تشكيلة الفريقين الرسمية [السد × القوة الجوية]',
                      'تشكيلة الفريقين ​ السد القوة الجوية',
                      '\u200b تشكيلة الفريقين ​ الوصل الاتحاد'):
            self.assertEqual(B.clip_reason(title), 'lineup', title)

    def test_fixture_card(self):
        for title in ('الدوري الإنجليزي – الجولة 14 توتنهام هوتسبير 𝐕 أرسنال',
                      'الدوري الاسباني – الجولة 15 سيلتافيغو 1 ⃣ 4 ⃣ برشلونة',
                      'دوري أبطال أوروبا – الجولة السادسة'):
            self.assertEqual(B.clip_reason(title), 'fixture', title)


class ClipKeepsRealNewsTests(unittest.TestCase):
    def test_a_goal_inside_a_sentence_is_news(self):
        for title in ('هدف بنزيما يمنح ريال مدريد الفوز على إشبيلية',
                      'هدف قاتل في الدقيقة 94 يهدي الأهلي صدارة الدوري',
                      'أهداف مباراة ريال مدريد وأرسنال تلخص ليلة استثنائية'):
            self.assertIsNone(B.clip_reason(title), title)

    def test_an_official_lineup_with_names_is_news(self):
        for title in ('تشكيلة الأهلي الرسمية لمواجهة الزمالك في قمة الدوري',
                      'تشكيلة إسبانيا الرسمية لمواجهة الأرجنتين في ربع نهائي كأس العالم تحت 17'):
            self.assertIsNone(B.clip_reason(title), title)

    def test_ordinary_headlines_survive(self):
        for title in ('ريال مدريد يفوز على إشبيلية بثلاثية في الليغا',
                      'الاتحاد يعلن تجديد عقد لاعب الوسط لمدة ثلاثة مواسم',
                      'إصابة مبابي تبعده عن مواجهة أرسنال يوم الأربعاء',
                      'دوري أبطال أوروبا: الجولة السادسة تشهد مواجهات نارية بين الكبار'):
            self.assertIsNone(B.clip_reason(title), title)


class OffTopicTests(unittest.TestCase):
    """The Egyptian desks publish the whole paper: a sport word is not enough to make a court story sport."""

    def test_a_court_story_is_not_sport(self):
        for title in ('«خرج بالبضاعة ولم يعد بثمنها».. غدا الحكم على مندوب مبيعات متهم باختلاس أموال',
                      'غدا.. استئناف «الأزرق» على حكم المؤبد في قضية «هيروين الشرابية»'):
            self.assertFalse(B.is_sport(title), title)

    def test_a_match_report_is_sport(self):
        for title in ('القادسية السعودي يهزم الشمال القطري في دوري أبطال آسيا للنخبة',
                      'حكم المباراة يلغي هدف الأهلي بداعي التسلل'):
            self.assertTrue(B.is_sport(title), title)


class BuildDropsClipsTests(unittest.TestCase):
    def test_clip_posts_never_enter_the_file(self):
        items, _ = B.build(posts(
            ('2026-12-07T17:58:00Z', 'هدف أول ل السد ضد القوة الجوية. [1-0]'),
            ('2026-12-07T17:57:00Z', 'بث مباشر مباراة الاتحاد والوصل'),
            ('2026-12-07T17:56:00Z', 'ريال مدريد يفوز على إشبيلية بثلاثية في الليغا')), NOW)
        self.assertEqual([i['title_ar'] for i in items],
                         ['ريال مدريد يفوز على إشبيلية بثلاثية في الليغا'])

    def test_the_drop_is_counted_per_source(self):
        clips = {}
        items, _ = B.build(posts(
            ('2026-12-07T17:58:00Z', 'هدف أول ل السد ضد القوة الجوية. [1-0]'),
            ('2026-12-07T17:56:00Z', 'ريال مدريد يفوز على إشبيلية بثلاثية في الليغا')), NOW, clips=clips)
        self.assertEqual(len(items), 1)
        self.assertEqual(clips, {'chan': 1})

    def test_a_clip_already_on_the_file_is_not_carried_forward(self):
        # the file already published carries a goal alert from a source that has since been dropped: without
        # the filter on the carry path it would sit on the screen for the whole six-hour window
        prev = [{'id': 'a' * 12, 'title_ar': 'هدف السد الثاني بالكامل.', 'published_at': '2026-12-07T17:40:00Z',
                 'source': 'Offsideahdaff', 'url': None},
                {'id': 'b' * 12, 'title_ar': 'ريال مدريد يستعد لمواجهة أرسنال في دوري الأبطال',
                 'published_at': '2026-12-07T17:30:00Z', 'source': 'chan', 'url': None}]
        clips = {}
        items, _ = B.build({}, NOW, prev_items=prev, clips=clips)
        self.assertEqual([i['title_ar'] for i in items], ['ريال مدريد يستعد لمواجهة أرسنال في دوري الأبطال'])
        self.assertEqual(clips, {'Offsideahdaff': 1})

    def test_a_feed_title_is_filtered_too(self):
        feeds = [{'name': 'youm7_sport', 'publish': True, 'rows': [
            ('2026-12-07T17:58:00Z', 'موعد مباراة الزمالك والمصري فى الدوري الممتاز والقنوات الناقلة', None),
            ('2026-12-07T17:57:00Z', 'الأهلي يهزم الزمالك في قمة الدوري المصري', None)]}]
        clips = {}
        items, _ = B.build({}, NOW, feeds=feeds, clips=clips)
        self.assertEqual([i['title_ar'] for i in items], ['الأهلي يهزم الزمالك في قمة الدوري المصري'])
        self.assertEqual(clips, {'youm7_sport': 1})


class SourceListTests(unittest.TestCase):
    def test_the_channels_stay_and_are_not_judged_by_their_source(self):
        # Owner 2026-12-07 (parent): "شيل اي حاجه فيها فيديو" is a rule about posts, not channels. The
        # goal-alert channel is still read; its text posts still enter and its video posts do not.
        self.assertIn('Offsideahdaff', B.CHANNELS)
        self.assertGreaterEqual(len(B.CHANNELS), 12)

    def test_the_three_egyptian_desks_are_in_the_feed_list(self):
        names = [f['name'] for f in B.FEEDS]
        for name in ('almasryalyoum', 'shorouknews', 'elwatannews'):
            self.assertIn(name, names)

    def test_every_egyptian_desk_is_read_for_sport_only(self):
        for f in B.FEEDS:
            if f['name'] in ('almasryalyoum', 'shorouknews', 'elwatannews'):
                self.assertTrue(f.get('filter_sport'), f['name'])

    def test_no_latin_desk_publishes(self):
        for f in B.FEEDS:
            if f.get('lang') != 'ar':
                self.assertFalse(f.get('publish', True), f['name'])


class VideoPostTests(unittest.TestCase):
    """The owner's own test: a post that carries a video is not a headline, whatever its words say."""

    def test_the_preview_markup_names_a_video(self):
        clip = ('<div class="tgme_widget_message_wrap"><div class="tgme_widget_message_video_player">'
                '<video src="x.mp4"></video></div></div>')
        text = '<div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text">خبر</div></div>'
        self.assertTrue(B.post_has_video(clip))
        self.assertFalse(B.post_has_video(text))

    def test_a_video_post_is_dropped_even_with_a_clean_title(self):
        clips, videos = {}, {}
        items, _ = B.build({'chan': [
            ('2026-12-07T17:58:00Z', 'ريال مدريد يفوز على إشبيلية بثلاثية في الليغا', 'chan/1', True),
            ('2026-12-07T17:57:00Z', 'الاتحاد يعلن تجديد عقد لاعب الوسط', 'chan/2', False)]},
            NOW, clips=clips, videos=videos)
        self.assertEqual([i['title_ar'] for i in items], ['الاتحاد يعلن تجديد عقد لاعب الوسط'])
        self.assertEqual(videos, {'chan': 1})
        self.assertEqual(clips, {})

    def test_a_feed_item_with_a_video_enclosure_is_dropped(self):
        xml = ('<?xml version="1.0"?><rss><channel>'
               '<item><title>ملخص مباراة ريال مدريد وأرسنال</title><link>u1</link>'
               '<pubDate>Mon, 07 Dec 2026 17:58:00 GMT</pubDate>'
               '<enclosure url="v.mp4" type="video/mp4" length="1"/></item>'
               '<item><title>ريال مدريد يستعد لمواجهة أرسنال</title><link>u2</link>'
               '<pubDate>Mon, 07 Dec 2026 17:57:00 GMT</pubDate></item>'
               '</channel></rss>')
        rows = B.parse_feed(xml, {'name': 'x'})
        self.assertEqual([(r[1], r[3]) for r in rows],
                         [('ملخص مباراة ريال مدريد وأرسنال', True), ('ريال مدريد يستعد لمواجهة أرسنال', False)])
        videos = {}
        items, _ = B.build({}, NOW, feeds=[{'name': 'x', 'publish': True, 'rows': rows}], videos=videos)
        self.assertEqual([i['title_ar'] for i in items], ['ريال مدريد يستعد لمواجهة أرسنال'])
        self.assertEqual(videos, {'x': 1})

    def test_a_photo_is_not_a_video(self):
        photo = ('<div class="tgme_widget_message_wrap">'
                 '<a class="tgme_widget_message_photo_wrap" href="p.jpg"></a></div>')
        self.assertFalse(B.post_has_video(photo))


class CarriedVideoTests(unittest.TestCase):
    """A post already on the file has no verdict of its own; the cache answers, and nothing is guessed."""

    def test_a_carried_post_known_to_be_video_is_dropped(self):
        prev = [{'id': 'a' * 12, 'title_ar': 'هكذا قاموا العاملين في نادي السيتي تفتيش الملعب',
                 'published_at': '2026-12-07T17:40:00Z', 'source': 'sport_news_6',
                 'url': 'https://t.me/sport_news_6/551275'}]
        kept, dropped = B.drop_carried_videos(prev, {'sport_news_6/551275': True})
        self.assertEqual(kept, [])
        self.assertEqual(dropped, {'sport_news_6': 1})

    def test_a_post_that_cannot_be_read_is_kept(self):
        prev = [{'id': 'b' * 12, 'title_ar': 'الاتحاد يعلن تجديد عقد لاعب الوسط',
                 'published_at': '2026-12-07T17:40:00Z', 'source': 'chan',
                 'url': 'https://t.me/chan/10'}]
        original = B.fetch_post_video
        B.fetch_post_video = lambda path: None
        try:
            kept, dropped = B.drop_carried_videos(prev, {})
        finally:
            B.fetch_post_video = original
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, {})

    def test_a_cached_verdict_is_not_opened_again(self):
        prev = [{'id': 'c' * 12, 'title_ar': 'الاتحاد يعلن تجديد عقد لاعب الوسط',
                 'published_at': '2026-12-07T17:40:00Z', 'source': 'chan',
                 'url': 'https://t.me/chan/11'}]
        calls = []
        original = B.fetch_post_video
        B.fetch_post_video = lambda path: calls.append(path) or False
        try:
            kept, dropped = B.drop_carried_videos(prev, {'chan/11': False})
        finally:
            B.fetch_post_video = original
        self.assertEqual(len(kept), 1)
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
