import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402


def _reads_path():
    """A file of the test's own for the kept read.

    2026-12-10: with no path, graphic_lineup keeps the read in pipeline/graphic_reads.json - the published file -
    which is how a `chan/1` row with an example.invalid picture reached main. The read is still written and still
    asserted; it is written where a test may write.
    """
    return os.path.join(tempfile.mkdtemp(), 'reads.json')


NOW = B.dt.datetime(2026, 12, 6, 21, 30, tzinfo=B.dt.timezone.utc)


def posts(*rows):
    return {'chan': list(rows)}


def distinct_rows(count, minutes_from=30, step=1):
    """Rows that survive both the id and the story dedupe, for a test that needs a full window.

    A window is judged before the story dedupe runs, but a test that also looks at the served file needs lines that
    reach it: thirty headlines from one template are one story to `dedupe_stories` and one id to `item_id`, so the
    words differ here and a digit differs with them - a disagreeing number is a different story by the dedupe's
    own rule.
    """
    subjects = ('الأهلي', 'الزمالك', 'بيراميدز', 'الإسماعيلي', 'المصري', 'سموحة', 'الجونة', 'إنبي', 'الاتحاد',
                'المقاولون')
    actions = ('يتعاقد مع مدرب جديد', 'يفوز على ضيفه بهدفين', 'يستعد لمواجهة قوية', 'يعلن إصابة لاعبه',
               'يبيع نجمه للمنافس')
    out = []
    for i in range(count):
        when = (NOW - B.dt.timedelta(minutes=minutes_from + i * step)).strftime('%Y-%m-%dT%H:%M:%SZ')
        out.append((when, 'مباراة %s %s في الدوري المصري %d' % (subjects[i % 10], actions[i // 10], i)))
    return out

# A desk that refuses us, as a fixture. 2026-12-10: alaraby_sport left FEEDS for DESKS_REMOVED, so the
# refused_known machinery needs an entry that is not a member of the declared list to keep being tested.
REFUSED_ENTRY = {'name': 'refused_desk', 'name_ar': 'الشروق - رياضة',
                 'url': 'https://www.shorouknews.com/rss/sport', 'lang': 'ar',
                 'publish': False, 'fetch': False, 'off_reason': 'source_refuses_access',
                 'decided': '2026-12-08',
                 'reason': 'المصدر رافض الوصول: 403 Access Denied (Akamai) على /rss/sport'}


class TickerTests(unittest.TestCase):
    def test_old_posts_are_dropped(self):
        items, _ = B.build(posts(
            ('2026-12-04T10:00:00Z', 'مباراة الأهلي والزمالك في الدوري المصري'),
            ('2026-12-06T20:00:00Z', 'مباراة ريال مدريد وبرشلونة في الليغا')), NOW)
        self.assertEqual([i['title_ar'] for i in items],
                         ['مباراة ريال مدريد وبرشلونة في الليغا'])

    def test_non_sport_posts_are_dropped(self):
        items, _ = B.build(posts(
            ('2026-12-06T20:00:00Z', 'افتتاح معرض الكتاب في القاهرة'),
            ('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري')), NOW)
        self.assertEqual(len(items), 1)
        self.assertIn('الدوري', items[0]['title_ar'])

    def test_every_dropped_telegram_post_reports_its_reason(self):
        # The feed loop counted what it dropped and this one did not - measured
        # 2026-12-09 01:57Z, 192 posts a build left the file in silence against 382 read.
        stats = {}
        B.build({'chan': [
            ('2026-12-01T20:00:00Z', 'مباراة ريال مدريد وبرشلونة في الليغا', 'p-old'),
            ('2026-12-06T20:00:00Z', 'افتتاح معرض الكتاب في القاهرة اليوم', 'p-nonsport'),
            ('2026-12-06T20:00:00Z', 'د90+6 | هدف سادس في المباراة', 'p-alert'),
            ('2026-12-06T20:00:00Z', 'مباراة الأهلي والزمالك في الدوري…', 'p-cut'),
            ('2026-12-06T20:00:00Z', 'الأهلي يلعب', 'p-short'),
            ('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري', 'p-1'),
            ('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري', 'p-2'),
            ('2026-12-06T20:30:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري بنتيجة كبيرة', 'p-dup'),
        ]}, NOW, stats=stats)
        reasons = stats['reasons']
        self.assertEqual(reasons.get('outside_window'), 1)
        self.assertEqual(reasons.get('not_sport'), 1)
        self.assertEqual(reasons.get('goal_alert'), 1)
        self.assertEqual(reasons.get('cut_line'), 1)
        self.assertEqual(reasons.get('short_title'), 1)
        self.assertEqual(reasons.get('seen_title'), 1)
        self.assertEqual(reasons.get('dup_key'), 1)
        self.assertEqual(stats['reasons_by_source']['chan'], reasons)

    def test_a_post_with_an_unreadable_date_is_counted_at_the_parser(self):
        # the post dies in parse_channel, before any loop filter sees it, so this is the only place the count
        # can come from. Two posts: one readable, one with a date the parser cannot take.
        page = ('<div class="tgme_widget_message_wrap"><time datetime="2026-12-09T00:30:00+00:00"></time>'
                '<div class="tgme_widget_message_text">الأهلي يتعادل مع بيراميدز في الدوري</div>'
                '<a data-post="ch/1"></a></div>'
                '<div class="tgme_widget_message_wrap"><time datetime="31/12/2026 8 م"></time>'
                '<div class="tgme_widget_message_text">الزمالك يضم صفقة جديدة</div>'
                '<a data-post="ch/2"></a></div>')
        diag = {}
        rows = B.parse_channel(page, diag)
        self.assertEqual(len(rows), 1)
        self.assertEqual(diag.get('undated'), 1)

    def test_a_row_with_an_unreadable_date_is_counted_not_silent(self):
        # a date we cannot read used to be a `continue` with no record, so a desk that changed its format
        # would look exactly like a quiet hour. Counted in both loops.
        stats = {}
        B.build({'chan': [('not-a-date', 'مباراة الأهلي وبيراميدز في الدوري المصري', 'p-bad')]},
                NOW, stats=stats,
                feeds=[{'name': 'youm7_sport', 'publish': True,
                        'rows': [('31/12/2026 8 م', 'الأهلى يفتقد جهود توفيق محمد 15 يوماً', 'u-bad')]}])
        self.assertEqual(stats['reasons'].get('unparseable_date'), 2)
        self.assertEqual(stats['reasons_by_source']['chan'], {'unparseable_date': 1})
        self.assertEqual(stats['reasons_by_source']['youm7_sport'], {'unparseable_date': 1})

    def test_a_desk_that_answers_but_has_stopped_moves_to_its_alternate(self):
        # the desk's own address answers 200 with rows, all older than the screen window; the declared
        # alternate carries a row from ten minutes ago. No one opens a file: the run moves on its own.
        src = {'name': 'desk', 'url': 'https://primary.example/rss', 'alternates': [
            {'url': 'https://alt.example/rss'}]}
        calls = []

        def fake_fetch(s, now):
            calls.append(s['url'])
            if s['url'] == 'https://primary.example/rss':
                return ('<rss><channel><item><title>خبر قديم عن الأهلي</title>'
                        '<link>https://primary.example/1</link>'
                        '<pubDate>Fri, 04 Dec 2026 15:00:00 GMT</pubDate></item></channel></rss>', False)
            return ('<rss><channel><item><title>الأهلي يفوز على الزمالك في الدوري</title>'
                    '<link>https://alt.example/1</link>'
                    '<pubDate>Sun, 06 Dec 2026 23:50:00 GMT</pubDate></item></channel></rss>', False)

        orig = B.fetch_feed
        B.fetch_feed = fake_fetch
        try:
            rows = B.parse_feed(fake_fetch(src, NOW)[0], src, {})
            self.assertTrue(B.feed_content_is_stale(rows, NOW))
            rows2, served, tries = B.try_alternates(src, rows, NOW)
        finally:
            B.fetch_feed = orig
        self.assertEqual(served, 'https://alt.example/rss')
        self.assertEqual(rows2[0][2], 'https://alt.example/1')
        self.assertEqual(tries[0]['rows'], 1)
        self.assertEqual(calls, ['https://primary.example/rss', 'https://alt.example/rss'])

    def test_a_desk_that_is_moving_is_not_moved_to_its_alternate(self):
        src = {'name': 'desk', 'url': 'https://primary.example/rss',
               'alternates': [{'url': 'https://alt.example/rss'}]}
        calls = []

        def fake_fetch(s, now):
            calls.append(s['url'])
            raise AssertionError('the alternate must not be read while the desk is alive')

        fresh = [('2026-12-06T23:55:00Z', 'الأهلي يفوز على الزمالك في الدوري', 'https://primary.example/1')]
        self.assertFalse(B.feed_content_is_stale(fresh, NOW))
        orig = B.fetch_feed
        B.fetch_feed = fake_fetch
        try:
            rows, served, tries = B.try_alternates(src, fresh, NOW)
        finally:
            B.fetch_feed = orig
        self.assertEqual(calls, [])
        self.assertIsNone(served)
        self.assertEqual(rows, fresh)

    def test_duplicate_headline_is_one_item(self):
        items, _ = B.build(posts(
            ('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري'),
            ('2026-12-06T20:30:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري')), NOW)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['published_at'], '2026-12-06T20:00:00Z')

    def test_newest_first_and_short(self):
        items, _ = B.build(posts(
            ('2026-12-06T22:30:00Z', 'مباراة قديمة ' + 'طويل ' * 60),
            ('2026-12-06T21:00:00Z', 'مباراة حديثة ' + 'طويل ' * 60)), NOW)
        self.assertEqual(len(items), 2)
        self.assertGreater(items[0]['published_at'], items[1]['published_at'])
        for it in items:
            # The strip shows one line and does not ellipsize, so a long post is cut here at a
            # word boundary and ends in an ellipsis - the ellipsis is the signal that it was cut, not a defect.
            self.assertLessEqual(len(it['title_ar']), B.TITLE_MAX)
            self.assertTrue(it['title_ar'].endswith('...'))
            self.assertGreater(len(it['title_ar']), 100)
            self.assertTrue(it['id'])

    def test_nothing_older_than_the_display_window_is_served(self):
        """max_age_minutes is two hours, and the file enforces it, not only states it.

        The build still reads 24 hours so the log and the queue keep the whole day; what is served stops at two.
        A thin hour serves fewer lines rather than an older one: the window is what bounds the file, and nothing
        widens it.
        """
        stats = {}
        items, _ = B.build(posts(
            ('2026-12-06T13:00:00Z', 'مباراة ريال مدريد وإشبيلية في الليغا مساء اليوم'),
            ('2026-12-06T22:30:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري مساء اليوم')), NOW, stats=stats)
        win = stats['window']['minutes']
        # 2026-12-10 (later the same day): a thin strip that reads as broken is worse than an older line, so when
        # even the widest ladder tier holds fewer lines than the gate's floor the window opens to six hours and an
        # older line on it says how old it is. Six hours is the cap: the ten-hour line here is outside it and is
        # not served at all, which is the difference between a full strip and an archive.
        self.assertEqual(win, B.DISPLAY_WINDOW_EMPTY)
        self.assertEqual(B.DISPLAY_WINDOW_EMPTY, 360)
        self.assertEqual(B.doc_window(stats), win)
        for it in items:
            self.assertLessEqual(B.age_minutes(it['published_at'], NOW), win)
        self.assertIn('الأهلي', ' '.join(i['title_ar'] for i in items))
        self.assertFalse([i for i in items if 'إشبيلية' in i['title_ar']],
                         'a line past the six-hour cap is not served, however empty the strip is')
        fresh = [i for i in items if 'الأهلي' in i['title_ar']][0]
        self.assertFalse(fresh.get('outside_fresh_window'))
        self.assertNotIn('age_minutes', fresh)
        self.assertEqual(B.age_minutes('2026-12-06T20:30:00Z', NOW), 60)

    def test_the_log_keeps_the_day_the_served_file_does_not(self):
        # a strip that the two-hour tier can fill: the five-hour-old line stays in the log and off the screen.
        # 2026-12-10: the ladder is why this needs a full floor of fresh lines - with fewer, the file reaches for
        # the old one on purpose (that is the ladder doing its job), and this test is about the log.
        fresh = distinct_rows(B.CONTENT_FLOOR_ITEMS)
        fresh.append(('2026-12-06T05:00:00Z', 'مباراة ريال مدريد وإشبيلية في الليغا اليوم'))
        items, log = B.build(posts(*fresh), NOW)
        self.assertEqual(len(items), B.CONTENT_FLOOR_ITEMS)
        self.assertEqual(len(log), B.CONTENT_FLOOR_ITEMS + 1)
        self.assertNotIn('إشبيلية', ' '.join(i['title_ar'] for i in items))
        self.assertGreater(B.age_minutes('not-a-date', NOW), 360)

    def test_the_cap_is_the_display_window_not_a_forty_item_budget(self):
        """the cap was what limited reach to 116 minutes, so it is raised to 120.

        232 unique Arabic items a day is one every six minutes; a 40-item file covered under two hours of it.
        """
        rows = [('2026-12-06T20:%02d:00Z' % i, 'خبر رقم %d عن مباراة فريق %d ضد فريق %d في الدوري المصري' % (i, i, i))
                for i in range(0, 60)]
        items, _ = B.build(posts(*rows), NOW)
        self.assertEqual(len(items), 60)
        self.assertGreater(len(items), 40)

    def test_item_carries_its_source_and_url(self):
        """the served file keeps source and url per item.

        The screen still draws neither of them. The file is the record, so a headline that cannot be traced
        back to the post it came from is a headline nobody can check later.
        """
        items, log = B.build({'chan': [('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري', 'chan/412')]}, NOW)
        self.assertEqual(sorted(items[0]), ['id', 'published_at', 'source', 'title_ar', 'url'])
        self.assertEqual(items[0]['source'], 'chan')
        self.assertEqual(items[0]['url'], 'https://t.me/chan/412')
        self.assertEqual(log[0]['channel'], 'chan')

    def test_an_item_without_a_post_id_keeps_a_null_url_rather_than_a_guess(self):
        items, _ = B.build(posts(('2026-12-06T20:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري')), NOW)
        self.assertIn('url', items[0])
        self.assertIsNone(items[0]['url'])


class DisplayWindow(unittest.TestCase):
    """The build reads 24 hours back, the screen shows the newest slice.

    max_age_minutes is what the app reads, so it states the display window and nothing else. A build window
    written into that field is how a two day old headline stays on the screen. The slice is two hours, fixed:
    measured on the served file at 14:48Z, 43 of 240 lines were inside 60 minutes, 118 inside 120, 189 inside
    180. A quiet hour serves fewer lines, and nothing widens the window to fill it.
    """

    def test_the_display_window_is_two_hours_with_a_guard_above_it(self):
        self.assertEqual(B.DISPLAY_MINUTES, 120)
        self.assertEqual(B.DISPLAY_MINUTES_MAX, 240)
        self.assertFalse(hasattr(B, 'DISPLAY_STEPS'))
        self.assertFalse(hasattr(B, 'DISPLAY_FLOOR_ITEMS'))
        self.assertEqual(B.WINDOW_H, 24)


class BilingualPost(unittest.TestCase):
    """the Arabic half of a bilingual post is the headline.

    ml3bcom1 posts the English line first and the Arabic second. Dropping the channel lost real news; a
    translation engine would invent wording the channel never used. The Arabic line is already there.
    """

    def test_arabic_half_is_taken_when_the_english_comes_first(self):
        text = ('Real Madrid 3-1 Sevilla | All Goals & Highlights\n'
                'ريال مدريد يفوز على إشبيلية بثلاثية في الليغا')
        self.assertEqual(B.headline(text), 'ريال مدريد يفوز على إشبيلية بثلاثية في الليغا')

    def test_a_leading_number_is_not_a_foreign_half(self):
        self.assertEqual(B.arabic_run('5 انتصارات متتالية لريال مدريد'), '5 انتصارات متتالية لريال مدريد')

    def test_a_post_with_no_arabic_has_no_headline_here(self):
        self.assertEqual(B.headline('Real Madrid win 3-1 at Sevilla'), '')

    def test_an_english_only_post_never_reaches_the_file(self):
        items, _ = B.build(posts(
            ('2026-12-06T20:00:00Z', 'Real Madrid win 3-1 at Sevilla'),
            ('2026-12-06T22:00:00Z', 'مباراة ريال مدريد وإشبيلية في الليغا')), NOW)
        self.assertEqual([i['title_ar'] for i in items], ['مباراة ريال مدريد وإشبيلية في الليغا'])


class Decoration(unittest.TestCase):
    """three rules, each with its own test.

    The ticker is one line. Decoration at the head of a post costs characters a reader needs for the news,
    and a stretched word or a stray underscore is not a headline. A hashtag inside a real sentence is the
    post's own emphasis and stays.
    """

    def test_tatweel_is_removed(self):
        # a stretched word is written with U+0640 between its letters; the character is spelled out here on
        # purpose, so a constant that stops being U+0640 fails this test instead of agreeing with itself
        stretched = '\u0645\u0640\u062f\u064a\u0640\u062f \u0631\u064a\u0627\u0644 \u0645\u062f\u0631\u064a\u062f'
        self.assertEqual(B.TATWEEL, '\u0640')
        self.assertIn('\u0640', stretched)
        self.assertEqual(B.tidy(stretched), '\u0645\u062f\u064a\u062f \u0631\u064a\u0627\u0644 \u0645\u062f\u0631\u064a\u062f')

    def test_underscore_between_arabic_letters_becomes_a_space(self):
        self.assertEqual(B.tidy('ريال_مدريد_يفوز_بالليغا'), 'ريال مدريد يفوز بالليغا')

    def test_underscore_inside_a_latin_handle_is_kept(self):
        self.assertEqual(B.tidy('MD_Official: ريال مدريد يفوز'), 'MD_Official: ريال مدريد يفوز')

    def test_a_label_before_the_first_pipe_is_dropped(self):
        text = 'رسميا | ريال مدريد يفوز على إشبيلية بثلاثية في الليغا'
        self.assertEqual(B.tidy(text), 'ريال مدريد يفوز على إشبيلية بثلاثية في الليغا')

    def test_a_hashtag_right_after_the_pipe_goes_with_the_label(self):
        # the label run does not end at the pipe: a hashtag tacked onto it is the same decoration
        text = 'رسميا | #الدوري_الاسباني ريال مدريد يفوز على إشبيلية بثلاثية'
        self.assertEqual(B.tidy(text), 'ريال مدريد يفوز على إشبيلية بثلاثية')

    def test_an_emoji_or_symbol_in_the_label_does_not_make_it_content(self):
        # a star before the label, and the arrow a post ends its label with, are not words
        self.assertEqual(B.tidy('⭐ رسميًا | جود بيلينغهام ضمن القائمة النهائية للمرشحين'),
                         'جود بيلينغهام ضمن القائمة النهائية للمرشحين')

    def test_a_label_without_tatweel_is_dropped(self):
        # the served file proved a closed list of spellings was not enough: this head carries no tatweel
        self.assertEqual(B.tidy('رسميا | #RMA ريال مدريد مرشح لجائزة غلوب سوكر 2026'),
                         'ريال مدريد مرشح لجائزة غلوب سوكر 2026')

    def test_two_label_words_and_a_connector_are_one_label(self):
        self.assertEqual(B.tidy('عاجل و رسمياً | تعيين الحكم التركي حكماً لمباراة آيندهوفن'),
                         'تعيين الحكم التركي حكماً لمباراة آيندهوفن')

    def test_a_standalone_mark_does_not_keep_the_label(self):
        # "رسميا ً |" splits into the word and its mark; the mark is not content
        self.assertEqual(B.tidy('رسميا ً | #GLS يان ديوماندي ضمن القائمة النهائية للمرشحين'),
                         'يان ديوماندي ضمن القائمة النهائية للمرشحين')

    def test_a_name_card_before_a_separator_is_dropped(self):
        self.assertEqual(B.tidy('خافي هيرارز (صحفي) | ⤵ في المواسم الثلاث، اشتكى المدرب من التحكيم'),
                         'في المواسم الثلاث، اشتكى المدرب من التحكيم')

    def test_a_bracketed_outlet_head_is_stripped(self):
        # the byline that was leaking in the served file: a name, then the outlet in brackets
        text = 'ستيف بيرسون (Team Talk) | نادي أرسنال مهتم بالتعاقد مع فينيسيوس جونيور في يناير، مستعد لدفع 130 مليون يورو.'
        self.assertEqual(B.tidy(text),
                         'نادي أرسنال مهتم بالتعاقد مع فينيسيوس جونيور في يناير، مستعد لدفع 130 مليون يورو.')

    def test_a_latin_outlet_head_is_stripped(self):
        self.assertEqual(B.tidy('The Athletic | ريال مدريد يستعد لمواجهة أرسنال في دوري أبطال أوروبا'),
                         'ريال مدريد يستعد لمواجهة أرسنال في دوري أبطال أوروبا')

    def test_a_name_with_a_bracketed_role_is_stripped(self):
        self.assertEqual(B.tidy('بن فيرنانديز (صحفي) | مورينيو، وكل ما يحيط به، عاد إلى سابق عهده'),
                         'مورينيو، وكل ما يحيط به، عاد إلى سابق عهده')

    def test_an_unlisted_name_before_a_pipe_is_kept(self):
        # why this is a rule about cards, not about names: a name alone is not a card
        text = 'محمد صلاح | سجل هدفا رائعا في الدوري المصري'
        self.assertEqual(B.tidy(text), text)

    def test_a_label_on_its_own_line_does_not_keep_its_pipe(self):
        # the shape that was actually leaking: the label and its pipe on one line, the story on the next
        text = 'رسميًا |\nالألماني سفين جابلونسكي حكمًا لمباراة ارسنال ضد ريال مدريد يوم الأربعاء'
        self.assertEqual(B.headline(text),
                         'الألماني سفين جابلونسكي حكمًا لمباراة ارسنال ضد ريال مدريد يوم الأربعاء')

    def test_a_byline_on_its_own_line_does_not_keep_its_pipe(self):
        text = 'كوبي |\nعاد إبراهيما كوناتي إلى التدريبات وهو يستعد ليكون جاهزاً لمباراة أرسنال'
        self.assertEqual(B.headline(text),
                         'عاد إبراهيما كوناتي إلى التدريبات وهو يستعد ليكون جاهزاً لمباراة أرسنال')

    def test_a_name_card_on_its_own_line_is_stripped_too(self):
        text = 'خافي هيرارز (صحفي) | ⤵\nفي المواسم الثلاث اشتكى المدرب من التحكيم بشكل واضح'
        self.assertEqual(B.headline(text), 'في المواسم الثلاث اشتكى المدرب من التحكيم بشكل واضح')

    def test_a_subject_on_its_own_line_keeps_its_pipe(self):
        # the reason this is a rule about labels: a subject before the pipe is not a label
        text = 'ريال مدريد |\nيفوز على إشبيلية بثلاثية في الليغا'
        self.assertEqual(B.headline(text), 'ريال مدريد، يفوز على إشبيلية بثلاثية في الليغا')

    def test_a_label_word_inside_the_sentence_is_kept(self):
        text = 'الاتحاد يعلن رسميا تعيين الحكم لمباراة الأهلي'
        self.assertEqual(B.tidy(text), text)

    def test_a_hashtag_inside_the_sentence_is_kept(self):
        text = 'ريال مدريد يفوز على إشبيلية #الليغا في مباراة مثيرة'
        self.assertEqual(B.tidy(text), text)

    def test_a_pipe_inside_a_real_sentence_is_kept(self):
        text = 'ريال مدريد 3 | إشبيلية 1 في مباراة الليغا'
        self.assertEqual(B.tidy(text), text)

    def test_a_head_that_is_part_of_the_news_is_kept(self):
        text = 'إشبيلية | ريال مدريد يفوز على إشبيلية بثلاثية في الليغا'
        self.assertEqual(B.tidy(text), text)


class TeaserAndFragment(unittest.TestCase):
    """no teaser leads, and a fragment never ships in their place.

    "بالفيديو" and "شاهد" at the head of a post are selling the post. The line has to say what happened. But
    stripping a teaser off a two word caption leaves a fragment, and a fragment is a different kind of broken,
    so an item that loses its sentence does not ship at all.
    """

    def test_an_arabic_teaser_before_a_separator_is_stripped(self):
        text = 'بالفيديو | ريال مدريد يفوز على إشبيلية بثلاثية في الليغا'
        self.assertEqual(B.headline(text), 'ريال مدريد يفوز على إشبيلية بثلاثية في الليغا')

    def test_a_bare_arabic_teaser_is_stripped(self):
        self.assertEqual(B.headline('شاهد هدف بنزيما الرائع في شباك إشبيلية'),
                         'هدف بنزيما الرائع في شباك إشبيلية')

    def test_an_english_teaser_is_stripped_too(self):
        self.assertEqual(B.strip_teasers('WATCH: Real Madrid 3-1 Sevilla'), 'Real Madrid 3-1 Sevilla')
        self.assertEqual(B.strip_teasers('Highlights - Real Madrid 3-1 Sevilla'), 'Real Madrid 3-1 Sevilla')
        self.assertEqual(B.strip_teasers('in pictures: the Bernabeu at night'), 'the Bernabeu at night')

    def test_a_fragment_left_by_a_strip_does_not_ship(self):
        self.assertEqual(B.headline('بالفيديو | ملخص'), '')
        self.assertEqual(B.headline('شاهد'), '')

    def test_a_teaser_inside_the_sentence_is_kept(self):
        text = 'اتحاد الكرة ينشر فيديو الواقعة ويطالب بعقوبة'
        self.assertEqual(B.strip_teasers(text), text)
        self.assertEqual(B.headline(text), text)

    def test_exclusive_doing_work_in_the_sentence_is_kept(self):
        text = 'ريال مدريد يحسم صفقة حصريا لجماهيره'
        self.assertEqual(B.strip_teasers(text), text)

    def test_a_leading_outlet_with_a_colon_is_dropped(self):
        self.assertEqual(B.headline('MD: ريال مدريد يفوز على إشبيلية بثلاثية'),
                         'ريال مدريد يفوز على إشبيلية بثلاثية')

    def test_a_colon_after_a_real_subject_is_kept(self):
        text = 'ريال مدريد: يفوز على إشبيلية بثلاثية في الليغا'
        self.assertEqual(B.headline(text), text)


class NotNews(unittest.TestCase):
    """a promo, a name card, a bare link or a follow-us line never enters the set.

    Three of the forty served items are a journalist's name, a pipe and a down arrow. There is no sentence in
    the post to clean, so the post is not taken in the first place. Cheaper than cleaning, and it stops the
    same shape arriving from a wider pull at five-minute cadence.
    """

    def test_a_promo_post_does_not_enter_the_set(self):
        items, _ = B.build(posts(
            ('2026-12-06T20:00:00Z', 'مباراة ريال مدريد وإشبيلية اليوم - تابعونا على قناتنا للمزيد'),
            ('2026-12-06T22:00:00Z', 'مباراة ريال مدريد وإشبيلية في الليغا')), NOW)
        self.assertEqual([i['title_ar'] for i in items], ['مباراة ريال مدريد وإشبيلية في الليغا'])

    def test_a_name_card_does_not_enter_the_set(self):
        self.assertTrue(B.is_not_news('خافي هيرارز (صحفي) | ⤵'))
        self.assertTrue(B.is_not_news('دافيد سانشيز (صحفي) | ⤵'))

    def test_a_bare_link_does_not_enter_the_set(self):
        self.assertTrue(B.is_not_news('https://t.me/OWSR_3/12345'))

    def test_a_follow_us_line_does_not_enter_the_set(self):
        self.assertTrue(B.is_not_news('Follow us on Telegram for more news'))

    def test_a_real_headline_is_not_dropped(self):
        self.assertFalse(B.is_not_news('ريال مدريد يفوز على إشبيلية بثلاثية في الليغا'))
        self.assertFalse(B.is_not_news('الاتحاد يعلن موعد مباراة الأهلي والزمالك'))


class ChannelName(unittest.TestCase):
    """sources[].name_ar is the channel's own name, the handle stays separate.

    A settings list that shows ml3bcom1 tells the reader nothing. The display name is in the preview page
    title, which the build already fetches, so naming a source costs no extra request.
    """

    def test_name_comes_from_the_page_title(self):
        html = '<html><head><title>ملعبكم – Telegram</title></head><body></body></html>'
        self.assertEqual(B.channel_title(html), 'ملعبكم')

    def test_no_title_means_no_name_rather_than_the_handle_repeated(self):
        self.assertIsNone(B.channel_title('<html><head></head></html>'))


if __name__ == '__main__':
    unittest.main()


# The class that used to stand here read `news.json` off disk, which the ticker
# workflow rewrites every cycle - so its tests went red and green depending on the minute the suite ran, and a
# lane owner reading the suite's colour was reading a clock. Every assertion it made about the SHAPE of the block
# is pinned on fixtures in HealthOneVerdict, which builds its own block and cannot move. The one thing only the
# published file can answer - "is the block in the file the app fetches, with its counters agreeing" - is a
# guard's job, not a test's, and lives in validate_feeds with its own number.
class HealthOneVerdict(unittest.TestCase):
    """the field that says everything is fine must not say it while a desk is down.

    `ok` meant channels only while feeds_ok sat beside it saying the opposite. Now there is one verdict and one
    list of what is wrong with it, so no reader has to combine two booleans to learn whether all is well.
    """

    NOW = B.dt.datetime(2026, 12, 8, 2, 36, tzinfo=B.dt.timezone.utc)

    def block(self, per, feed_health, items=(), clips=None, videos=None, stats=None, prev_health=None):
        return B.source_health_block(self.NOW, per, feed_health, list(items), clips or {}, videos or {},
                                     stats or {}, prev_health=prev_health)

    def feeds(self, **over):
        """Every published desk reading normally, with the named ones overridden.

        The verdict is now "every published feed kept an item", so a test that hands
        the block one feed row describes a build where the other desks were never read - which is itself a
        failure. The map has to be the whole published list.
        """
        # The map is the DECLARED list, not the feeds that happen to be publishing. A
        # source that refuses access is still one of ours, so a fixture that leaves it out describes a shorter
        # denominator - the exact shape that let 11 of 15 read as a green block.
        rows = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}
        # a desk with rows and nothing on the screen is `stale` only when its own rhythm says so, so a fixture
        # that means "this desk has stopped" carries a rhythm (ten minutes between posts) and a wire far past it
        for row in over.values():
            if row.get('items_kept') and not row.get('items_display'):
                row.setdefault('newest', (self.NOW - B.dt.timedelta(minutes=400)).strftime('%Y-%m-%dT%H:%M:%SZ'))
                row.setdefault('entered', [
                    {'id': 'e%d' % i,
                     'published_at': (self.NOW - B.dt.timedelta(minutes=400 + i * 10)).strftime('%Y-%m-%dT%H:%M:%SZ')}
                    for i in range(6)])
        rows.update(over)
        return rows

    def test_a_desk_that_put_nothing_on_the_strip_is_named_in_not_read(self):
        # Ok false over an empty failed list is a block that says something is wrong
        # and names nothing. `failed` keeps meaning hard failures; this list names every declared feed that
        # contributed nothing, with the state it is in and the reason.
        h = self.block({'a': {'ok': True}},
                       self.feeds(aljazeera_sport={'ok': True, 'items_kept': 11, 'items_display': 0,
                                                   'rows': 30,
                                                   'newest': (self.NOW - B.dt.timedelta(minutes=400))
                                                   .strftime('%Y-%m-%dT%H:%M:%SZ')}))
        self.assertFalse(h['ok'])
        self.assertEqual(h['failed'], [])
        row = next(r for r in h['not_read'] if r['name'] == 'aljazeera_sport')
        self.assertEqual(row['state'], 'stale')
        self.assertTrue(str(row.get('error') or '').strip())
        # every declared feed is either read or named here, and every row says why
        self.assertEqual(len(h['not_read']), h['feeds']['declared'] - h['feeds']['read'])
        for r in h['not_read']:
            self.assertTrue(r.get('name') and r.get('state'))
            self.assertTrue(str(r.get('error') or '').strip(), r.get('name'))

    def test_a_refused_desk_is_named_as_refused(self):
        h = self.block({'a': {'ok': True}},
                       self.feeds(alaraby_sport={'ok': True, 'items_kept': 0, 'items_display': 0, 'rows': 0}))
        if not B.REFUSED_KNOWN_NAMES:
            self.skipTest('no desk is refused today')
        states = {r['name']: r['state'] for r in h['not_read']}
        self.assertEqual(states.get(B.REFUSED_KNOWN_NAMES[0]), 'refused')

    def test_one_feed_down_makes_ok_false_and_names_it(self):
        h = self.block({'a': {'ok': True}},
                       self.feeds(elwatannews={'ok': False, 'empty': True,
                                               'error': 'answered with 30 rows and no item survived the filters'}))
        self.assertFalse(h['ok'])
        self.assertEqual([(r['name'], r['kind'], r['state']) for r in h['failed']],
                         [('elwatannews', 'feed', 'empty')])
        # The denominator states how many of the list can publish at all, so a
        # clean total never hides a desk that is off by design.
        self.assertEqual(h['feeds']['read'], len(B.DECLARED_FEEDS) - 1)
        self.assertEqual(h['feeds']['total'], len(B.FEEDS))
        # Off_by_design is the hand-written list, and `declared` is everything else. A
        # feed whose publish flag is flipped off is still declared, so it lands in `failed`, not in this count.
        self.assertEqual(h['feeds']['off_by_design'], len(B.OFF_BY_DESIGN_NAMES))
        self.assertEqual(h['feeds']['declared'], len(B.DECLARED_FEEDS))
        self.assertEqual(h['feeds']['declared'] + h['feeds']['off_by_design'], len(B.FEEDS))

    def test_the_only_true_ok_is_everything_reading(self):
        h = self.block({'a': {'ok': True}}, self.feeds())
        self.assertTrue(h['ok'])
        self.assertEqual(h['failed'], [])

    def test_a_channel_and_a_feed_are_both_named_with_their_kind(self):
        h = self.block({'a': {'ok': False, 'error': 'HTTPError: 500'}},
                       self.feeds(yallakora={'ok': False, 'error': 'timeout'}))
        self.assertEqual(sorted((r['name'], r['kind'], r['state']) for r in h['failed']),
                         [('a', 'channel', 'fetch'), ('yallakora', 'feed', 'fetch')])

    def test_a_throttled_feed_is_named_a_throttle(self):
        # A 429 is a rate limit, not a dead desk. Measured this morning: shorouknews
        # throttled in one build at 06:56Z and read again three minutes later, alarabiya_sport at 06:11 and
        # elwatannews at 06:02 - three different desks, each back in the next build. So a throttle is its own
        # list, it is named in `not_read` with its reason, it is counted apart from `failed`, and one build of
        # it does not colour the gate. It reddens only on a run of THROTTLE_STREAK_RED builds: that is a block.
        h = self.block({}, self.feeds(kooora={'ok': False, 'throttled': True, 'error': 'throttled: 429'}))
        self.assertEqual([r['state'] for r in h['failed']], [])
        self.assertEqual(h['throttled'], ['kooora'])
        self.assertEqual([(r['name'], r['state'], r['throttle_streak']) for r in h['not_read']],
                         [('kooora', 'throttled', 1)])
        self.assertEqual((h['feeds']['throttled_now'], h['feeds']['throttled_streak'],
                          h['feeds']['throttle_red_at'], h['feeds']['failed']), (1, 1, 3, 0))
        self.assertTrue(h['ok'], 'one build of a 429 is weather, not a fault')

    def test_the_same_feed_throttled_three_builds_running_is_red(self):
        # the other half of the same ruling: a throttle that repeats is a block, and a gate that cannot tell the
        # two apart is either noisy or blind. The streak is carried in the published block and read back here.
        prev = {'not_read': [{'name': 'kooora', 'kind': 'feed', 'state': 'throttled', 'throttle_streak': 2}]}
        h = self.block({}, self.feeds(kooora={'ok': False, 'throttled': True, 'error': 'throttled: 429'}),
                       prev_health=prev)
        self.assertEqual(h['feeds']['throttled_streak'], 3)
        self.assertFalse(h['ok'], 'a desk throttled in three builds running is blocked, not jittery')

    BLOCKED = {'ok': False, 'throttled': False, 'blocked': True, 'status_code': 403, 'error': 'blocked: 403'}

    def test_a_blocked_feed_is_its_own_state_and_not_a_throttle(self):
        h = self.block({}, self.feeds(kooora=dict(self.BLOCKED)))
        self.assertEqual(h['blocked'], ['kooora'])
        self.assertEqual(h['throttled'], [])
        self.assertEqual([(r['name'], r['state'], r['blocked_streak']) for r in h['not_read']],
                         [('kooora', 'blocked', 1)])
        self.assertEqual((h['degraded_counts']['blocked'], h['degraded_counts']['throttled']), (1, 0))
        self.assertEqual((h['feeds']['blocked_now'], h['feeds']['blocked_streak'], h['feeds']['blocked_red_at']),
                         (1, 1, 3))
        self.assertTrue(h['ok'], 'one build of a 403 is not yet a verdict')
        self.assertTrue(h['degraded'])

    def test_the_same_feed_blocked_three_builds_running_is_red(self):
        prev = {'not_read': [{'name': 'kooora', 'kind': 'feed', 'state': 'blocked', 'blocked_streak': 2}]}
        h = self.block({}, self.feeds(kooora=dict(self.BLOCKED)), prev_health=prev)
        self.assertEqual(h['feeds']['blocked_streak'], 3)
        self.assertFalse(h['ok'])

    X_ROW = {'ok': False, 'kind': 'x', 'blocked': True, 'state': 'blocked',
             'error': 'HTTPError: HTTP Error 403: Forbidden', 'reason': B.X_BLOCK_REASON,
             'attempts': 3, 'first_seen': '2026-12-10T11:45:13Z', 'last_seen': '2026-12-10T12:00:00Z',
             'checked_at': '2026-12-10T12:00:00Z'}

    def test_a_channel_the_runner_is_refused_by_is_a_recorded_block(self):
        # 2026-12-10: fifteen X profiles answered 403 in the same build while the same GET answered 200 from outside
        # GitHub. That is one fact about the address the build runs from, so it is named with its reason, its first
        # sighting and the attempts it has cost - not fifteen bare failures that redden the gate for ever.
        h = self.block({'x:mi2040mim': dict(self.X_ROW)}, self.feeds())
        self.assertEqual([r['name'] for r in h['failed']], [], 'a recorded block is not an unexplained failure')
        self.assertEqual([(r['name'], r['kind'], r['state'], r['attempts'])
                          for r in h['blocked_channels']], [('x:mi2040mim', 'channel', 'blocked', 3)])
        row = h['blocked_channels'][0]
        self.assertEqual(row['since'], '2026-12-10T11:45:13Z', 'the row carries when the block was first seen')
        self.assertEqual(row['last_seen'], '2026-12-10T12:00:00Z')
        self.assertIn('403', row['reason'])
        # 2026-12-11 (parent): a source we have decided we cannot read is not a fault, and fifteen of them held
        # `degraded` true on every build - a permanent warning is not a warning. The row is still recorded, the
        # count moves to the family it belongs to, and the flag no longer answers for it.
        self.assertEqual(h['degraded_counts']['blocked_channels'], 0,
                         'a blocked channel of the excluded family is not a fault')
        self.assertEqual(h['degraded_counts']['not_carried'], 1,
                         'the count moves to the family it belongs to, it does not disappear')
        self.assertEqual(h['degraded_counts']['blocked'], 0, 'a channel block is not a feed block')
        self.assertEqual(h['feeds']['blocked_now'], 0)
        self.assertFalse(h['degraded'], 'the one thing wrong here is a family we decided not to carry')
        self.assertTrue(h['ok'], 'a door shut from outside is named, not reddened')

    def test_a_desk_refused_at_the_runner_is_an_event_and_not_a_decision(self):
        # 2026-12-11: masrawy answers 200 to this build's own address and headers from outside the runner and 403
        # from inside it. It used to be filed as `not_carried` - a choice - which is why the status file said
        # `sources_failed: 0` while the desk was dark. not_carried is a decision and nothing lifts it; a block is an
        # event that happened to us and lifts when the egress changes, so it is a failure while it lasts, named as
        # a block with its 403. The desk is still asked every build, so a recovery publishes on its own.
        h = self.block({}, self.feeds(masrawy=dict(self.BLOCKED)))
        self.assertEqual(h['not_carried'], [], 'a block is not a choice')
        self.assertEqual(h['blocked'], ['masrawy'], 'the block is named by the bucket that means an event')
        self.assertEqual(h['failed'], [])
        self.assertTrue(h['degraded'], 'a desk that cannot be read from here is a warning while it lasts')
        # the same verdict the status file asks, so the counter and the row cannot disagree again
        self.assertTrue(B.feed_failed('masrawy', dict(self.BLOCKED)))

    def test_the_same_desk_answering_something_else_is_a_failure(self):
        # the exclusion is on the answer, never on the name: a 500 from the same desk is a fault and counts as one
        h = self.block({}, self.feeds(masrawy={'ok': False, 'error': 'HTTPError: HTTP Error 500'}))
        self.assertEqual([(r['name'], r['state']) for r in h['failed']], [('masrawy', 'fetch')])
        self.assertEqual(h['not_carried'], [])
        self.assertFalse(h['ok'])

    def test_a_channel_that_fails_without_a_recorded_block_is_still_a_fault(self):
        # the other half: only a row that says `blocked` gets the recorded treatment. Anything else is unexplained
        # and keeps reddening the gate.
        h = self.block({'x:mi2040mim': {'ok': False, 'kind': 'x', 'error': 'HTTPError: 500'}}, self.feeds())
        self.assertEqual([(r['name'], r['state']) for r in h['failed']], [('x:mi2040mim', 'fetch')])
        self.assertEqual(h['blocked_channels'], [])
        self.assertFalse(h['ok'])

    def test_the_x_cadence_asks_once_every_six_builds_and_also_on_the_clock(self):
        now = B.dt.datetime(2026, 12, 10, 12, 0, tzinfo=B.dt.timezone.utc)
        blocked = {'x_cache': {'checked_at': '2026-12-10T11:45:00Z', 'builds_since': 0, 'attempts': 1,
                               'first_seen': '2026-12-10T11:45:00Z', 'last_seen': '2026-12-10T11:45:00Z',
                               'error': 'HTTPError: HTTP Error 403: Forbidden'}}
        self.assertTrue(B.x_fetch_due({}, now)[0], 'a family nobody has asked is due')
        self.assertFalse(B.x_fetch_due(blocked, now)[0], 'a block recorded this build is not asked again')
        self.assertEqual(B.x_fetch_due(dict(blocked, x_cache=dict(blocked['x_cache'], builds_since=4)), now)[0],
                         False)
        self.assertTrue(B.x_fetch_due(dict(blocked, x_cache=dict(blocked['x_cache'], builds_since=5)), now)[0],
                        'the sixth build asks again')
        # builds stop, and a block that lifts while the workflow is paused has to be found by the clock
        old = dict(blocked['x_cache'], checked_at='2026-12-10T05:59:00Z')
        self.assertTrue(B.x_fetch_due({'x_cache': old}, now)[0], 'six hours without a build still asks once')
        # a family that answered is asked every build: the cadence is for the block, not for the source
        answered = {'x_cache': {'checked_at': '2026-12-10T11:59:00Z', 'builds_since': 0, 'attempts': 0}}
        self.assertTrue(B.x_fetch_due(answered, now)[0])

    def test_a_block_that_follows_a_throttle_starts_its_own_count(self):
        prev = {'not_read': [{'name': 'kooora', 'kind': 'feed', 'state': 'throttled', 'throttle_streak': 2}]}
        h = self.block({}, self.feeds(kooora=dict(self.BLOCKED)), prev_health=prev)
        self.assertEqual((h['feeds']['blocked_streak'], h['feeds']['throttled_streak']), (1, 0))
        self.assertTrue(h['ok'])

    def test_a_blocked_desk_counts_its_days_and_asks_for_a_decision_at_seven(self):
        def at(since):
            prev = {'not_read': [{'name': 'kooora', 'kind': 'feed', 'state': 'blocked', 'blocked_streak': 1,
                                  'since': since}]}
            h = self.block({}, self.feeds(kooora=dict(self.BLOCKED)), prev_health=prev)
            return h['not_read'][0]
        now_day = self.NOW.strftime('%Y-%m-%d')
        young = at((self.NOW - __import__('datetime').timedelta(days=3)).strftime('%Y-%m-%dT%H:%M:%SZ'))
        old = at((self.NOW - __import__('datetime').timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%SZ'))
        self.assertEqual((young['blocked_days'], young['review_due']), (3, False))
        self.assertEqual((old['blocked_days'], old['review_due']), (7, True))
        self.assertEqual(old['review_after_days'], B.BLOCKED_REVIEW_DAYS)
        self.assertTrue(now_day)

    def test_a_refused_known_desk_counts_its_days_too(self):
        # 2026-12-10: the refused list is empty today, so a test that reads it skips and the rule stops being
        # covered. The refusal is a fixture instead: a declared desk answering 403 is put on the refused list
        # for the length of this test, so the days counter runs whether or not a real desk is refusing us.
        name = B.DECLARED_FEEDS[0]
        with unittest.mock.patch.object(B, 'REFUSED_KNOWN_NAMES', (name,)):
            h = self.block({}, self.feeds(**{name: {'ok': False, 'error': '403 Access Denied'}}))
        row = [r for r in h['refused_known'] if r['name'] == name][0]
        self.assertEqual(row['state'], 'refused_known')
        self.assertIsInstance(row['blocked_days'], int)
        self.assertIn('review_due', row)
        self.assertTrue(h['ok'], 'a desk that refuses access is not a failure of the build')
        self.assertTrue(h['degraded'])
        self.assertEqual([r['name'] for r in h['not_read'] if r['name'] == name and r['state'] == 'failed'], [])

    def test_a_source_that_refuses_access_says_so_on_its_own_row(self):
        # The row is built from the source record, not from the refused list, so the word survives a day when
        # no desk is on that list. REFUSED_ENTRY is a fixture source, not a member of FEEDS.
        row = B.feed_source_row(REFUSED_ENTRY, {'ok': False, 'error': '403 Access Denied (Akamai)'})
        self.assertEqual(row['state'], 'refused_known')
        self.assertEqual(row['name'], REFUSED_ENTRY['name'])
        self.assertFalse(row['publish'])

    def test_a_since_that_cannot_be_read_is_due_for_review_not_guessed(self):
        self.assertEqual(B._days_blocked('garbage')['review_due'], True)
        self.assertIsNone(B._days_blocked('garbage')['blocked_days'])

    def test_a_streak_that_breaks_starts_again_at_one(self):
        prev = {'not_read': [{'name': 'kooora', 'kind': 'feed', 'state': 'stale'}]}
        h = self.block({}, self.feeds(kooora={'ok': False, 'throttled': True, 'error': 'throttled: 429'}),
                       prev_health=prev)
        self.assertEqual(h['feeds']['throttled_streak'], 1)
        self.assertTrue(h['ok'])

    def test_a_desk_that_kept_nothing_on_screen_is_stale_not_failed(self):
        # the measured shape: 28 rows kept in the 24h build window, zero lines inside the 6h display window, and
        # the file said ok:true with items:28 while the strip carried nothing from it.
        h = self.block({'a': {'ok': True}},
                       self.feeds(kooora={'ok': True, 'stale': True, 'items_kept': 28, 'items_display': 0,
                                          'newest': (self.NOW - B.dt.timedelta(minutes=400))
                                          .strftime('%Y-%m-%dT%H:%M:%SZ')}))
        # Stale is its own count now and it cannot green the gate - the desk
        # was not read, it answered with nothing inside the display window.
        self.assertFalse(h['ok'], 'a stale desk never makes the gate green')
        self.assertEqual(h['failed'], [])
        self.assertEqual([(r['name'], r['state'], r['items_kept'], r['items_display']) for r in h['stale']],
                         [('kooora', 'stale', 28, 0)])
        self.assertEqual(h['feeds']['stale'], 1)

    def test_the_counters_carry_failed_and_stale_side_by_side(self):
        # A number that is not in the file is not there. A reader who only reads the
        # counters must be able to tell a desk that could not be reached from a desk that answered with nothing
        # new: different faults, different fixes, and before this only the second one was counted.
        h = self.block({'a': {'ok': True}},
                       self.feeds(kooora={'ok': False, 'error': 'HTTPError: 301'},
                                  filgoal={'ok': True, 'stale': True, 'items_kept': 15, 'items_display': 0,
                                           'newest': '2026-12-07T22:38:12Z'}))
        self.assertEqual(h['feeds']['failed'], 1)
        self.assertEqual(h['feeds']['stale'], 1)
        # the counts agree with the lists they count
        self.assertEqual(h['feeds']['failed'], len([r for r in h['failed'] if r['kind'] == 'feed']))
        self.assertEqual(h['feeds']['stale'], len(h['stale']))

    def test_a_clean_block_prints_the_zero(self):
        # the zero is the number that says all is well, so it has to be present, not absent
        h = self.block({'a': {'ok': True}}, self.feeds())
        self.assertEqual(h['feeds']['failed'], 0)
        self.assertEqual(h['feeds']['stale'], 0)

    def test_a_redirect_loop_is_a_failure_and_still_named_on_its_own(self):
        # Reversing this morning's ruling: a redirect read nothing, so it is a
        # failure and it turns the gate red. It also stays named in `redirected`, because "could not reach it"
        # and "reached it and there was nothing new" are still two faults with two fixes - but neither of them
        # may read as fine. Measured on the served file at 09:44Z: alaraby_sport was here with items_kept 0 and
        # the same block said ok:true. That desk is off the published list as of c20, so the rule is exercised
        # on a desk that is still published - the rule is about any published desk, not about that one.
        h = self.block({'a': {'ok': True}},
                       self.feeds(kooora={'ok': True, 'redirect': True, 'stale': True, 'rows': 0,
                                          'items_kept': 0, 'items_display': 0,
                                          'error': 'redirect loop: HTTP Error 301 - nothing read'},
                                  filgoal={'ok': True, 'stale': True, 'items_kept': 15, 'items_display': 0,
                                           'newest': '2026-12-07T22:38:12Z'}))
        self.assertFalse(h['ok'])
        self.assertEqual([(r['name'], r['state']) for r in h['failed']], [('kooora', 'redirect')])
        self.assertEqual([(r['name'], r['state']) for r in h['redirected']], [('kooora', 'redirect')])
        self.assertEqual([r['name'] for r in h['stale']], ['filgoal'])
        self.assertEqual(h['feeds']['redirected'], 1)
        self.assertEqual(h['feeds']['stale'], 1)
        self.assertEqual(h['feeds']['failed'], 1)
        # the desk that redirected is not counted as read, and neither is the quiet one: `read` means "answered
        # and put a line on the strip". A redirect is counted in `failed` and again in `redirected` on purpose -
        # one says the gate is red, the other says why - and the quiet desk is a recorded state in `known`.
        self.assertEqual(h['feeds']['read'], len(B.DECLARED_FEEDS) - 2)
        self.assertEqual(h['feeds']['known'], 1)
        # `unexplained` no longer stands in for the failed count - it means a feed in
        # no bucket at all, which this redirect is not. The arithmetic that has to close is read + known + failed.
        self.assertEqual(h['feeds']['unexplained'], 0)
        self.assertEqual(h['feeds']['read'] + h['feeds']['known'] + h['feeds']['failed'],
                         len(B.DECLARED_FEEDS))

    def test_feed_state_says_one_of_three_words(self):
        self.assertEqual(B.feed_state({'ok': True, 'items_display': 4}), 'ok')
        self.assertEqual(B.feed_state({'ok': True, 'items_display': 0}), 'stale')
        self.assertEqual(B.feed_state({'ok': True, 'redirect': True, 'items_display': 0}), 'redirect')
        self.assertEqual(B.feed_state({'ok': False, 'error': 'HTTPError: 301'}), 'failed')
        self.assertEqual(B.feed_state({}), 'failed')

    def test_feed_state_reads_the_wire_and_never_the_screen(self):
        # the word is about the desk, so it comes from the newest line on the wire: lines on the strip with a
        # wire that stopped seven hours ago is a stopped desk, and an empty strip over a wire that carried a
        # line ten minutes ago is a desk that is publishing. `items_display` answers the other question.
        self.assertEqual(B.feed_state({'ok': True, 'items_display': 9, 'wire_age_minutes': 420.0}), 'stale')
        self.assertEqual(B.feed_state({'ok': True, 'items_display': 0, 'wire_age_minutes': 10.0}), 'ok')
        self.assertEqual(B.feed_state({'ok': True, 'items_display': 9, 'wire_age_minutes': 361.0}), 'stale')

    def test_a_row_with_nothing_on_screen_has_no_newest(self):
        # the measured row: kicker served items 0 beside a newest 15 minutes old, which cannot both be true
        row = B.feed_source_row({'name': 'kicker', 'url': 'u', 'publish': True},
                                {'ok': True, 'items_kept': 3, 'items_display': 0,
                                 'newest': '2026-12-08T06:15:36Z'})
        self.assertIsNone(row['newest'])
        self.assertEqual(row['newest_on_wire'], '2026-12-08T06:15:36Z')
        self.assertEqual(row['state'], 'stale')

    def test_a_switched_off_desk_says_off_not_ok(self):
        row = B.feed_source_row({'name': 'sky_sports', 'url': 'u', 'publish': False},
                                {'ok': True, 'items_kept': 0, 'items_display': 0})
        self.assertEqual(row['state'], 'off')
        self.assertIsNone(row['newest'])

    def test_a_desk_with_lines_on_screen_carries_its_newest_line(self):
        row = B.feed_source_row({'name': 'kooora', 'url': 'u', 'publish': True},
                                {'ok': True, 'items_kept': 28, 'items_display': 1, 'newest': 'wire',
                                 'newest_display': '2026-12-08T03:02:26Z'})
        self.assertEqual(row['newest'], '2026-12-08T03:02:26Z')
        self.assertEqual(row['state'], 'ok')
        self.assertNotIn('retried', row)

    def test_display_count_uses_the_display_window_not_the_build_window(self):
        now = B.dt.datetime(2026, 12, 8, 6, 30, tzinfo=B.dt.timezone.utc)
        log_items = [
            {'channel': 'kooora', 'published_at': '2026-12-08T05:30:26Z'},   # 1h    -> on the strip
            {'channel': 'kooora', 'published_at': '2026-12-07T23:00:00Z'},   # 7.5h  -> built, not shown
            {'channel': 'kooora', 'published_at': '2026-12-07T21:46:23Z'},   # 8.7h  -> built, not shown
            {'channel': 'filgoal', 'published_at': '2026-12-08T06:00:00Z'},
        ]
        self.assertEqual(B.display_count(log_items, 'kooora', now), 1)
        self.assertEqual(B.display_count(log_items, 'filgoal', now), 1)
        self.assertEqual(B.display_count(log_items, 'nobody', now), 0)

    def test_a_carried_line_is_on_the_screen_and_so_it_counts(self):
        # the build read nothing new this run and the file still carries a line from an earlier one: the strip
        # shows it, so the row says 1. The old count read the build's log and said 0 beside a visible line.
        now = B.dt.datetime(2026, 12, 9, 14, 16, tzinfo=B.dt.timezone.utc)
        items = [{'source': 'aljazeera_sport', 'published_at': '2026-12-09T13:00:01Z',
                  'carried_at': '2026-12-09T14:00:00Z'}]
        log_items = []
        self.assertEqual(B.display_count(log_items, 'aljazeera_sport', now), 0)
        got = B.screen_counts(items, now)['aljazeera_sport']
        self.assertEqual(got['count'], 1)
        self.assertEqual(got['newest'], '2026-12-09T13:00:01Z')
        self.assertEqual(got['oldest'], '2026-12-09T13:00:01Z')

    def test_a_line_past_the_window_is_not_on_the_screen(self):
        now = B.dt.datetime(2026, 12, 9, 14, 16, tzinfo=B.dt.timezone.utc)
        items = [{'source': 'kooora', 'published_at': '2026-12-09T13:00:00Z'},
                 {'source': 'kooora', 'published_at': '2026-12-09T05:00:00Z'}]
        self.assertEqual(B.screen_counts(items, now)['kooora']['count'], 1)

    def test_the_row_says_how_old_the_oldest_line_it_shows_is(self):
        row = B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2},
                                {'ok': True, 'items_kept': 3, 'items_display': 2,
                                 'newest_display': '2026-12-09T13:00:00Z',
                                 'oldest_displayed': '2026-12-09T10:48:01Z',
                                 'oldest_displayed_age_minutes': 208.0})
        self.assertEqual(row['oldest_displayed'], '2026-12-09T10:48:01Z')
        self.assertEqual(row['oldest_displayed_age_minutes'], 208.0)
        self.assertIsNone(B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2},
                                           {'ok': True, 'items_display': 0})['oldest_displayed'])

    def test_a_dropped_item_is_counted_per_source_as_well_as_globally(self):
        # "which desk lost the 46 listings" has to be answerable from the file, not from a fresh measurement
        stats = {}
        B._count_reason(stats, 'kooora', 'watch')
        B._count_reason(stats, 'kooora', 'watch')
        B._count_reason(stats, 'filgoal', 'listing')
        B._count_reason(stats, None, 'listing')
        self.assertEqual(stats['reasons'], {'watch': 2, 'listing': 2})
        self.assertEqual(stats['reasons_by_source'],
                         {'kooora': {'watch': 2}, 'filgoal': {'listing': 1}, '?': {'listing': 1}})
        B._count_reason(None, 'kooora', 'watch')  # a caller without a stats dict must not raise

    def test_every_removed_desk_is_recorded_with_a_date_and_a_reason(self):
        self.assertTrue(B.DESKS_REMOVED)
        for row in B.DESKS_REMOVED:
            self.assertTrue(row['name'] and row['decided'] and row['reason'])
            self.assertNotIn(row['name'], [f['name'] for f in B.FEEDS])

    def test_the_two_booleans_and_the_flat_counts_are_gone(self):
        h = self.block({}, {})
        for gone in ('feeds_ok', 'feeds_failed', 'channels_read', 'channels_total', 'feeds_read', 'feeds_total'):
            self.assertNotIn(gone, h)
        # `read` counted a page that answered, so it now carries the yielded number
        # and the two questions are named apart.
        ch = h['channels']
        self.assertEqual((ch['declared'], ch['total'], ch['fetched'], ch['yielded'], ch['read'], ch['empty']),
                         (len(B.CHANNELS), len(B.CHANNELS), 0, 0, 0, []))

    def test_a_channel_page_that_carried_no_post_is_not_a_read(self):
        # Measured 2026-12-09 01:48 EET on the served file: 26 pages answered, 3 carried nothing, and the block
        # said read 26/26 with ok true. A page that answers and carries nothing is not a read.
        h = self.block({'quiet': {'ok': True, 'posts': 0}, 'live': {'ok': True, 'posts': 20}}, self.feeds())
        ch = h['channels']
        self.assertEqual((ch['fetched'], ch['yielded'], ch['read']), (2, 1, 1))
        self.assertEqual(ch['empty'], ['quiet'])
        # a page that answered with nothing is named with its own state and counted as degraded; it is not a
        # hard failure, so it does not colour the gate over a page that answered
        self.assertEqual([r['state'] for r in h['not_read'] if r['name'] == 'quiet'], ['empty'])
        self.assertEqual([r['name'] for r in h['failed']], [])
        self.assertTrue(h['ok'])
        self.assertTrue(h['degraded'])

    def test_a_declared_channel_that_yielded_keeps_the_gate_green(self):
        h = self.block({'a': {'ok': True, 'posts': 20}, 'b': {'ok': True, 'posts': 3}}, self.feeds())
        ch = h['channels']
        self.assertEqual((ch['declared'], ch['fetched'], ch['yielded'], ch['empty']),
                         (len(B.CHANNELS), 2, 2, []))
        self.assertTrue(h['ok'])

    def test_every_removed_channel_is_recorded_with_a_date_and_a_reason(self):
        self.assertTrue(B.CHANNELS_REMOVED)
        for row in B.CHANNELS_REMOVED:
            self.assertTrue(row['name'] and row['decided'] and row['reason'])
            self.assertNotIn(row['name'], B.CHANNELS)

    def test_an_empty_desk_names_the_filter_that_emptied_it(self):
        # "none inside the 360-minute display window" was said about desks a filter
        # had emptied, so the reader blamed the clock for our own rule.
        h = self.block({'a': {'ok': True}},
                       self.feeds(elwatannews={'ok': True, 'items_kept': 0, 'items_display': 0, 'rows': 30}),
                       stats={'reasons_by_source': {'elwatannews': {'not_sport': 19, 'outside_window': 6}}})
        row = next(r for r in h['known'] if r['name'] == 'elwatannews')
        self.assertIn('the filters took them all', row['error'])
        self.assertIn('19 dropped as not sport', row['error'])
        self.assertNotIn('none inside', row['error'])

    def test_an_empty_desk_that_kept_items_says_the_window(self):
        h = self.block({'a': {'ok': True}},
                       self.feeds(elwatannews={'ok': True, 'items_kept': 5, 'items_display': 0, 'rows': 30}),
                       stats={'reasons_by_source': {'elwatannews': {'not_sport': 6}}})
        row = next(r for r in h['known'] if r['name'] == 'elwatannews')
        self.assertIn('all older than the %d-minute display window' % B.display_minutes(), row['error'])
        self.assertIn('6 dropped as not sport', row['error'])

    def test_the_note_does_not_claim_the_file_holds_a_day(self):
        self.assertIn('max_age_minutes', B.NOTE)
        self.assertNotIn('built from the last 24 hours', B.NOTE)
        self.assertIn('source_health.failed', B.NOTE)


class LatinOnTheBarTests(unittest.TestCase):
    """no Latin reaches the bar except a name the source gave in Latin.

    A hashtag is a tag and goes entirely; a term the sentence needs is written in its Arabic name; any other
    Latin token is dropped rather than left on screen. A capitalised Latin word is a name and stays.
    """

    def test_a_hashtag_never_reaches_the_title(self):
        t, _ = B.latin_clean('رسميا | #RMA ريال مدريد مرشح لجائزة غلوب سوكر')
        self.assertNotIn('#', t)
        self.assertNotIn('RMA', t)
        self.assertIn('ريال مدريد', t)

    def test_var_is_written_in_arabic_even_attached_to_a_prefix(self):
        t, _ = B.latin_clean('الحكم لم يتدخل والVAR لم يعمل في اللعبة')
        self.assertNotIn('VAR', t)
        self.assertIn('والفار', t)

    def test_the_named_terms_are_translated_not_transliterated(self):
        for raw, want in (('لجائزة Globe Soccer لأفضل لاعب', 'غلوب سوكر'),
                          ('صحيفة MD نشرت الخبر', 'ماركا'),
                          ('موقع Okdiario قال', 'أوكدياريو')):
            t, _ = B.latin_clean(raw)
            self.assertIn(want, t, raw)
            self.assertFalse(B.LATIN_WORD.search(t), t)

    def test_an_unknown_tag_is_dropped_and_the_sentence_survives(self):
        t, kept = B.latin_clean('هدف رائع في الدقيقة 90 BBC')
        self.assertNotIn('BBC', t)
        self.assertEqual(kept, [])
        self.assertIn('هدف رائع', t)

    def test_a_name_the_source_gave_in_latin_is_kept(self):
        t, kept = B.latin_clean('هدف Cristiano الرائع في الدقيقة 90')
        self.assertIn('Cristiano', t)
        self.assertEqual(kept, ['Cristiano'])

    def test_headline_applies_the_cleaning(self):
        title = B.headline('رسميا | #UCL تعيين الحكم الألماني سفين يابلونسكي حكماً لمباراة آرسنال ضد ريال مدريد يوم الأربعاء .')
        self.assertTrue(title, 'the headline must survive the cleaning')
        self.assertFalse(B.LATIN_WORD.search(title), title)


class Bylines(unittest.TestCase):
    """a byline list, exact match, built from the channels' own posts.

    A rule cannot tell "جون كروس |" from "ريال مدريد | يفوز": dropping the first would cut the subject off the
    second. So the input is a list, every entry carries the channel and post it came from, and a head that is
    not in the list keeps its pipe.
    """

    def test_a_listed_byline_is_stripped(self):
        self.assertEqual(B.tidy('ميكيل ارتيتا | قلت للاعبين إنني لا أعلم ما إذا كنت سأظل على المقعد'),
                         'قلت للاعبين إنني لا أعلم ما إذا كنت سأظل على المقعد')

    def test_an_unlisted_name_keeps_its_pipe(self):
        text = 'محمد صلاح | سجل هدفا رائعا في الدوري المصري'
        self.assertEqual(B.tidy(text), text)

    def test_a_subject_before_a_pipe_is_never_stripped(self):
        text = 'ريال مدريد، يفوز على إشبيلية بثلاثية في الليغا'
        self.assertEqual(B.tidy(text), text)

    def test_every_entry_carries_its_evidence(self):
        doc = json.load(open(B.BYLINES_PATH, encoding='utf-8'))
        self.assertTrue(doc['bylines'])
        for row in doc['bylines']:
            self.assertTrue(row.get('key'))
            self.assertTrue(str(row.get('channel') or ''))
            self.assertTrue(str(row.get('post') or '').startswith('https://t.me/'))
            self.assertIn(row.get('kind'), ('byline', 'outlet', 'section'))

    def test_a_missing_list_is_an_empty_set_not_a_crash(self):
        self.assertEqual(B.load_bylines('/tmp/definitely-not-here.json'), frozenset())


class FeedLayerTests(unittest.TestCase):
    """Telegram alone held the screen up, so the build reads a second layer of outlet
    RSS desks. A feed headline is already a headline, a desk that fails is named rather than silent, and a desk
    that failed a run does not take its headlines off the screen with it."""

    def test_a_feed_headline_needs_no_sport_word(self):
        items, _ = B.build({}, NOW, feeds=[{
            'name': 'youm7_sport', 'publish': True,
            'rows': [('2026-12-06T20:00:00Z', 'الأهلى يفتقد جهود توفيق محمد 15 يوماً بسبب جزع الركبة',
                      'https://www.youm7.com/story/1')]}])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['source'], 'youm7_sport')
        self.assertEqual(items[0]['url'], 'https://www.youm7.com/story/1')

    def test_a_non_arabic_desk_publishes_nothing(self):
        items, _ = B.build({}, NOW, feeds=[{
            'name': 'kicker', 'publish': False,
            'rows': [('2026-12-06T20:00:00Z', 'Bayern gewinnt in Dortmund', 'https://x')]}])
        self.assertEqual(items, [])

    def test_a_mixed_feed_keeps_only_sport(self):
        rows = [('2026-12-06T20:00:00Z', 'غولدن غلوب 2027: الأوديسة يتصدر الترشيحات', 'u1'),
                ('2026-12-06T22:00:00Z', 'منتخب مصر يفوز على كولومبيا في كأس العالم', 'u2')]
        items, _ = B.build({}, NOW, feeds=[{'name': 'bbc_arabic_sport', 'publish': True,
                                            'filter_sport': True, 'rows': rows}])
        self.assertEqual([i['title_ar'] for i in items], ['منتخب مصر يفوز على كولومبيا في كأس العالم'])

    def test_a_dropped_feed_row_reports_the_reason_it_was_dropped(self):
        # Four paths in the feed loop dropped a row and recorded nothing, so a desk
        # whose loss came from the sport filter could only read "none inside the 360-minute display window".
        stats = {}
        B.build({}, NOW, stats=stats, feeds=[{
            'name': 'aljazeera_sport', 'publish': True, 'filter_sport': True,
            'rows': [('2026-12-01T20:00:00Z', 'منتخب مصر يفوز على كولومبيا في كأس العالم', 'u-old'),
                     ('2026-12-06T20:00:00Z', 'ارتفاع أسعار الذهب في مصر اليوم بعد قرار البنك', 'u-gold'),
                     ('2026-12-06T20:00:00Z', 'https://example.com/x', 'u-link'),
                     ('2026-12-06T20:00:00Z', 'الأهلي يلعب', 'u-short')]}])
        self.assertEqual(stats['reasons'],
                         {'outside_window': 1, 'not_sport': 1, 'not_news': 1, 'short_title': 1})
        self.assertEqual(stats['reasons_by_source'],
                         {'aljazeera_sport': {'outside_window': 1, 'not_sport': 1,
                                              'not_news': 1, 'short_title': 1}})

    def test_a_declared_sport_desk_does_not_have_to_prove_it_is_sport(self):
        # Site:aljazeera.net/sport cannot return anything but sport, and the strict
        # test was dropping 6 of its 12 in-window rows - every one of them football.
        rows = [('2026-12-06T20:00:00Z', 'غولدن غلوب 2027: الأوديسة يتصدر الترشيحات', 'u1')]
        items, _ = B.build({}, NOW, feeds=[{'name': 'aljazeera_sport', 'publish': True, 'filter_sport': True,
                                           'sport_desk': True, 'rows': rows}])
        self.assertEqual([i['source'] for i in items], ['aljazeera_sport'])

    def test_a_general_desk_still_proves_it_is_sport(self):
        rows = [('2026-12-06T20:00:00Z', 'غولدن غلوب 2027: الأوديسة يتصدر الترشيحات', 'u1')]
        stats = {}
        items, _ = B.build({}, NOW, stats=stats, feeds=[{'name': 'elwatannews', 'publish': True,
                                                         'filter_sport': True, 'rows': rows}])
        self.assertEqual(items, [])
        self.assertEqual(stats['reasons'], {'not_sport': 1})

    def test_a_european_club_is_a_sport_signal(self):
        # The club list held sixteen Egyptian clubs, so a Barcelona academy story read
        # as "not sport". The names come from headlines these desks actually served.
        for text in ('برشلونة يفتتح أكاديميته في دمشق',
                     'توتنهام يستعد للديربي بغيابات جديدة',
                     'ريال مدريد يجهز بديل المصابين'):
            self.assertTrue(B.is_sport(text, strict=True), text)

    def test_a_common_word_is_not_a_club(self):
        # the other half of the same rule: the words left out because they are ordinary Arabic in politics rows
        for text in ('الاتحاد الدولي للنقل الجوي يتوقع تراجع أرباح شركات الطيران',
                     'الرئيس: النصر قادم والاتحاد الأوروبي يتراجع'):
            self.assertFalse(B.is_sport(text, strict=True), text)

    def test_a_failed_source_keeps_its_headlines_on_screen(self):
        prev = [{'id': 'abc123', 'title_ar': 'خبر قديم من اليوم السابع', 'published_at': '2026-12-06T22:00:00Z',
                 'source': 'youm7_sport', 'url': 'u'}]
        items, _ = B.build({}, NOW, prev_items=prev, failed_sources=['youm7_sport'])
        self.assertEqual(len(items), 1)
        self.assertIn('carried_at', items[0])

    def test_a_live_source_still_carries_a_headline_inside_the_window(self):
        # This test used to assert the opposite - that only a failed source carried.
        # The ruling reversed it: a t.me preview holds about twenty posts, so a post leaves the preview while it
        # is still inside the six-hour window, and a source that answered perfectly would drop it. The depth is a
        # guarantee now, so a live source's old headline inside the window is carried and marked.
        prev = [{'id': 'abc123', 'title_ar': 'خبر قديم من اليوم السابع', 'published_at': '2026-12-06T22:00:00Z',
                 'source': 'youm7_sport', 'url': 'u'}]
        items, _ = B.build({}, NOW, prev_items=prev, failed_sources=[])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['id'], 'abc123')
        self.assertIn('carried_at', items[0])

    def test_a_carried_headline_outside_the_build_window_is_dropped(self):
        # 2026-12-10: the ladder can reach twenty-four hours, so "older than the display window" stopped
        # being a drop - a strip that cannot be filled takes the old line and marks it past_window. What is still
        # a drop is a line older than the build window itself.
        old_row = {'id': 'abc123', 'title_ar': 'خبر قديم من اليوم السابع', 'published_at': '2026-12-05T10:00:00Z',
                   'source': 'youm7_sport', 'url': 'u'}
        items, _ = B.build({}, NOW, prev_items=[old_row], failed_sources=['youm7_sport'])
        self.assertEqual(items, [])

    def test_a_carried_headline_inside_the_build_window_fills_an_empty_strip_and_says_its_age(self):
        # 2026-12-10: four and a half hours back, not eleven. The empty-window fallback reaches the build window,
        # so a line inside it is one the carry can put on a strip that would otherwise be blank, and past the fresh
        # window it carries its age.
        near = {'id': 'abc124', 'title_ar': 'خبر من اليوم السابع من أربع ساعات ونص',
                'published_at': '2026-12-06T17:00:00Z', 'source': 'youm7_sport', 'url': 'u'}
        stats = {}
        items, _ = B.build({}, NOW, prev_items=[near], failed_sources=['youm7_sport'], stats=stats)
        self.assertEqual([i['id'] for i in items], ['abc124'])
        self.assertEqual(stats['window']['minutes'], B.DISPLAY_WINDOW_EMPTY)
        self.assertTrue(stats['window']['empty_window'])
        self.assertTrue(items[0]['past_window'])
        self.assertTrue(items[0]['outside_fresh_window'])
        self.assertEqual(items[0]['age_minutes'], 270)

    def test_an_arabic_dated_feed_is_dated(self):
        xml = ('<rss><channel><item><title><![CDATA[الأهلي يفوز على الزمالك في الدوري]]></title>'
               '<link>https://www.youm7.com/story/9</link>'
               '<pubDate>الإثنين، 07 ديسمبر 2026 06:00 م</pubDate></item></channel></rss>')
        rows = B.parse_feed(xml, {'name': 'youm7_sport'})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], '2026-12-07T16:00:00Z')

    def test_a_google_news_row_from_another_desk_is_dropped(self):
        xml = ('<rss><channel>'
               '<item><title>عنوان من موقع تاني</title><link>u</link>'
               '<pubDate>Mon, 07 Dec 2026 15:00:00 GMT</pubDate>'
               '<source url="https://other.example">موقع تاني</source></item>'
               '<item><title>خبر كووورة</title><link>u2</link>'
               '<pubDate>Mon, 07 Dec 2026 14:00:00 GMT</pubDate>'
               '<source url="https://www.kooora.com">كووورة</source></item>'
               '</channel></rss>')
        rows = B.parse_feed(xml, {'name': 'kooora', 'host': 'kooora.com'})
        self.assertEqual([r[1] for r in rows], ['خبر كووورة'])

    def test_a_403_is_named_blocked_not_a_throttle(self):
        # This test used to assert the opposite - a 403 named a throttle - which is
        # the conflation the owner asked to end. Every measured jitter was a 429; a 403 is a refusal.
        import urllib.error
        err = urllib.error.HTTPError('https://news.google.com/rss', 403, 'Forbidden', {}, None)
        row = B.feed_failure(err)
        self.assertFalse(row['ok'])
        self.assertFalse(row['throttled'])
        self.assertTrue(row['blocked'])
        self.assertEqual(row['status_code'], 403)
        self.assertIn('blocked', row['error'])

    def test_a_429_is_named_a_throttle_and_not_blocked(self):
        import urllib.error
        row = B.feed_failure(urllib.error.HTTPError('https://x/rss', 429, 'Too Many', {}, None))
        self.assertTrue(row['throttled'])
        self.assertFalse(row.get('blocked'))
        self.assertEqual(row['status_code'], 429)

    def test_a_real_failure_is_not_called_a_throttle(self):
        row = B.feed_failure(ValueError('boom'))
        self.assertFalse(row['ok'])
        self.assertFalse(row['throttled'])
        self.assertIn('ValueError', row['error'])


class FilterSpelling(unittest.TestCase):
    """three separate defects behind one empty desk, each pinned to a real headline
    that the filter dropped on the live almasryalyoum feed at 03:54Z, or admitted when it should not have.

    They fail differently, so they are tested separately: the spelling fold (a word list that only works when
    the desk spells a word our way), the vocabulary (a result written as a club and a scoreline, with no word
    from SPORT in it at all), and the desk's query (a whole-newspaper feed read as if it were a sport desk).
    """

    # the real row: it writes دورى and الأهلى, while SPORT holds دوري and الأهلي
    MAQSURA = 'طوارئ فى مسار والأهلى قبل مواجهتهما المرتقبة فى دورى الكرة النسائية'

    def test_a_word_spelled_with_alef_maqsura_is_read(self):
        self.assertTrue(B.is_sport(self.MAQSURA, strict=True))

    def test_the_same_row_spelled_with_ya_still_reads(self):
        self.assertTrue(B.is_sport('طوارئ في مسار والأهلي قبل مواجهتهما المرتقبة في دوري الكرة النسائية',
                                   strict=True))

    def test_the_exclusion_list_is_folded_too(self):
        # the same bug in the other direction: a front page that writes اسعار without the hamza must still hit
        # the exclusion that holds أسعار
        self.assertIn(B._fold_ar('أسعار'), B._fold_ar('اسعار الذهب اليوم الثلاثاء'))

    def test_a_scoreline_result_with_no_sport_word_is_sport(self):
        # the real row, and it carries not one word from SPORT
        self.assertTrue(B.is_sport('فوز الأهلي على اسكو دي كارا 2-0', strict=True))

    def test_the_scoreline_pattern_does_not_read_a_date(self):
        self.assertIsNone(B.SCORELINE.search('2026-12-08'))
        self.assertFalse(B._scoreline('موعد الاجتماع يوم 2026-12-08 في مقر النادي'))

    def test_a_scoreline_needs_an_arabic_letter_in_the_line(self):
        # the live sky_sports row: a win-loss record and a football score are the same characters
        chargers = 'Chargers fire McDaniel as offensive coordinator after woeful 1-11 start'
        self.assertFalse(B._scoreline(chargers))
        self.assertFalse(B.is_sport(chargers, strict=True))
        # and the Arabic result the pattern was added for still reads
        self.assertTrue(B._scoreline('فوز الأهلي على اسكو دي كارا 2-0'))

    def test_a_version_is_not_a_scoreline(self):
        self.assertFalse(B._scoreline('الإصدار 4-5 من التطبيق متاح الآن'))

    def test_a_bank_that_shares_the_clubs_name_is_not_sport(self):
        self.assertFalse(B.is_sport('البنك الأهلي يعلن شهادات ادخار جديدة بفائدة 27%', strict=True))

    def test_a_street_that_shares_the_clubs_name_is_not_sport(self):
        # the one false positive the club list produced across all fifteen live desks: a shorouknews story
        # about Ismail Yassin's granddaughter, admitted by "شارع الزمالك"
        self.assertFalse(B.is_sport('حفيدة إسماعيل ياسين: جدي وفر حياة مرفهة لوالدي.. وكان عيد ميلاده بيقفل '
                                    'شارع الزمالك', strict=True))

    def test_a_club_alone_is_sport(self):
        self.assertTrue(B.is_sport('الزمالك يكشف سبب تأجيل ملف المدير الرياضي', strict=True))

    def test_the_almasryalyoum_desk_is_read_from_its_own_sport_section(self):
        # the desk used to be a Google query whose words had to name the sport, because the plain site: query read
        # the whole newspaper and every row was correctly dropped. It is a section page now: the section is the
        # filter and there is no query left to spell. filter_sport stays on, so a row that does not name the sport
        # is still dropped - measured 06:19Z, 12 rows from the page and the strict filter keeps them.
        src = [s for s in B.FEEDS if s['name'] == 'almasryalyoum'][0]
        self.assertEqual(src['url'], 'https://www.almasryalyoum.com/section/index/8')
        self.assertEqual(src.get('page_kind'), 'almasryalyoum')
        self.assertTrue(src.get('filter_sport'))


class TitleCap(unittest.TestCase):
    """six of the 64 lines on the strip ended in "...", and two of them stopped on a
    connector - مع, في, وهي - which is what reads as broken Arabic on a ticker. TITLE_MAX stays at 120; only
    where the cut lands changed. The fixtures are the real channel posts behind those lines, so a regression on
    the seventh line fails here first.
    """

    OFFSIDE = 'رافينيا سجل عددًا من الأهداف في الدوري هذا الموسم يعادل أو يتجاوز ما سجله 61 فريقًا من أصل 96 فريقًا في الدوريات الخمسة الكبرى في أوروبا.'
    AHMLY_CAIRO24 = 'القاهرة 24 :\n\nإصابة محمد عبيد حارس الأهلي مواليد 2009 بجذع في الرباط الخارجي للركبة خلال مشاركته في مران اليوم مع مستبعدي الفريق الأول بالنادي'
    AHMLY_ESSAM = 'عصام عبد الفتاح، رئيس لجنة الحكام:\n\nمحاول إعداد محمود وفا نفسيًا وعدم خسارته بعد الضغوط التي تعرض لها عقب مباراة الأهلي وسيراميكا.. واختيار التوقيت المناسب لعودته إلى إدارة مباريات الأهلي.'
    AHMLY_BOUMELLE = 'باتريس بوميل مدرب ساحل العاج وانجولا السابق:\n\nفي رأيي الأهلي هو المرشح الأول للتتويج بالكونفدرالية، بعدما فاز في المباراتين على ملعبه وخارج ملعبه.\n\nالأهلي هو نادي القرن، ولديه عدد كبير من البطولات، وفي أي مسابقة يشارك فيها تكون عينه دائمًا على الكأس.\n\nرهاني سيكون على النادي الأهلي للتتويج ببطولة الكونفدرالية الإفريقية.'
    MERCATO_FABREGAS = 'سيسك فابريغاس عن أرسنال وأرسين فينغر:\n\n"أكبر ندم في مسيرتي هو عدم الفوز بالبريميرليغ مع أرسنال، أقولها بوضوح وبصوت عالٍ بنسبة 100%."\n\n"أعتذر لفينغر إن كنت قد آذيته أو خيّبت أمله في لحظة ما، فأنا أعلم أن ذلك حدث. بفضله أنا هنا اليوم، لقد كان أفضل مُرشد يمكن أن أجده في حياتي ومسيرتي."'

    ALL = (OFFSIDE, AHMLY_CAIRO24, AHMLY_ESSAM, AHMLY_BOUMELLE, MERCATO_FABREGAS)

    def test_a_line_that_ended_on_mea_now_ends_on_its_last_complete_clause(self):
        self.assertTrue(B.headline(self.AHMLY_CAIRO24).endswith('مران اليوم...'))

    def test_a_line_that_ended_on_fi_now_ends_on_the_clause_boundary(self):
        self.assertTrue(B.headline(self.AHMLY_BOUMELLE).endswith('للتتويج بالكونفدرالية...'))

    def test_a_line_that_ended_on_wa_bi_sawt_now_ends_on_the_first_clause(self):
        self.assertTrue(B.headline(self.MERCATO_FABREGAS).endswith('مع أرسنال...'))

    def test_no_capped_line_ends_on_a_connector(self):
        for raw in self.ALL:
            line = B.headline(raw)
            if line.endswith('...'):
                self.assertNotIn(line[:-3].split()[-1], B.DANGLING, line)

    def test_no_capped_line_is_cut_in_the_middle_of_a_word(self):
        for raw in self.ALL:
            line = B.headline(raw)
            if line.endswith('...'):
                self.assertRegex(line[:-3], r'[\u0621-\u064a]$', line)

    def test_a_capped_line_still_fits_the_limit(self):
        for raw in self.ALL:
            self.assertLessEqual(len(B.headline(raw)), B.TITLE_MAX)

    def test_the_limit_did_not_move(self):
        # the fix is where the cut lands, not how far: a longer limit only moves the broken edge further along
        self.assertEqual(B.TITLE_MAX, 120)

    def test_a_short_title_is_untouched(self):
        self.assertEqual(B.cap_title('الأهلي يفوز على الزمالك 2-0'), 'الأهلي يفوز على الزمالك 2-0')

    def test_the_sixth_line_no_longer_ends_on_wehi(self):
        # its raw post had left the channel preview before it could be captured, so this is its own published
        # sentence with its own continuation: the cut must take the comma before وهي, not وهي
        text = ('محمد فارس: جمهور الأهلي بيحب لعيبته، وفي نفس الوقت هو أكتر جمهور ممكن يقسو على لعيبته، '
                'بس بحسبة عادلة جدًا، وهي كلام بيختلف من واحد للتاني في الكورة المصرية')
        self.assertTrue(B.cap_title(text).endswith('جدًا...'), B.cap_title(text))


class GeneralDeskSignal(unittest.TestCase):
    """a general desk publishes only when the line carries a positive sport signal,
    and the politics vocabulary is the second line rather than the first.

    The row that forced it is on the served strip: a Netanyahu headline about forming a cabinet, admitted by
    تشكيل, which is a line-up in a stadium and a cabinet in a palace. Escaping the exclusions is no longer
    enough for a general desk; naming a club, a competition, a player, a scoreline or a football action is.
    """

    NETANYAHU = 'نتنياهو: «أعداء إسرائيل» في طهران ينتظرون تشكيل الحكومة الجديدة'

    def test_the_netanyahu_line_is_not_sport(self):
        self.assertFalse(B.is_sport(self.NETANYAHU, strict=True))

    def test_a_cabinet_formation_is_not_a_line_up(self):
        self.assertFalse(B.is_sport('تشكيل الحكومة الجديدة ينتظر موافقة البرلمان غدا', strict=True))
        self.assertTrue(B.is_sport('تشكيل الأهلي المتوقع أمام الزمالك في قمة الدوري', strict=True))

    def test_a_club_and_a_football_action_still_publish(self):
        # the row that proved the new query works: a club name and إيقاف, nothing else
        self.assertTrue(B.is_sport('فيفا يصدم الزمالك بإيقاف قيد جديد', strict=True))

    def test_a_politics_word_does_not_kill_a_club_row(self):
        # طلائع الجيش is a club; الجيش is an army. The club outranks the backstop.
        self.assertTrue(B.is_sport('طلائع الجيش يفوز على الأهلي في الدوري', strict=True))

    def test_a_committee_being_formed_is_not_a_line_up(self):
        # تشكيل on its own is not a positive signal - it is a line-up in a stadium and a committee in a ministry
        # - and this line names no club, no competition, no player and no score, with no politics word to help
        self.assertFalse(B.is_sport('تشكيل لجنة لتقصي الحقائق بشأن أزمة الكهرباء', strict=True))

    def test_the_politics_backstop_catches_a_line_with_a_football_word(self):
        # a security story that carries a pitch word and names no club and no competition: the positive signal
        # would let it through on مباراة, so this is the row the backstop exists for
        self.assertFalse(B.is_sport('قوات الأمن تعتقل مشجعين قبل مباراة', strict=True))
        # and the same line with a club in it is a football story again
        self.assertTrue(B.is_sport('قوات الأمن تعتقل مشجعين قبل مباراة الأهلي', strict=True))

    def test_a_general_row_with_no_positive_signal_is_not_sport(self):
        self.assertFalse(B.is_sport('مصادر تكشف تفاصيل جديدة عن أزمة الكهرباء في المحافظات', strict=True))

    def test_a_match_report_carries_its_own_signal(self):
        self.assertTrue(B.is_sport('الحكم يلغي هدفا قاتلا في الوقت بدل الضائع', strict=True))

    def test_the_desk_that_refused_us_is_off_the_list_and_written_down(self):
        # the UA was measured as the door - no UA, Python-urllib and curl got 200, Chrome and
        # Googlebot got 403. the 403 stood on every path for two days, so the desk is out of
        # FEEDS. The record is what keeps it from becoming a rumour, and one line brings it back.
        names = [f['name'] for f in B.FEEDS]
        self.assertNotIn('alaraby_sport', names)
        self.assertIn('alaraby_sport', [r['name'] for r in B.DESKS_REMOVED])
        self.assertIn('bbc_arabic_sport', [r['name'] for r in B.DESKS_REMOVED])
        self.assertNotIn('bbc_arabic_sport', names)


class HashtagIsATag(unittest.TestCase):
    """a post whose only line is a tag published the tag as the news.

    The measured shape, from PSG_Arabic_3 on 2026-12-08: the caption opens with
    "#_لويس_انريكي_عن_سافونوف_______ | #PSG" and the answer the manager gave sits after the pipe. tidy() turns
    the underscores into spaces, so the tag stops looking like a tag, headline() strips the bare '#', and the
    strip carried "لويس انريكي عن سافونوف" - 22 characters of label - while the sentence that says something was
    dropped.
    """

    CAPTION = ('🎙🇪🇸 #_لويس_انريكي_عن_سافونوف_______ | #PSG🔵🔴‌‏ ‏💬-لقد تحسّن كثيرًا في جوانب مهمة من '
               'لعبنا، ونحن نعمل على ذلك كل يوم.')

    def test_the_tag_is_gone_before_the_underscores_are_joined(self):
        self.assertNotIn('لويس انريكي عن سافونوف |', B.clean(self.CAPTION))
        self.assertNotIn('#', B.clean(self.CAPTION))

    def test_the_headline_is_the_sentence_and_not_the_tag(self):
        head = B.headline(B.clean(self.CAPTION))
        self.assertTrue(head.startswith('لقد تحسّن'), head)
        self.assertGreater(len(head), 40)

    def test_the_body_carries_the_whole_post(self):
        body = B.body_text(self.CAPTION)
        self.assertIn('لقد تحسّن كثيرًا في جوانب مهمة من لعبنا', body)
        self.assertIn('ونحن نعمل على ذلك كل يوم', body)

    def test_a_post_that_is_only_a_tag_has_no_headline(self):
        # and that is the honest answer: the words are a label, so the line has nothing to say. The picture the
        # post carries is a different job, and inventing a headline from a tag is not it.
        self.assertEqual(B.headline(B.clean('#_الاهلي_______ | #RMA')), '')


class BodyIsThePost(unittest.TestCase):
    """the body is what the post said, and nothing the channel decorates it with.

    The measured shape, from PSG_Arabic_3 and RealMadrIdArabic18 on 2026-12-08: the caption opens with an emoji,
    a bullet dash and a tag, and closes with the channel's own signature ("@PSG_Arabic_3" between two rules). A
    reader handed that as the story is handed the layout instead.
    """

    def test_the_body_opens_at_the_first_word(self):
        body = B.body_text('⏰ - #_جدول_أعمال_الفريق_اليوم | #RMA - 🔴 حصة تدريبية في فالديبيباس عند الساعة 1:00.',
                           'RealMadrIdArabic18')
        self.assertTrue(body.startswith('حصة تدريبية'), body)

    def test_the_channel_signature_is_not_part_of_the_story(self):
        body = B.body_text('لقد تحسّن كثيرًا في جوانب مهمة من لعبنا. 🔵•••★ @PSG_Arabic_3 ★•••⚪ ━ ━ ━ ━ ━ ━',
                           'PSG_Arabic_3')
        self.assertNotIn('@PSG_Arabic_3', body)
        self.assertNotIn('━', body)
        self.assertTrue(body.endswith('لعبنا.'), body)

    def test_a_bullet_dash_inside_the_post_is_glue_not_a_hyphen(self):
        body = B.body_text('لقد تحسّن كثيرًا في جوانب مهمة من لعبنا. -أنا سعيد جدًا.', 'PSG_Arabic_3')
        self.assertIn('لعبنا. أنا سعيد', body)
        self.assertNotIn('-أنا', body)

    def test_a_scoreline_keeps_its_hyphen(self):
        body = B.body_text('انتهت المباراة 3-1 بعد هدف في الدقيقة 90+2.', 'x')
        self.assertIn('3-1', body)


class GraphicLineup(unittest.TestCase):
    """the caption points at a picture and the picture holds the news.

    The Arabic names come from the app's own map (player_names_ar.json), never from a transliteration: a name
    the map does not carry is served exactly as the graphic spelled it.
    """

    NAMES = {'Eric Garcia': {'ar': 'إريك جارسيا'}, 'Jules Kounde': {'ar': 'جوليس كوندي'},
             'Luis Garcia': {'ar': 'لويس جارسيا'}}

    def test_the_map_is_used_for_the_name_it_carries(self):
        self.assertEqual(B.player_ar('Eric Garcia', self.NAMES), 'إريك جارسيا')

    def test_the_accent_the_graphic_drops_still_matches(self):
        self.assertEqual(B.player_ar('Koundé', self.NAMES), 'جوليس كوندي')

    def test_an_unknown_name_is_served_as_the_graphic_spelled_it(self):
        self.assertEqual(B.player_ar('Nobody Here', self.NAMES), 'Nobody Here')

    def test_two_players_with_one_surname_keep_the_latin(self):
        self.assertEqual(B.player_ar('Garcia', self.NAMES), 'Garcia')

    def test_the_emoji_are_not_the_picture(self):
        html = ("<i style=\"background-image:url('//telegram.org/img/emoji/40/AAA.png')\"></i>"
                "<a style=\"background-image:url('https://cdn4.telesco.pe/file/photo.jpg')\"></a>")
        self.assertEqual(B.post_image_url(html), 'https://cdn4.telesco.pe/file/photo.jpg')

    def test_no_tesseract_is_a_quiet_no_op_and_not_a_failure(self):
        counter, old = {}, B.TESS
        B.TESS = None
        try:
            self.assertEqual(B.graphic_lineup('mercato077/1', {}, counter, reads_path=_reads_path()), [])
        finally:
            B.TESS = old
        self.assertEqual(counter.get('skipped_no_tool'), 1)
        self.assertEqual(counter.get('attempted', 0), 0)


class FixtureRowIsNotNews(unittest.TestCase):
    """"مباراة X و Y" is a match page, not a headline, and it was on the strip."""

    def test_the_match_page_title_is_dropped(self):
        for title in ('مباراة كارتاخينا و اشبيلية', 'مباراة ريوس ديبورتيو و ريال سوسيداد',
                      'مباراة سانت اندرو و فالنسيا'):
            self.assertTrue(B.is_fixture_row(title), title)

    def test_a_headline_that_mentions_a_match_is_kept(self):
        for title in ('برشلونة ضد الاندية الإنجليزية داخل ارضه: 38 مباراة',
                      'مفاضلة بين محمود بسيونى ومعروف وناجى لإدارة مباراة الزمالك وبيراميدز',
                      'مباراة الأهلي والزمالك تنتهي بفوز الأحمر'):
            self.assertFalse(B.is_fixture_row(title), title)


class LeftoverNameCard(unittest.TestCase):
    """the channel's name card survives the tag and Latin strips as a bare "ال"."""

    POST = ('• 🚨 🚨 #بــرنــامــج °» الـ CHTV 📰 - يُعد مايكل أوليسي الصفقة التي يحلم بها ريال مدريد.')

    def test_the_leftover_is_not_part_of_the_headline(self):
        head = B.headline(B.clean(self.POST))
        self.assertTrue(head.startswith('يُعد'), head)

    def test_a_word_that_starts_with_al_is_untouched(self):
        head = B.headline(B.clean('الزمالك يعلن جدول أعمال الجمعية العمومية'))
        self.assertTrue(head.startswith('الزمالك'), head)

    # The same name card leaves the outlet in front of the story in two more
    # shapes - "ال:" (AS:) and "الاس،" (AS،). Measured on the served file at 09:10:30Z: 3 of 117 lines began
    # that way, and removing it emptied none of them.
    def test_the_outlet_before_a_colon_is_not_the_headline(self):
        head = B.headline(B.clean('ال: برناردو سيلفا… تعويذة مورينيو المفقودة'))
        self.assertTrue(head.startswith('برناردو'), head)

    def test_the_outlet_before_a_comma_is_not_the_headline(self):
        head = B.headline(B.clean('الاس، برناردو سيلفا… تعويذة مورينيو المفقودة!'))
        self.assertTrue(head.startswith('برناردو'), head)

    def test_a_word_that_only_starts_like_the_outlet_is_untouched(self):
        for text in ('الاسطورة يعود للتدريبات', 'الأسطورة يعود للتدريبات', 'اسبانيا تعلن قائمتها'):
            head = B.headline(B.clean(text))
            self.assertTrue(head.startswith(text.split()[0]), (text, head))


class GraphicMustBeALineup(unittest.TestCase):
    """a table graphic carries names too, and the reader called it a lineup.

    Measured on the first served build that carried c16 (08:34:55Z): attempted 6, too_few 5, and the sixth gave
    24 names, 0 shirt numbers and 1 Arabic name - a table, read as a lineup. The real lineup that day gave 19
    names, 9 numbers and 14 mapped names, so the guard sits between the two.
    """

    def _run(self, players):
        old = (B.graphic_players, B.TESS, B._graphic_tools, B.get, B.post_image_url, B.get_bytes)
        B.graphic_players = lambda path, names, workdir=None: players
        B.TESS = '/usr/bin/tesseract'
        B._graphic_tools = lambda: (object, object)
        B.get = lambda url: 'embed'
        B.post_image_url = lambda html: 'https://example.invalid/p.jpg'
        B.get_bytes = lambda url: b''
        try:
            # 2026-12-10: the read is kept in a file of the test's own. It used to go to pipeline/graphic_reads.json,
            # which is how a `chan/1` row with an example.invalid picture reached the published file on main.
            self.reads_path = os.path.join(tempfile.mkdtemp(), 'reads.json')
            return B.graphic_lineup('chan/1', {}, {}, reads_path=self.reads_path)
        finally:
            (B.graphic_players, B.TESS, B._graphic_tools, B.get, B.post_image_url, B.get_bytes) = old

    def test_the_read_is_kept_in_the_file_it_was_given(self):
        # the redirection must not be a way of not writing at all: the read still lands, in the test's own file
        self._run([{'num': 5, 'latin': 'Eric Garcia', 'ar': 'إريك جارسيا'}])
        doc = json.load(open(self.reads_path, encoding='utf-8'))
        self.assertEqual([r['post'] for r in doc['reads']], ['chan/1'])

    def test_a_table_of_names_is_not_published_as_a_lineup(self):
        table = [{'num': None, 'latin': 'Name %d' % i, 'ar': 'Name %d' % i} for i in range(24)]
        table[0]['ar'] = 'اسم'
        self.assertEqual(self._run(table), [])

    def test_the_real_lineup_is_published(self):
        real = [{'num': 5, 'latin': 'Eric Garcia', 'ar': 'إريك جارسيا'},
                {'num': 23, 'latin': 'Kounde', 'ar': 'جوليس كوندي'},
                {'num': 6, 'latin': 'Gavi', 'ar': 'جافي'},
                {'num': 17, 'latin': 'Gordon', 'ar': 'غوردون'},
                {'num': 30, 'latin': "O'Reilly", 'ar': 'نيكو أوريلي'},
                {'num': 42, 'latin': 'Semenyo', 'ar': 'أنطوان سيمنيو'}]
        lines = self._run(real)
        self.assertEqual(len(lines), 6)
        self.assertIn('إريك جارسيا (5)', lines[0])


class LineupBelongsToTheTeamInTheTitle(unittest.TestCase):
    """«01382b634042» was published as «تشكيلة ريال مدريد» with seven Arsenal players
    in it, because the reader read the whole picture and that picture prints both teams.

    The picture is split at the midline, the half is picked by the header and by the squads themselves, and a name
    from the other team cannot reach the line. The picture in fixtures/ is the real one off the post.
    """

    TITLE = 'ماركا، التشكيلة المتوقعة ل ريال مدريد ضد ارسنال اليوم'
    IMAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'marca_two_teams.jpg')

    def test_the_team_after_the_lam_is_the_owner(self):
        owner, other = B.lineup_owner(self.TITLE)
        self.assertEqual(owner.get('cid'), 'ys:8633')
        self.assertEqual(other.get('cid'), 'ys:9825')

    def test_a_caption_that_names_no_team_is_not_attributed(self):
        self.assertEqual(B.graphic_lineup_by_team('x.jpg', 'هدف رائع في الدقيقة 90', tempfile.mkdtemp()), {})

    def test_the_two_team_picture_gives_the_team_the_title_names(self):
        if not shutil.which('tesseract'):
            self.skipTest('no tesseract on this machine')
        with open(self.IMAGE, 'rb') as f:
            data = f.read()
        old = (B.get, B.post_image_url, B.get_bytes)
        B.get = lambda url: 'embed'
        B.post_image_url = lambda html: 'https://example.invalid/p.jpg'
        B.get_bytes = lambda url: data
        try:
            lineup = B.graphic_lineup('RealMadridWorldHD/73191', B.load_names_ar(), {}, caption=self.TITLE, reads_path=_reads_path())
        finally:
            (B.get, B.post_image_url, B.get_bytes) = old
        self.assertEqual(getattr(lineup, 'team', None), 'ys:8633')
        arsenal = {p.get('name_ar') for p in B.load_team_roster({'cid': 'ys:9825', 'fotmob_ids': []})}
        roster = {p.get('name_ar') for p in B.load_team_roster({'cid': 'ys:8633', 'fotmob_ids': []})}
        bare = [re.sub(r' \(\d+\)$', '', n) for n in lineup]
        # 2026-12-10: this used to name four players outright, and the ticker went red and skipped its build twice
        # in one afternoon when the table behind those spellings was rewritten - a player's spelling is data that
        # the lane regenerates, not behaviour. What the picture has to prove is that it gives the team the title
        # names, in Arabic, and that every name it publishes is one that team's own block carries. The comparison is
        # against the block read at run time, so a rewritten table moves both sides together instead of turning the
        # suite red.
        self.assertTrue(roster, 'the team block for ys:8633 carries no names: nothing to compare against')
        # all eleven, not the seven the plain read finds: a short read is a failure and not a quiet short lineup
        self.assertEqual(len(lineup), 11, list(lineup))
        self.assertEqual([n for n in bare if n not in roster], [], 'a name the team block does not carry')
        self.assertEqual([n for n in bare if n in arsenal], [])
        for name in lineup:
            self.assertIsNone(re.search(r'[A-Za-z]', name), name)

    def test_a_picture_the_squad_filter_read_nothing_on_says_so(self):
        # 2026-12-10: measured on the served file at 11:57Z - 8 of the 10 pictures that reached the team path came
        # back with count 0 and no reason, so the row shipped as an ordinary post. An empty read is a refusal, and
        # a refusal carries the words for it.
        verdict = B._lineup_verdict([], 'ys:189639')
        self.assertTrue(verdict['blocked'])
        self.assertEqual(verdict['reason'], B.GRAPHIC_ABSENT_NONE)
        self.assertEqual(verdict['count'], 0)
        self.assertEqual(verdict['read'], [])

    def test_the_names_a_blocked_team_read_did_find_are_stored(self):
        # the record used to write `read_ar: []` by hand on this path, so a diagnosis read "read nothing" for a
        # branch that never stored what it read. A short read also says so now, with the count in the sentence.
        short = [{'ar': 'جولر', 'num': '5'}, {'ar': 'تشواميني', 'num': '14'}]
        verdict = B._lineup_verdict(short, 'ys:8633')
        self.assertTrue(verdict['blocked'])
        self.assertEqual(verdict['reason'], B.GRAPHIC_ABSENT_SHORT % (2, B.GRAPHIC_ROSTER_MIN))
        self.assertIn('2', verdict['reason'])
        self.assertNotEqual(verdict['reason'], B.GRAPHIC_ABSENT_NONE)
        self.assertEqual(verdict['read'], ['جولر', 'تشواميني'])

    def test_a_latin_name_takes_the_whole_lineup(self):
        out = B._no_latin(['إريك جارسيا (5)', 'Timber'])
        self.assertEqual(list(out), [])
        self.assertEqual(out.reason, B.GRAPHIC_ABSENT_LATIN)
        keep = ['إريك جارسيا (5)', 'جوليس كوندي (23)']
        self.assertEqual(list(B._no_latin(keep)), keep)

    def test_the_caption_is_the_gate(self):
        self.assertTrue(B.lineup_caption('ماركا، التشكيلة المتوقعة ل ريال مدريد اليوم'))
        self.assertTrue(B.lineup_caption('Real Madrid predicted lineup'))
        self.assertTrue(B.lineup_caption('قائمة: رافينيا، رودري، كوبارسي، إريك جارسيا، جوان جارسيا، جيرارد مارتن'))
        self.assertFalse(B.lineup_caption('هدف رائع في الدقيقة 90 لمبابي'))

    def test_a_lineup_with_no_team_is_withdrawn_and_freed_to_be_read_again(self):
        carried = [{'id': 'x1', 'lineup_ar': ['تيمبر', 'رايس'], 'graphic_retry_at': '2026-12-09T08:00:00Z',
                    'body_ar': 'نص الخبر - التشكيلة المتوقعة من الرسم: تيمبر، رايس'}]
        self.assertEqual(B.withdraw_unattributed_lineups(carried), 1)
        self.assertNotIn('lineup_ar', carried[0])
        self.assertNotIn('graphic_retry_at', carried[0])
        self.assertEqual(carried[0]['body_ar'], 'نص الخبر')

    def test_a_lineup_that_names_its_team_is_left_alone(self):
        carried = [{'id': 'x2', 'lineup_ar': ['تيبو كورتوا (1)'], 'lineup_team': 'ys:8633',
                    'body_ar': 'نص - التشكيلة من الرسم: تيبو كورتوا (1)'}]
        self.assertEqual(B.withdraw_unattributed_lineups(carried), 0)
        self.assertEqual(carried[0]['lineup_ar'], ['تيبو كورتوا (1)'])


class TheFileIsBoundedByItsWindowNotByACap(unittest.TestCase):
    """«مفيش سقف. مش سقف رقمي» - any cap, two lines or two hundred, is the same defect
    as the list being cut, in a different haircut. What bounds the file is the freshness window.

    A cap did stand in this build for one cycle and was inert: it read `items_display` off the feed config, and
    that field is not a limit - the served row's `items_display` is `screen_counts(items, now)`, the number of a
    desk's lines on the file that ships inside the window. Measured on the served file at 12:50Z: yallakora 47
    lines in the log while its row read 13.
    """

    NOW = B.dt.datetime(2026, 12, 9, 12, 0, tzinfo=B.dt.timezone.utc)
    CLUBS = ('خيتافي', 'برشلونة', 'إشبيلية', 'فالنسيا', 'ريال سوسيداد', 'بلباو', 'فياريال')

    def test_a_desk_with_forty_seven_lines_keeps_forty_seven(self):
        # a distinct minute in every line, because a number that disagrees is a different story to the dedupe:
        # the point here is that nothing caps a desk, not that the dedupe is quiet
        rows = [('2026-12-09T11:%02d:00Z' % (5 + i),
                 'ريال مدريد يسجل هدفه في الدقيقة %d أمام خيتافي بالدوري الإسباني' % (i + 1),
                 'http://x/%d' % i) for i in range(47)]
        feeds = [{'name': 'capdesk', 'publish': True, 'rows': rows}]
        items, log = B.build({}, self.NOW, feeds=feeds, stats={})
        self.assertEqual(sum(1 for it in items if it['source'] == 'capdesk'), 47)
        self.assertEqual(sum(1 for l in log if l['channel'] == 'capdesk'), 47)

    def test_there_is_no_cap_function_to_reach_for(self):
        self.assertFalse(hasattr(B, 'cap_by_display'))

    def test_a_closed_desk_is_a_state_not_a_date_field(self):
        # Closed_since came out. 0 of the 16 served rows carried it and nothing read
        # it; the row already says what the desk is doing in `state`, and `state_ar` is what the screen prints.
        row = B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2},
                                {'ok': True, 'items_display': 0, 'newest_display': '2026-12-09T05:40:00Z'})
        self.assertNotIn('closed_since', row)
        self.assertEqual(row['state'], 'stale')


class VideoDropsAreCounted(unittest.TestCase):
    """A post dropped as a video said so in `videos_dropped` and nowhere else.

    Measured 2026-12-09 over 20 builds: ml3bcom1 carried 20 posts a build, all 20 dropped as videos, and
    `reasons_by_source` held no row for the channel at all - twenty posts a build leaving in silence, and no
    line anywhere saying why.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def test_a_channel_video_post_is_counted_as_a_reason(self):
        stats = {}
        items, _ = B.build({'chan': [('2026-12-09T14:30:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري',
                                      'p1', True)]}, self.NOW, stats=stats, videos={})
        self.assertEqual(items, [])
        self.assertEqual(stats['reasons'], {'video': 1})
        self.assertEqual(stats['reasons_by_source'], {'chan': {'video': 1}})

    def test_a_feed_row_with_a_video_enclosure_is_counted_as_a_reason(self):
        stats = {}
        items, _ = B.build({}, self.NOW, stats=stats, videos={}, feeds=[{
            'name': 'youm7_sport', 'publish': True,
            'rows': [('2026-12-09T14:30:00Z', 'الأهلى يفتقد جهود توفيق محمد 15 يوماً بسبب جزع الركبة',
                      'u1', True)]}])
        self.assertEqual(items, [])
        self.assertEqual(stats['reasons_by_source'], {'youm7_sport': {'video': 1}})

    def test_a_carried_item_dropped_as_a_video_is_counted_as_a_reason(self):
        stats = {}
        B.count_carried_video_drops(stats, {'chan': 3, 'other': 1})
        self.assertEqual(stats['reasons_by_source'], {'chan': {'video': 3}, 'other': {'video': 1}})

    def test_the_served_row_names_a_video_drop_in_words(self):
        self.assertEqual(B.DROP_LABELS['video'], 'dropped as a video post')


class AQuietDeskIsNotAStoppedDesk(unittest.TestCase):
    """`stale` used to mean "nothing of this desk is on the screen", which is not the same as "the desk stopped".

    Measured 2026-12-09 15:02Z: aljazeera_sport kept 9 rows, its newest row on the wire was 442 minutes old, and
    its own median gap between posts was 64 minutes - so it really had stopped, 442 against 193. A desk that
    posts every three hours would have read `stale` after two hours under the old rule while publishing exactly
    as usual. The rhythm is measured from the source's own rows, and "cannot measure" is its own state.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def stamp(self, min_ago):
        return (self.NOW - B.dt.timedelta(minutes=min_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')

    def desk(self, cadence_min, newest_min_ago, rows=6):
        return {'ok': True, 'publish': True, 'items_kept': rows, 'items_display': 0,
                'newest': self.stamp(newest_min_ago),
                'entered': [{'id': 'p%d' % i, 'published_at': self.stamp(newest_min_ago + i * cadence_min)}
                            for i in range(rows)]}

    def health(self, name, row):
        feeds = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                 for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}
        feeds[name] = row
        return B.source_health_block(self.NOW, {}, feeds, [], {}, {}, {}, None)

    def test_the_cadence_is_the_median_gap_of_the_source_rows(self):
        self.assertEqual(B.source_cadence_minutes(self.desk(180, 30)), 180)
        self.assertEqual(B.source_cadence_minutes(self.desk(10, 5, rows=4)), 10)

    def test_too_few_rows_is_not_a_cadence(self):
        self.assertIsNone(B.source_cadence_minutes(self.desk(60, 10, rows=B.CADENCE_MIN_ROWS - 1)))
        self.assertIsNone(B.source_cadence_minutes({}))
        self.assertIsNone(B.source_cadence_minutes({'entered': [{'published_at': 'not-a-date'}] * 5}))

    def test_a_desk_inside_its_own_rhythm_is_quiet_on_display_and_not_stale(self):
        block = self.health('almountakhab', self.desk(180, 200))
        self.assertEqual([r['name'] for r in block['stale']], [])
        self.assertEqual([r['name'] for r in block['quiet_on_display']], ['almountakhab'])
        row = [r for r in block['not_read'] if r['name'] == 'almountakhab'][0]
        self.assertEqual(row['state'], 'quiet_on_display')
        self.assertEqual(B.STATE_AR['quiet_on_display'], 'المصدر بينشر، ومفيش منّه سطر جوّه نافذة العرض')
        self.assertTrue(block['ok'], 'a quiet desk is accounted for')

    def test_a_desk_far_past_its_own_rhythm_is_stale(self):
        # 442 minutes against a 64-minute rhythm is 6.8x: the measured shape of aljazeera_sport on 2026-12-09
        block = self.health('aljazeera_sport', self.desk(64.5, 442.3, rows=9))
        self.assertEqual([r['name'] for r in block['stale']], ['aljazeera_sport'])
        self.assertEqual([r['name'] for r in block['quiet_on_display']], [])

    def test_a_line_inside_the_display_window_is_never_stale(self):
        # measured 2026-12-09 on filgoal: it posts every 8 minutes and its newest line was 43 minutes old, so
        # 3x its rhythm is 24 minutes - inside the window the screen shows. A line that is on the screen cannot
        # also be reported as a desk that stopped.
        block = self.health('filgoal', self.desk(8, 43, rows=8))
        self.assertEqual([r['name'] for r in block['stale']], [])
        self.assertEqual([r['name'] for r in block['quiet_on_display']], ['filgoal'])
        block = self.health('filgoal', self.desk(5, B.display_minutes() - 5, rows=8))
        self.assertEqual([r['name'] for r in block['stale']], [])

    def test_the_floor_is_the_display_window_itself(self):
        # one number, not two: the threshold a slow desk has to pass is the window the screen shows.
        self.assertEqual(B.display_minutes(), B.DISPLAY_MINUTES)
        block = self.health('almountakhab', self.desk(B.display_minutes(), B.display_minutes() + 1, rows=6))
        self.assertEqual([r['name'] for r in block['quiet_on_display']], ['almountakhab'])
        block = self.health('almountakhab', self.desk(1, B.display_minutes() + 30, rows=6))
        self.assertEqual([r['name'] for r in block['stale']], ['almountakhab'])

    def test_no_measurable_rhythm_is_cadence_unknown_not_stale(self):
        block = self.health('shorouknews', self.desk(60, 400, rows=2))
        self.assertEqual([r['name'] for r in block['stale']], [])
        self.assertEqual([r['name'] for r in block['cadence_unknown']], ['shorouknews'])
        row = [r for r in block['not_read'] if r['name'] == 'shorouknews'][0]
        self.assertEqual(row['state'], 'cadence_unknown')
        self.assertIn('cadence_unknown', B.STATE_AR)
        self.assertTrue(block['ok'], 'not knowing the rhythm is not a fault')


class AQuietChannelIsNamedAsSilent(unittest.TestCase):
    """A channel that stops posting says nothing, and no other row would report the hole.

    Measured 2026-12-09: twelve channels carried 54 of the build's items, so a channel going quiet is a coverage
    loss that only the channel itself can show. The counters are the page's own - how many posts in 24h, and when
    the last one was - not what survived the filters.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def block(self, name, row):
        feeds = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                 for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}
        return B.source_health_block(self.NOW, {name: row}, feeds, [], {}, {}, {}, None)

    def test_a_channel_silent_for_six_hours_is_its_own_state(self):
        block = self.block('magicoo3', {'ok': True, 'posts': 12, 'yielded': True, 'posts_24h': 0,
                                        'last_post_at': '2026-12-09T07:00:00Z'})
        self.assertEqual([r['name'] for r in block['channel_silent']], ['magicoo3'])
        self.assertEqual(block['channel_silent'][0]['last_post_at'], '2026-12-09T07:00:00Z')
        self.assertEqual(block['degraded_counts']['channel_silent'], 1)
        self.assertEqual(B.STATE_AR['channel_silent'], 'القناة ساكتة من ٦ ساعات أو أكتر')

    def test_a_channel_that_posted_an_hour_ago_is_not_silent(self):
        block = self.block('magicoo3', {'ok': True, 'posts': 12, 'yielded': True, 'posts_24h': 3,
                                        'last_post_at': '2026-12-09T14:00:00Z'})
        self.assertEqual(block['channel_silent'], [])

    def test_a_channel_quiet_for_two_days_is_paused_by_the_clock(self):
        # 2026-12-09: the pause is the threshold, not a list somebody edits, and it lifts itself.
        block = self.block('AlwanSports', {'ok': True, 'posts': 5, 'yielded': True, 'posts_24h': 0,
                                           'last_post_at': '2026-11-29T04:00:00Z'})
        self.assertEqual([r['name'] for r in block['paused']], ['AlwanSports'])
        self.assertEqual([r['name'] for r in block['channel_silent']], [])
        self.assertEqual(block['degraded_counts']['paused'], 1)
        self.assertGreaterEqual(block['paused'][0]['silent_hours'], B.CHANNEL_PAUSE_HOURS)
        self.assertEqual(B.STATE_AR['paused'], 'القناة ساكتة ٤٨ ساعة — متوقفة لحد أول بوست جديد')

    def test_a_paused_channel_comes_back_on_its_own_with_a_new_post(self):
        block = self.block('AlwanSports', {'ok': True, 'posts': 5, 'yielded': True, 'posts_24h': 2,
                                           'last_post_at': '2026-12-09T14:30:00Z'})
        self.assertEqual(block['paused'], [])
        self.assertEqual(block['channel_silent'], [])

    def test_sixteen_hours_is_silent_and_not_paused(self):
        block = self.block('d_s29', {'ok': True, 'posts': 19, 'yielded': True, 'posts_24h': 11,
                                     'last_post_at': '2026-12-08T23:18:00Z'})
        self.assertEqual([r['name'] for r in block['channel_silent']], ['d_s29'])
        self.assertEqual(block['paused'], [])

    def test_a_preview_off_channel_is_not_called_silent(self):
        block = self.block('Satellite2024', {'ok': True, 'posts': 0, 'preview_off': True, 'posts_24h': 0})
        self.assertEqual(block['channel_silent'], [])


class AMirrorOnlyDeskIsExcludedNotStopped(unittest.TestCase):
    """A desk whose every row was a mirror link is excluded, and the block says so in one line.

    Measured 2026-12-09: after the mirror exclusion, eight declared desks would have kept zero items, and under
    the old reading they would have shown as `empty` and then `stale` - the same "the desk stopped" claim the
    file is not entitled to make about a desk it simply does not publish.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def block(self, name, row):
        feeds = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                 for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}
        feeds[name] = row
        return B.source_health_block(self.NOW, {}, feeds, [], {}, {}, {}, None)

    def test_a_mirror_only_desk_is_its_own_list_and_not_failed(self):
        block = self.block('filgoal', {'ok': True, 'items_kept': 0, 'items_display': 0, 'mirror_only': 5})
        self.assertEqual([r['name'] for r in block['mirror_only']], ['filgoal'])
        self.assertEqual(block['mirror_only'][0]['mirror_rows'], 5)
        self.assertEqual([r['name'] for r in block['stale']], [])
        self.assertEqual([r['name'] for r in block['failed']], [])
        self.assertEqual([r['name'] for r in block['not_read']], [])
        self.assertEqual(block['mirror_only_note'], '1 ديسكات مصدرها مرايا بس — مستثناة')
        self.assertTrue(block['ok'], 'an excluded desk is accounted for, not a fault')
        # accounted for is not the same as healthy: the block says degraded, and the desk is named as unable to
        # publish with the reason on it
        self.assertTrue(block['degraded'])
        self.assertEqual(block['degraded_counts']['not_publishable'], 1)
        self.assertEqual(block['mirror_only'][0]['state'], 'not_publishable')
        self.assertTrue(block['mirror_only'][0]['reason'])
        self.assertEqual(B.STATE_AR['not_publishable'], B.NOT_PUBLISHABLE_AR)

    def test_a_desk_with_a_published_row_is_not_mirror_only(self):
        block = self.block('filgoal', {'ok': True, 'items_kept': 3, 'items_display': 1, 'mirror_only': 2})
        self.assertEqual(block['mirror_only'], [])
        self.assertEqual(block['mirror_only_note'], None)


class AMirrorLinkIsNotPublished(unittest.TestCase):
    """A Google News mirror row is not published at all, not even as `none`.

    Measured 2026-12-09: 14 of 14 sampled mirror links answered with a Google page carrying no paragraph, so the
    story is one browser away and not one request away. A headline nobody can open is not news on this screen,
    and the loss is reported in the build log so its size stays visible.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def test_the_predicate_knows_a_mirror_from_a_publisher(self):
        self.assertTrue(B.is_mirror_link('https://news.google.com/rss/articles/CBMiSkFVX3lxTE5L'))
        self.assertFalse(B.is_mirror_link('https://www.youm7.com/story/2026/12/9/x'))
        self.assertFalse(B.is_mirror_link(None))

    def test_a_mirror_row_never_reaches_the_file_and_is_counted(self):
        stats = {}
        items, _ = B.build({}, self.NOW, stats=stats, feeds=[{
            'name': 'filgoal', 'publish': True,
            'rows': [('2026-12-09T14:00:00Z', 'الأهلي يفوز على الزمالك في قمة الدوري المصري',
                      'https://news.google.com/rss/articles/CBMi4wRBVV95cUxNMH')]}])
        self.assertEqual(items, [])
        self.assertEqual((stats.get('reasons') or {}).get('mirror_link'), 1)
        self.assertEqual(((stats.get('reasons_by_source') or {}).get('filgoal') or {}).get('mirror_link'), 1)

    def test_a_direct_link_from_the_same_desk_still_publishes(self):
        items, _ = B.build({}, self.NOW, feeds=[{
            'name': 'filgoal', 'publish': True,
            'rows': [('2026-12-09T14:00:00Z', 'الأهلي يفوز على الزمالك في قمة الدوري المصري',
                      'https://www.filgoal.com/articles/1')]}])
        self.assertEqual(len(items), 1)


class AFeedLeadIsNotTheArticle(unittest.TestCase):
    """The feed carries a lead paragraph beside the headline, and it is not the article.

    Measured 2026-12-09 on the served file: 51 of 121 rows had no text at all, and 15 of them sat on desks whose
    own feed carried a real paragraph - aawsat 103-160 chars, youm7 187-212, almountakhab 26-40 - which the
    parser never read. A Google News mirror carries a link in the same field and no paragraph, so it must stay
    empty rather than become a sentence made of a URL.
    """

    def feed(self, desc, title='الأهلي يفوز على الزمالك في الدوري'):
        return ('<rss><channel><item><title>%s</title><link>https://example.com/a</link>'
                '<pubDate>Wed, 09 Dec 2026 15:00:00 +0000</pubDate>'
                '<description>%s</description></item></channel></rss>' % (title, desc))

    def test_the_description_is_read_and_cleaned(self):
        rows = B.parse_feed(self.feed('&lt;p&gt;فاز الفريق الأول لكرة القدم بالنادي الأهلي على الزمالك بهدفين '
                                      'في مباراة الدوري المصري.&lt;/p&gt; المصدر: اليوم السابع'),
                            {'name': 'youm7_sport'})
        self.assertEqual(len(rows), 1)
        summary = rows[0][4]
        self.assertTrue(summary.startswith('فاز الفريق الأول'), summary)
        self.assertNotIn('المصدر', summary)
        self.assertNotIn('<', summary)

    def test_a_google_mirror_has_no_paragraph_and_stays_empty(self):
        rows = B.parse_feed(self.feed('&lt;a href="https://news.google.com/rss/articles/CBMi"&gt;عنوان&lt;/a&gt;'
                                      '&amp;nbsp;&amp;nbsp;&lt;font&gt;في الجول&lt;/font&gt;'), {'name': 'filgoal'})
        self.assertEqual(rows[0][4], '')

    def test_a_too_short_fragment_is_not_a_summary(self):
        self.assertEqual(B.feed_summary('حتى ولو قال'), '')
        self.assertEqual(B.feed_summary(''), '')
        self.assertEqual(B.feed_summary(None), '')

    def test_a_lead_ships_as_summary_and_never_as_article(self):
        stats = {}
        items = [{'title_ar': 'عنوان الخبر هنا', 'body_ar': 'نص المقدمة التي جاءت في الفيد', 'body_from': 'feed_summary',
                  'url': 'https://example.com/a'},
                 {'title_ar': 'عنوان تاني هنا', 'body_ar': 'متن كامل من الصفحة', 'body_from': 'page',
                  'url': 'https://example.com/b'},
                 {'title_ar': 'عنوان تالت هنا', 'url': 'https://example.com/c'}]
        c = B.label_body_kind(items, stats)
        self.assertEqual(items[0]['body_kind'], 'summary')
        self.assertEqual(items[1]['body_kind'], 'article')
        self.assertEqual(items[2]['body_kind'], 'none')
        self.assertEqual(c['body_summary'], 1)
        self.assertEqual(c['no_body_articles'], 1)

    def test_a_lead_can_still_be_upgraded_to_the_article(self):
        # the publisher's own page outranks the feed's lead: a desk in PUBLISHER_LIST is not skipped because a
        # summary already exists
        items = [{'title_ar': 'عنوان الخبر هنا', 'body_ar': 'مقدمة', 'body_from': 'feed_summary',
                  'url': 'https://example.com/a', 'source': 'filgoal'}]
        c = {}
        B.backfill_bodies(items, c, fetch=lambda *a, **k: '')
        self.assertEqual(items[0]['body_from'], 'feed_summary')


class AQuietChannelIsNotReadEveryBuild(unittest.TestCase):
    """The build runs every couple of minutes for the live score, and the channels do not.

    Measured 2026-12-09 over 20 builds: eight of ten declared channels put nothing on the strip in any of them,
    and one of those carried 16 posts a build that were all older than a day. Re-reading a page that has not
    changed buys nothing and spends a request. A channel that published inside CHANNEL_ACTIVE_MINUTES is still
    read on every build: the cache must never delay a channel that is publishing.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def cache(self, fetched_min_ago, newest_min_ago):
        stamp = lambda m: (self.NOW - B.dt.timedelta(minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')
        return {'fetched_at': stamp(fetched_min_ago),
                'newest': stamp(newest_min_ago) if newest_min_ago is not None else None,
                'posts': [['2026-12-09T14:00:00Z', 'مباراة الأهلي وبيراميدز في الدوري المصري', 'p1']],
                'per': {'ok': True, 'posts': 1}}

    def test_a_quiet_channel_inside_the_cache_window_is_not_fetched_again(self):
        self.assertTrue(B.serve_channel_from_cache(self.cache(5, 300), self.NOW))

    def test_a_channel_that_published_within_the_hour_is_read_again(self):
        self.assertFalse(B.serve_channel_from_cache(self.cache(5, 10), self.NOW))

    def test_a_stale_cache_entry_is_fetched_again(self):
        self.assertFalse(B.serve_channel_from_cache(self.cache(B.CHANNEL_CACHE_MINUTES + 1, 300), self.NOW))

    def test_an_empty_cache_entry_is_fetched_again(self):
        self.assertFalse(B.serve_channel_from_cache({}, self.NOW))
        self.assertFalse(B.serve_channel_from_cache({'fetched_at': '2026-12-09T14:58:00Z'}, self.NOW))

    def test_the_cache_file_round_trips(self):
        import shutil, tempfile, os
        # the dir is the test's own: leaving it behind makes the run's temp-dir count creep, and the next
        # person reads that creep as a leak they did not cause.
        _dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, _dir, ignore_errors=True)
        path = os.path.join(_dir, 'chan.json')
        B.save_channel_cache({'chan': self.cache(2, 300)}, path)
        self.assertEqual(B.load_channel_cache(path)['chan']['newest'], self.cache(2, 300)['newest'])
        self.assertEqual(B.load_channel_cache(path + '.missing'), {})


class AClosedPreviewIsNotSilence(unittest.TestCase):
    """A channel whose preview page redirects carries no post at all - that is a closed door, not a quiet desk.

    Measured 2026-12-09: two of the removed channels were removed for exactly this (t.me/s/<name> answers 302),
    and one declared channel shows nothing on the strip. Counting a redirect as silence would put a fact in
    `empty_streak` that the page never said.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def setUp(self):
        self.feeds = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                      for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}

    def test_a_closed_preview_has_its_own_state_and_count(self):
        block = B.source_health_block(self.NOW, {'Akhbar_Alkora': {'ok': True, 'posts': 0, 'preview_off': True}},
                                      dict(self.feeds), [], {}, {}, {}, None)
        row = [r for r in block['not_read'] if r['name'] == 'Akhbar_Alkora'][0]
        self.assertEqual(row['state'], 'preview_off')
        # the row is labelled downstream from STATE_AR; the state has to have a sentence of its own there
        self.assertEqual(B.STATE_AR['preview_off'], 'القناة قافلة المعاينة')
        self.assertNotIn('empty_streak', row)
        self.assertEqual(block['degraded_counts']['preview_off'], 1)
        self.assertEqual(block['degraded_counts']['empty'], 0)
        self.assertEqual(block['channels']['preview_off'], ['Akhbar_Alkora'])
        self.assertEqual(block['channels']['empty'], [])
        self.assertEqual(block['failed'], [])
        self.assertTrue(block['ok'])
        self.assertTrue(block['degraded'])


class AQuietChannelIsNotARedGate(unittest.TestCase):
    """A channel that answers with no post is a degraded read, not a fault.

    Measured 2026-12-09 over 50 builds: the one channel that answered empty answered empty twice and carried
    posts in the other 48, and each of those two put ok:false on the served file over a page that answered. A
    source silent for DEAD_AFTER_DAYS days is a different fact: it moves to `dead_sources`, which the gate
    does not read. The threshold is days because the build runs every couple of minutes - a count of builds
    measures the cron, not the source, and would declare a channel that posts once a day dead every morning.
    """

    NOW = B.dt.datetime(2026, 12, 9, 15, 0, tzinfo=B.dt.timezone.utc)

    def setUp(self):
        self.feeds = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                      for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}

    def health(self, per, prev=None, feeds=None):
        return B.source_health_block(self.NOW, per, dict(feeds or self.feeds), [], {}, {}, {}, prev)

    def test_a_channel_that_answers_with_no_post_is_named_and_does_not_redden_the_gate(self):
        block = self.health({'Akhbar_Alkora': {'ok': True, 'posts': 0},
                             'kooora': {'ok': True, 'posts': 12}})
        self.assertEqual(block['failed'], [])
        self.assertTrue(block['ok'], 'a page that answered with nothing is not a fault')
        self.assertEqual(block['channels']['empty'], ['Akhbar_Alkora'])
        row = [r for r in block['not_read'] if r['name'] == 'Akhbar_Alkora'][0]
        self.assertEqual((row['state'], row['empty_streak'], row['kind']), ('empty', 1, 'channel'))
        self.assertEqual(block['degraded_counts']['empty'], 1)
        self.assertTrue(block['degraded'])
        self.assertEqual(block['dead_sources'], [])

    def test_the_streak_and_the_start_are_carried_across_builds(self):
        prev = {'not_read': [{'name': 'Akhbar_Alkora', 'kind': 'channel', 'state': 'empty',
                              'since': '2026-12-09T10:00:00Z', 'empty_streak': 10}]}
        block = self.health({'Akhbar_Alkora': {'ok': True, 'posts': 0}}, prev=prev)
        self.assertEqual(block['dead_sources'], [])
        row = [r for r in block['not_read'] if r['name'] == 'Akhbar_Alkora'][0]
        self.assertEqual(row['empty_streak'], 11)
        self.assertEqual(row['since'], '2026-12-09T10:00:00Z')

    def test_a_source_silent_for_the_threshold_days_is_dead_and_does_not_colour_the_gate(self):
        prev = {'not_read': [{'name': 'Akhbar_Alkora', 'kind': 'channel', 'state': 'empty',
                              'since': '2026-12-01T10:00:00Z', 'empty_streak': 900}]}
        block = self.health({'Akhbar_Alkora': {'ok': True, 'posts': 0}}, prev=prev)
        self.assertEqual([r['name'] for r in block['dead_sources']], ['Akhbar_Alkora'])
        self.assertEqual(block['dead_sources'][0]['empty_streak'], 901)
        self.assertEqual(block['dead_sources'][0]['review_after_days'], B.DEAD_AFTER_DAYS)
        self.assertEqual(block['channels']['empty'], [])
        self.assertEqual([r['name'] for r in block['not_read'] if r['name'] == 'Akhbar_Alkora'], [])
        self.assertEqual(block['degraded_counts']['empty'], 0)
        self.assertTrue(block['ok'])

    def test_a_dead_source_keeps_its_streak_and_its_start_on_the_next_build(self):
        prev = {'dead_sources': [{'name': 'Akhbar_Alkora', 'kind': 'channel', 'state': 'empty',
                                  'since': '2026-12-01T10:00:00Z', 'empty_streak': 900}]}
        block = self.health({'Akhbar_Alkora': {'ok': True, 'posts': 0}}, prev=prev)
        self.assertEqual([r['empty_streak'] for r in block['dead_sources']], [901])
        self.assertEqual([r['since'] for r in block['dead_sources']], ['2026-12-01T10:00:00Z'])
        self.assertEqual([r['name'] for r in block['not_read'] if r['name'] == 'Akhbar_Alkora'], [])

    def test_a_channel_quiet_for_a_few_hours_is_not_dead(self):
        # a channel that posts once a day is silent for most of it, and the build runs every couple of minutes
        prev = {'not_read': [{'name': 'Akhbar_Alkora', 'kind': 'channel', 'state': 'empty',
                              'since': '2026-12-09T04:00:00Z', 'empty_streak': 300}]}
        block = self.health({'Akhbar_Alkora': {'ok': True, 'posts': 0}}, prev=prev)
        self.assertEqual(block['dead_sources'], [])
        self.assertEqual([r['name'] for r in block['not_read'] if r['name'] == 'Akhbar_Alkora'],
                         ['Akhbar_Alkora'])

    def test_the_empty_counter_counts_every_empty_row(self):
        feeds = dict(self.feeds)
        feeds['shorouknews'] = {'ok': True, 'items_kept': 0, 'items_display': 0, 'newest_on_wire': None}
        block = self.health({'Akhbar_Alkora': {'ok': True, 'posts': 0}}, feeds=feeds)
        empty = [r for r in block['failed'] + block['not_read'] if r.get('state') == 'empty']
        self.assertEqual(len({r['name'] for r in empty}), 2, empty)
        self.assertEqual(block['degraded_counts']['empty'], len({r['name'] for r in empty}))


class HealthCannotLie(unittest.TestCase):
    """a desk that kept nothing is a failure, whatever bucket it moved to.

    Measured on the served file at 09:44Z: alaraby_sport was in `redirected` with items_kept 0 and
    newest_on_wire null, and the same block said ok:true with feeds.failed:0.
    """

    NOW = B.dt.datetime(2026, 12, 8, 8, 40, tzinfo=B.dt.timezone.utc)

    def setUp(self):
        self.published = [f['name'] for f in B.FEEDS if f.get('publish', True)][:3]
        self.off = [f['name'] for f in B.FEEDS if not f.get('publish', True)][:1]

    def health(self, rows, per=None, items=None):
        return B.source_health_block(self.NOW, per or {}, rows, items or [], {}, {}, {})

    def rows(self, **over):
        # The declared list, not the publishing list. A source that refuses access is
        # still one of ours, so a fixture built from `publish` describes a denominator that shrinks with the
        # failures - the shape that made 11 of 15 read as green.
        rows = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}
        # A desk with rows and nothing on the screen is only `stale` when its own rhythm says so, so a fixture
        # that means "this desk has stopped" has to carry a rhythm and a wire far past it: ten minutes between
        # posts, newest 400 minutes ago. Without them the honest state is `cadence_unknown`, not `stale`.
        for row in over.values():
            if row.get('items_kept') and not row.get('items_display'):
                row.setdefault('newest', (self.NOW - B.dt.timedelta(minutes=400)).strftime('%Y-%m-%dT%H:%M:%SZ'))
                row.setdefault('entered', [
                    {'id': 'e%d' % i,
                     'published_at': (self.NOW - B.dt.timedelta(minutes=400 + i * 10)).strftime('%Y-%m-%dT%H:%M:%SZ')}
                    for i in range(6)])
        rows.update(over)
        return rows

    def test_the_gate_is_green_and_degraded_on_a_refused_source(self):
        """the measured state of the served block - declared 12, read 11, one
        refused_known, stale 0, failed 0, unexplained 0 - must read ok true with degraded true. A gate that is
        red for ever is not a gate: the next real fault would be invisible in the same colour."""
        if not B.REFUSED_KNOWN_NAMES:
            self.skipTest('no desk is refused today')
        rows = self.rows(**{B.REFUSED_KNOWN_NAMES[0]: {'ok': False, 'error': '403 Access Denied (Akamai)',
                                                       'refused': True}})
        block = self.health(rows)
        feeds = block['feeds']
        # The counts follow the declared list, not a number typed into a test. Adding
        # a desk to FEEDS is a deliberate change; it should not turn a test red for arithmetic, and it must not
        # leave the test quietly describing a denominator that no longer exists.
        self.assertEqual((feeds['declared'], feeds['read'], feeds['refused_known'], feeds['stale'],
                          feeds['failed'], feeds['unexplained']),
                         (len(B.DECLARED_FEEDS), len(B.DECLARED_FEEDS) - 1, 1, 0, 0, 0))
        self.assertTrue(block['ok'], 'a recorded refusal is accounted for')
        self.assertTrue(block['degraded'], 'a declared source that refuses us is degraded')

    def test_an_empty_desk_names_the_filter_that_emptied_it(self):
        # Measured on the served file at 04:47Z - shorouknews carried
        # dropped_by_reason {not_sport: 30} and an error that said "no row inside the window", because the block
        # explained every desk with a name left over from the loop above it. The row has to name the filter.
        stats = {'reasons_by_source': {'shorouknews': {'not_sport': 30}}}
        feed_health = {'shorouknews': {'ok': True, 'rows': 30, 'items_kept': 0, 'items_display': 0}}
        B.mark_empty_desks(feed_health, stats)
        row = feed_health['shorouknews']
        self.assertTrue(row['stale'])
        self.assertIn('dropped as not sport', row['error'])
        self.assertIn('30', row['error'])
        self.assertNotIn('no row inside the window', row['error'])

    def items(self, n, newest_min_ago=5):
        """n items inside the display window, the newest `newest_min_ago` minutes before NOW."""
        base = self.NOW - B.dt.timedelta(minutes=newest_min_ago)
        return [{'id': 'i%d' % i, 'source': 'youm7_sport', 'title_ar': 'خبر %d' % i,
                 'published_at': (base - B.dt.timedelta(minutes=i)).strftime('%Y-%m-%dT%H:%M:%SZ')}
                for i in range(n)]

    def test_a_stale_desk_does_not_colour_the_gate_while_the_strip_is_healthy(self):
        """the measured night. Two desks quiet since 22:00 and the strip still
        carrying 76 items with its newest minutes old - the app has news to show, so the gate is green and
        `stale` is reported in `degraded`, in `degraded_counts` and by name in `not_read`."""
        rows = self.rows(alarabiya_sport={'ok': True, 'items_kept': 22, 'items_display': 0,
                                          'newest_on_wire': '2026-12-08T21:58:00Z'},
                         almountakhab={'ok': True, 'items_kept': 30, 'items_display': 0,
                                       'newest_on_wire': '2026-12-08T22:51:16Z'})
        block = self.health(rows, items=self.items(76))
        self.assertEqual(block['feeds']['stale'], 2)
        self.assertTrue(block['content']['ok'])
        self.assertTrue(block['ok'], 'a quiet desk over a fed strip is not a red gate')
        self.assertTrue(block['degraded'])
        self.assertEqual(block['degraded_counts']['stale'], 2)

    def test_a_stale_desk_colours_the_gate_when_the_strip_goes_thin(self):
        rows = self.rows(almountakhab={'ok': True, 'items_kept': 30, 'items_display': 0,
                                       'newest_on_wire': '2026-12-08T22:51:16Z'})
        block = self.health(rows, items=self.items(10))
        self.assertEqual(block['feeds']['stale'], 1)
        self.assertFalse(block['content']['ok'], 'ten items is a thin strip')
        self.assertFalse(block['ok'], 'a thin strip is a red gate')

    def test_a_stale_desk_colours_the_gate_when_the_strip_goes_cold(self):
        rows = self.rows(almountakhab={'ok': True, 'items_kept': 30, 'items_display': 0,
                                       'newest_on_wire': '2026-12-08T22:51:16Z'})
        block = self.health(rows, items=self.items(76, newest_min_ago=120))
        self.assertEqual(block['feeds']['stale'], 1)
        self.assertFalse(block['content']['ok'], 'a newest item two hours old is a cold strip')
        self.assertFalse(block['ok'], 'a cold strip is a red gate')

    def test_a_stale_desk_turns_the_same_block_red_again(self):
        """The other half of the pair: one desk that used to answer and went quiet is the fault, and it must take
        the same block from ok true back to ok false while `degraded` stays true."""
        rows = self.rows(shorouknews={'ok': False, 'error': '403 Access Denied (Akamai)', 'refused': True},
                         aljazeera_sport={'ok': True, 'items_kept': 5, 'items_display': 0,
                                          'newest_on_wire': '2026-12-08T19:01:41Z'})
        block = self.health(rows)
        feeds = block['feeds']
        self.assertEqual(feeds['stale'], 1)
        # The same stale desk no longer colours the gate by itself - it does
        # so here because the fixture carries no items at all, so the strip is not being fed.
        self.assertFalse(block['ok'], 'a stale desk over an empty strip keeps the gate red')
        self.assertTrue(block['degraded'])

    def test_the_removed_desk_keeps_its_reason_and_the_way_back(self):
        # 2026-12-10: alaraby_sport refused us on every feed path, so it is out of FEEDS and its record
        # is in DESKS_REMOVED with the address that refused and the day. One entry puts it back.
        self.assertNotIn('alaraby_sport', [f['name'] for f in B.FEEDS])
        self.assertNotIn('alaraby_sport', B.DECLARED_FEEDS)
        self.assertNotIn('alaraby_sport', B.REFUSED_KNOWN_NAMES)
        removed = [r for r in B.DESKS_REMOVED if r['name'] == 'alaraby_sport'][0]
        self.assertEqual(removed['decided'], '2026-12-10')
        self.assertIn('403', removed['reason'])
        self.assertIn('Akamai', removed['reason'])
        self.assertIn('https://www.alaraby.co.uk/rss/sport', removed['reason'])
        # and the machinery it used to exercise is still whole: a refused entry that IS declared still reads
        # refused_known on its sources row
        row = B.feed_source_row(REFUSED_ENTRY, {'ok': False, 'skipped': True, 'error': REFUSED_ENTRY['reason']})
        self.assertEqual(row['state'], B.REFUSED_KNOWN_STATE)
        self.assertEqual(row['refused_since'], '2026-12-08')
        self.assertFalse(row['publish'])

    def test_a_declared_desk_with_no_recorded_reason_still_turns_the_gate_red(self):
        # the whole point of the third state: it covers a refusal someone wrote down, not a silence.
        block = self.health(self.rows(**{'elwatannews': {'ok': False, 'empty': True,
                                                         'error': 'answered with 30 rows, none kept'}}))
        self.assertFalse(block['ok'])
        self.assertEqual([(r['name'], r['state']) for r in block['failed']], [('elwatannews', 'empty')])
        self.assertEqual([r['name'] for r in block['refused_known']], [])
        self.assertEqual(block['feeds']['refused_known'], 0)

    def test_the_sources_row_says_refused_known_in_words(self):
        entry = REFUSED_ENTRY
        row = B.feed_source_row(entry, {'ok': False, 'skipped': True, 'error': entry['reason']})
        self.assertEqual(row['state'], B.REFUSED_KNOWN_STATE)
        self.assertEqual(row['state_ar'], 'المصدر رافض الوصول')
        self.assertEqual(row['refused_since'], '2026-12-08')
        self.assertFalse(row['publish'])

    def test_its_sources_row_says_refused_in_words(self):
        entry = REFUSED_ENTRY
        row = B.feed_source_row(entry, {'ok': False, 'skipped': True, 'error': entry['reason']})
        self.assertFalse(row['publish'])
        self.assertEqual(row['state'], B.REFUSED_KNOWN_STATE)
        self.assertEqual(row['state_ar'], 'المصدر رافض الوصول')
        self.assertIn('المصدر رافض الوصول', row['error'])

    def test_a_desk_that_stopped_says_so_in_words(self):
        # The label is not for today (0 stale rows at 13:02Z), it is for the first
        # time a desk goes quiet, so an empty list has a reason on it instead of looking like a quiet news day.
        row = B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2},
                                {'ok': True, 'items_display': 0, 'newest_display': '2026-12-09T05:40:00Z'})
        self.assertEqual(row['state'], 'stale')
        self.assertEqual(row['state_ar'], 'الديسك ده وقف')

    def test_a_desk_that_did_not_answer_says_a_different_sentence(self):
        # a stopped desk and a silent one are not the same news: the first has content that may still be
        # true, the second tells us nothing, so they never share a sentence
        row = B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2}, {'ok': False, 'error': 'timeout'})
        self.assertEqual(row['state'], 'failed')
        self.assertEqual(row['state_ar'], 'المصدر مش راد')
        self.assertNotEqual(B.STATE_AR['failed'], B.STATE_AR['stale'])

    def test_a_desk_that_answered_with_nothing_new_is_not_called_broken(self):
        # answering with nothing new is a normal desk, not a fault, so it never borrows the stopped sentence
        row = B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2},
                                {'ok': True, 'items_display': 0, 'newest_display': '2026-12-09T13:20:00Z'},
                                known_row={'state': 'empty'})
        self.assertEqual(row['state'], 'empty')
        self.assertEqual(row['state_ar'], 'المصدر رد ومفيش عنده جديد')
        self.assertNotEqual(row['state_ar'], B.STATE_AR['stale'])

    def test_an_address_that_loops_still_leaves_a_sentence_on_the_row(self):
        # urllib follows a redirect by itself; a row only says redirect when the address points at itself,
        # and then the screen has nothing else to show
        row = B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2}, {'ok': True, 'redirect': True})
        self.assertEqual(row['state'], 'redirect')
        self.assertEqual(row['state_ar'], 'المصدر اتغيّر عنوانه')

    def test_a_reading_desk_carries_no_warning_in_words(self):
        row = B.feed_source_row({'name': 'a', 'url': 'u', 'items_display': 2},
                                {'ok': True, 'items_display': 3, 'newest_display': '2026-12-09T11:50:00Z'})
        self.assertEqual(row['state'], 'ok')
        self.assertNotIn('state_ar', row)

    def test_a_desk_off_by_design_keeps_the_plain_off_and_no_arabic_label(self):
        entry = [f for f in B.FEEDS if not f.get('publish', True) and not f.get('off_reason')][0]
        row = B.feed_source_row(entry, {'ok': True, 'items_kept': 3, 'items_display': 2})
        self.assertEqual(row['state'], 'off')
        self.assertNotIn('state_ar', row)

    def test_a_working_set_is_green(self):
        block = self.health(self.rows())
        self.assertTrue(block['ok'])
        self.assertEqual(block['failed'], [])
        self.assertEqual(block['feeds']['read'], len(B.DECLARED_FEEDS))

    def test_a_published_feed_that_kept_nothing_is_a_recorded_state_not_a_success(self):
        # 12:09: "a feed that reads but produces no news is not ok - it is stale or
        # empty with a recorded state, a known state, not a failure, and not a success either." So it leaves
        # `failed`, it is named in `known`, and it is NOT counted in `read` - which is why the three numbers
        # still add up to the declared list.
        name = self.published[0]
        block = self.health(self.rows(**{name: {'ok': True, 'items_kept': 0, 'items_display': 0}}))
        # An empty desk is accounted for and the gate is green; `degraded`
        # is what says a declared feed kept nothing.
        self.assertTrue(block['ok'], 'an empty desk is accounted for')
        self.assertTrue(block['degraded'], 'an empty desk is degraded')
        self.assertEqual(block['failed'], [])
        row = [r for r in block['known'] if r['name'] == name][0]
        self.assertEqual(row['state'], 'empty')
        self.assertEqual(block['feeds']['empty'], 1)
        self.assertEqual(block['feeds']['read'] + block['feeds']['known'] + block['feeds']['unexplained'],
                         block['feeds']['declared'])

    def test_a_redirect_is_not_a_success(self):
        name = self.published[1]
        block = self.health(self.rows(**{name: {'ok': True, 'items_kept': 0, 'redirect': True,
                                                'stale': True, 'error': 'redirect loop: 301'}}))
        self.assertFalse(block['ok'])
        row = [r for r in block['failed'] if r['name'] == name][0]
        self.assertEqual(row['state'], 'redirect')
        # named in both lists: `failed` is why the gate is red, `redirected` is why the desk is dark. A desk
        # that appears in only one of them is a desk that moved house instead of getting fixed.
        self.assertEqual([r['name'] for r in block['redirected']], [name])

    def test_a_redirect_without_the_stale_flag_is_still_named_redirected(self):
        # the served row for a redirecting desk does not always carry `stale`, and the list must not depend on
        # a second flag being present: a redirect is a redirect.
        name = self.published[2]
        block = self.health(self.rows(**{name: {'ok': True, 'items_kept': 0, 'redirect': True}}))
        self.assertFalse(block['ok'])
        self.assertEqual([(r['name'], r['state']) for r in block['redirected']], [(name, 'redirect')])
        self.assertEqual([(r['name'], r['state']) for r in block['failed']], [(name, 'redirect')])
        self.assertEqual(block['feeds']['stale'], 0)

    def test_a_feed_that_is_off_by_design_is_named_in_off_not_failed(self):
        if not self.off:
            self.skipTest('no desk is off by design today')
        # "publish False" is not the same as off by design. alaraby_sport is publish
        # False and still DECLARED, so this test has to name a desk from the hand-written list.
        name = B.OFF_BY_DESIGN_NAMES[0]
        rows = self.rows()
        rows[name] = {'ok': True, 'items_kept': 0}
        block = self.health(rows)
        self.assertTrue(block['ok'])
        self.assertNotIn(name, [r['name'] for r in block['failed']])
        self.assertIn(name, [r['name'] for r in block['off']])

    def test_a_quiet_desk_with_items_kept_is_stale_and_not_a_failure(self):
        name = self.published[2]
        block = self.health(self.rows(**{name: {'ok': True, 'items_kept': 12, 'items_display': 0,
                                                'stale': True}}))
        # a desk that kept rows, has nothing on the screen and is far past its own rhythm has stopped: that is
        # `stale`, and it is accounted for - what can still redden the gate is the strip, tested below
        self.assertIn(name, [r['name'] for r in block['stale']])
        self.assertNotIn(name, [r['name'] for r in block['failed']])

    def test_a_desk_with_no_measurable_rhythm_is_not_called_stopped(self):
        # the same desk without a rhythm on record: we cannot say it stopped, and saying so would be a claim the
        # wire never made
        name = self.published[2]
        block = self.health(self.rows(**{name: {'ok': True, 'items_kept': 12, 'items_display': 0,
                                                'newest': None, 'entered': []}}))
        self.assertIn(name, [r['name'] for r in block['cadence_unknown']])
        self.assertNotIn(name, [r['name'] for r in block['stale']])
        self.assertTrue(block['ok'], 'not knowing the rhythm is not a fault')


class FeedDateFormats(unittest.TestCase):
    """every date shape the desks actually emit, one test each, plus the shape none
    of them sends yet.

    The list is a census, not a guess: all fifteen feeds in FEEDS were fetched live on 2026-12-08 and their raw
    pubDate strings counted. Three shapes came back and no others - RFC 822 with GMT, RFC 822 with a numeric
    offset, and Youm7's Arabic sentence. ISO 8601 is the fourth: no desk we carry sends it today, and anahar
    does, which is why it is read here. A desk that starts sending a fifth shape should fail one of these tests
    instead of building an empty desk that looks like a quiet afternoon.
    """

    SAME_INSTANT = B.dt.datetime(2026, 12, 8, 3, 50, tzinfo=B.dt.timezone.utc)

    def test_rfc_822_with_gmt_is_read(self):
        # eleven desks send this: almasryalyoum, shorouknews, elwatannews, yallakora, filgoal, kooora,
        # alarabiya_sport, aljazeera_sport, sky_sports, kicker, and every Google News mirror behind them
        self.assertEqual(B._parse_pubdate('Tue, 08 Dec 2026 03:50:00 GMT'), self.SAME_INSTANT)

    def test_rfc_822_with_a_numeric_offset_is_read(self):
        # alaraby_sport, aawsat_sport, almountakhab, football_italia
        self.assertEqual(B._parse_pubdate('Tue, 08 Dec 2026 05:50:00 +0200'), self.SAME_INSTANT)

    def test_the_arabic_sentence_youm7_sends_is_read(self):
        self.assertEqual(B._parse_pubdate('الثلاثاء، 08 ديسمبر 2026 05:50 ص'), self.SAME_INSTANT)

    def test_the_iso_date_annahar_sends_is_read(self):
        # the exact string the live feed sent at 05:50 local. It read as None before this branch existed, so a
        # desk with nine fresh sport items built zero rows and reported itself as an empty feed.
        self.assertEqual(B._parse_pubdate('2026-12-08T05:50:00+02:00'), self.SAME_INSTANT)

    def test_the_month_first_twelve_hour_date_masrawy_sends_is_read(self):
        # the exact shape its feed sent on 2026-12-10, when all ten items were dropped as undated and the desk
        # built zero rows while answering 200. Month first: read day-first the newest item lands two months back,
        # and a wrong order here publishes an old story as current instead of failing.
        self.assertEqual(B._parse_pubdate('12/08/2026 05:50:00 AM'), self.SAME_INSTANT)
        self.assertEqual(B._parse_pubdate('12/08/2026 05:50:00 PM'),
                         B.dt.datetime(2026, 12, 8, 15, 50, tzinfo=B.dt.timezone.utc))

    def test_the_month_comes_before_the_day_on_that_shape(self):
        # 12/10 is the tenth of December, not the twelfth of October
        self.assertEqual(B._parse_pubdate('12/10/2026 12:30:31 PM'),
                         B.dt.datetime(2026, 12, 10, 10, 30, 31, tzinfo=B.dt.timezone.utc))

    def test_an_iso_date_in_utc_with_a_z_is_read(self):
        self.assertEqual(B._parse_pubdate('2026-12-08T03:50:00Z'), self.SAME_INSTANT)

    def test_the_four_shapes_name_the_same_instant(self):
        shapes = ['Tue, 08 Dec 2026 03:50:00 GMT', 'Tue, 08 Dec 2026 05:50:00 +0200',
                  'الثلاثاء، 08 ديسمبر 2026 05:50 ص', '2026-12-08T05:50:00+02:00']
        self.assertEqual({B._parse_pubdate(s) for s in shapes}, {self.SAME_INSTANT})

    def test_a_date_it_cannot_read_is_still_none(self):
        # the new branch is guarded by a date prefix, so it cannot swallow a shape it does not speak
        self.assertIsNone(B._parse_pubdate('08/12/2026 05:50'))
        self.assertIsNone(B._parse_pubdate('2026'))
        self.assertIsNone(B._parse_pubdate(''))
        self.assertIsNone(B._parse_pubdate(None))

    def test_a_fifth_shape_is_counted_and_named_not_silent(self):
        xml = ('<rss><channel><item><title>خبر</title><link>u</link>'
               '<pubDate>08/12/2026 05:50</pubDate></item></channel></rss>')
        diag = {}
        rows = B.parse_feed(xml, {'name': 'desk'}, diag)
        self.assertEqual(rows, [])
        self.assertEqual(diag['items'], 1)
        self.assertEqual(diag['undated'], 1)
        self.assertEqual(diag['shapes'], ['99/99/9999 99:99'])
        reason = B.feed_empty_reason(diag)
        self.assertIn('none had a readable date', reason)
        self.assertIn('99/99/9999 99:99', reason)

    def test_an_item_with_no_date_at_all_is_counted_too(self):
        xml = '<rss><channel><item><title>خبر بلا تاريخ</title><link>u</link></item></channel></rss>'
        diag = {}
        self.assertEqual(B.parse_feed(xml, {'name': 'desk'}, diag), [])
        self.assertEqual(diag['undated'], 1)
        self.assertEqual(diag['shapes'], ['(no pubDate)'])

    def test_a_partly_undated_feed_says_how_many(self):
        xml = ('<rss><channel>'
               '<item><title>خبر مقروء</title><link>u1</link>'
               '<pubDate>2026-12-08T05:50:00+02:00</pubDate></item>'
               '<item><title>خبر غامض</title><link>u2</link>'
               '<pubDate>08/12/2026 05:50</pubDate></item>'
               '</channel></rss>')
        diag = {}
        rows = B.parse_feed(xml, {'name': 'desk'}, diag)
        self.assertEqual([r[0] for r in rows], ['2026-12-08T03:50:00Z'])
        self.assertEqual(diag['items'], 2)
        self.assertEqual(diag['undated'], 1)
        self.assertIn('1 of them undated', B.feed_empty_reason(diag))

    def test_a_feed_dated_in_a_shape_we_read_counts_nothing_undated(self):
        xml = ('<rss><channel><item><title>خبر</title><link>u</link>'
               '<pubDate>2026-12-08T05:50:00+02:00</pubDate></item></channel></rss>')
        diag = {}
        self.assertEqual(len(B.parse_feed(xml, {'name': 'desk'}, diag)), 1)
        self.assertEqual(diag.get('undated', 0), 0)
        self.assertEqual(B.feed_empty_reason({}), 'the feed answered with no items')


class FeedRetry(unittest.TestCase):
    """a feed that fails with an HTTPError is tried twice, and the row says so.

    This is a mitigation, not a fix. alaraby_sport answered 301 "redirect error that would lead to an infinite
    loop" from the runner's address at 19:13Z, and the same URL answered 200 to the same UA from elsewhere
    minutes later, so the failure lives in the CDN's read of the caller. What the code can promise is that a
    one-shot decision gets a second try and that a reader can tell "recovered on the retry" from "failed
    twice" from "fine".
    """

    def setUp(self):
        import urllib.error
        self.urllib_error = urllib.error
        self.real_urlopen = B.urllib.request.urlopen
        self.real_retry_seconds = B.FEED_RETRY_SECONDS
        B.FEED_RETRY_SECONDS = 0
        self.calls = []

    def tearDown(self):
        B.urllib.request.urlopen = self.real_urlopen
        B.FEED_RETRY_SECONDS = self.real_retry_seconds

    def _fake(self, outcomes):
        """outcomes: one entry per call, in order - 'ok' or an exception to raise."""

        class Resp(object):
            def read(self):
                return b'<rss><channel><item><title>x</title></item></channel></rss>'

        def urlopen(req, timeout=None):
            outcome = outcomes[len(self.calls)]
            self.calls.append(outcome)
            if outcome == 'ok':
                return Resp()
            raise outcome

        B.urllib.request.urlopen = urlopen

    def test_a_301_is_not_retried_even_when_a_second_try_would_answer(self):
        # A 301 means "the address moved", not "the desk is down", and when it points
        # at itself a second request walks the same loop. The retry spent a request and a two-second sleep and
        # came back with the same answer, so it goes: the cycle treats the desk as having nothing new.
        # (This test used to assert the opposite - one retry, then `retried: true` - and that decision is the one
        # the owner reversed.)
        self._fake([self.urllib_error.HTTPError('u', 301, 'Moved', {}, None), 'ok'])
        with self.assertRaises(self.urllib_error.HTTPError) as caught:
            B.fetch_feed({'url': 'https://www.alaraby.co.uk/rss/sport'})
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(B.redirect_loop(caught.exception))

    def test_a_first_try_that_works_is_not_retried(self):
        self._fake(['ok'])
        text, retried = B.fetch_feed({'url': 'https://example.example/rss'})
        self.assertFalse(retried)
        self.assertEqual(len(self.calls), 1)

    def test_a_500_is_still_retried_once(self):
        # the retry is not gone, it is narrowed: a server error can answer on the second try, a redirect loop
        # cannot answer at all.
        self._fake([self.urllib_error.HTTPError('u', 500, 'Boom', {}, None), 'ok'])
        text, retried = B.fetch_feed({'url': 'https://example.example/rss'})
        self.assertTrue(retried)
        self.assertEqual(len(self.calls), 2)
        self.assertIn('<rss>', text)

    def test_a_500_twice_is_still_logged_as_failed_twice(self):
        self._fake([self.urllib_error.HTTPError('u', 500, 'Boom', {}, None),
                    self.urllib_error.HTTPError('u', 500, 'Boom', {}, None)])
        with self.assertRaises(self.urllib_error.HTTPError) as caught:
            B.fetch_feed({'url': 'https://example.example/rss'})
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(B.redirect_loop(caught.exception))
        row = B.feed_failure(caught.exception)
        self.assertFalse(row['ok'])
        self.assertTrue(row['retried'])
        self.assertTrue(row['error'].startswith('failed twice:'), row['error'])

    def test_a_non_http_failure_is_not_retried(self):
        self._fake([self.urllib_error.URLError('no route')])
        with self.assertRaises(self.urllib_error.URLError):
            B.fetch_feed({'url': 'https://example.example/rss'})
        self.assertEqual(len(self.calls), 1)


class FeedUrlPointsAtTheFeed(unittest.TestCase):
    """a feed URL that answers a redirect page is a feed that can stop working
    without anyone noticing, and the desk then reads as quiet. almountakhab's /rss answers a 266-byte HTML
    meta-refresh page; /feed serves 30 items."""

    def test_almountakhab_points_at_a_feed_and_not_a_redirect_page(self):
        urls = {f['name']: f['url'] for f in B.FEEDS}
        self.assertTrue(urls['almountakhab'].endswith('/feed'), urls['almountakhab'])

class TheWindowIsFixedTest(unittest.TestCase):
    """The display window is two hours, the same on every build and every hour.

    Speed is the product: the strip sits beside a live score, and a four-hour-old headline on it reads as a slow
    app. Measured on the served file at 14:48Z: 43 of its 240 lines were inside 60 minutes, 118 inside 120, 189
    inside 180. A quiet hour showing 43 lines is a strip that scrolls, not one that ran out, so nothing widens
    the window to fill it. The only cap is MAX_ITEMS, and it trims length, never freshness.
    """

    def test_the_window_is_two_hours_until_the_strip_cannot_be_filled(self):
        self.assertEqual(B.DISPLAY_MINUTES, 120)
        self.assertEqual(B.display_minutes(), 120)
        self.assertEqual(B.doc_window({}), 120)
        self.assertEqual(B.doc_window(None), 120)
        self.assertLessEqual(B.DISPLAY_MINUTES, B.DISPLAY_MINUTES_MAX)
        # the ladder is the only thing that widens it, and it says which tier it used
        self.assertEqual(B.DISPLAY_TIERS, (120, B.DISPLAY_MINUTES_MAX))
        self.assertEqual(B.doc_window({'window': {'minutes': B.DISPLAY_MINUTES_MAX}}), B.DISPLAY_MINUTES_MAX)
        # the ladder's ceiling is the guard, and the one window above it is the empty-window fallback. A file
        # naming that window is readable; a file naming any other number above the guard is not, and falls back.
        self.assertEqual(B.doc_window({'window': {'minutes': 360}}), B.DISPLAY_WINDOW_EMPTY)
        self.assertEqual(B.doc_window({'window': {'minutes': 720}}), B.DISPLAY_MINUTES)
        self.assertEqual(B.doc_window({'window': {'minutes': 1440}}), B.DISPLAY_MINUTES)

    def test_the_guard_covers_every_tier_the_ladder_can_pick(self):
        """A guard that checks the first tier only is not a guard.

        Measured 2026-12-10 05:55Z: DISPLAY_TIERS held (120, 360, 1440) while DISPLAY_MINUTES_MAX said 240, and the
        one assert on it compared DISPLAY_TIERS[0] alone. The strip widened to 360 that build and carried 45 lines,
        32 of them older than two hours. The ladder is now built from the guard, so a tier above it cannot be in
        the ladder at all - and a previous file that declared one is not a window this build can name.
        """
        self.assertLessEqual(max(B.DISPLAY_TIERS), B.DISPLAY_MINUTES_MAX)
        self.assertEqual(B.DISPLAY_TIERS[-1], B.DISPLAY_MINUTES_MAX)
        now = B.dt.datetime(2026, 12, 10, 2, 0, tzinfo=B.dt.timezone.utc)
        rows = [{'published_at': (now - B.dt.timedelta(minutes=2000 + i)).strftime('%Y-%m-%dT%H:%M:%SZ')}
                for i in range(3)]
        for previous in (None, 360, 1440, B.DISPLAY_MINUTES_MAX):
            chosen = B.choose_display_window(rows, now)['minutes'] if previous is None \
                else B.choose_display_window(rows, now, previous)['minutes']
            # the ladder still stops at the guard; the one road above it is the empty-window fallback, and it
            # has to name itself
            self.assertIn(chosen, B.DISPLAY_TIERS + (B.DISPLAY_WINDOW_EMPTY,), 'previous=%s' % previous)
            if chosen > B.DISPLAY_MINUTES_MAX:
                self.assertEqual(chosen, B.DISPLAY_WINDOW_EMPTY, 'previous=%s' % previous)

    def test_a_thin_hour_reaches_for_older_lines_and_a_full_one_does_not(self):
        now = B.dt.datetime(2026, 12, 10, 2, 0, tzinfo=B.dt.timezone.utc)

        def at(minutes):
            return (now - B.dt.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')

        floor = B.CONTENT_FLOOR_ITEMS
        full = [{'published_at': at(10 + i)} for i in range(floor)]
        self.assertEqual(B.choose_display_window(full, now)['minutes'], 120)
        # the fresh tier is short of the floor and the next tier holds it
        thin = ([{'published_at': at(10 + i)} for i in range(3)]
                + [{'published_at': at(200 + i)} for i in range(floor - 3)])
        chosen = B.choose_display_window(thin, now)
        # the fresh tier is short of the floor, the next one holds it, and the ladder stops there
        self.assertEqual(chosen['minutes'], B.DISPLAY_MINUTES_MAX)
        self.assertEqual(chosen['first_window_items'], 3)
        self.assertEqual(chosen['items'], floor)
        # nothing reaches the floor at any tier: the window opens to the build window instead of serving three
        # lines and calling it a strip
        empty = [{'published_at': at(2000 + i)} for i in range(3)]
        self.assertEqual(B.choose_display_window(empty, now)['minutes'], B.DISPLAY_WINDOW_EMPTY)


class TheStripDoesNotChangeSizeEveryBuild(unittest.TestCase):
    """A window is kept until a narrower one holds twice the floor.

    Measured 2026-12-10 04:07Z: the narrow tier held 5 lines, the gate went red on those 5, and the wider tier held
    167 from 23 sources. With the floor at 5 and a bare comparison the strip would have flipped between the two on
    consecutive builds as a single line aged out or arrived - a screen that changes size every five minutes.
    """

    NOW = B.dt.datetime(2026, 12, 10, 2, 0, tzinfo=B.dt.timezone.utc)

    def rows(self, inside_narrow):
        def at(minutes):
            return (self.NOW - B.dt.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')
        return [{'published_at': at(10 + i)} for i in range(inside_narrow)]

    def test_a_widened_window_is_kept_while_the_narrow_one_only_just_holds_the_floor(self):
        rows = self.rows(B.CONTENT_FLOOR_ITEMS + 5)
        self.assertEqual(B.choose_display_window(rows, self.NOW)['minutes'], 120)
        self.assertEqual(B.choose_display_window(rows, self.NOW, B.DISPLAY_MINUTES_MAX)['minutes'],
                         B.DISPLAY_MINUTES_MAX)

    def test_it_comes_back_when_the_narrow_window_is_really_full(self):
        rows = self.rows(B.CONTENT_FLOOR_ITEMS * 2)
        self.assertEqual(B.choose_display_window(rows, self.NOW, B.DISPLAY_MINUTES_MAX)['minutes'], 120)

    def test_the_previous_window_is_read_from_the_file_it_publishes(self):
        self.assertEqual(B.doc_window({'window': {'minutes': B.DISPLAY_MINUTES_MAX}}), B.DISPLAY_MINUTES_MAX)

    def test_the_ladder_and_the_gate_read_one_floor(self):
        self.assertFalse(hasattr(B, 'DISPLAY_MIN_LINES'),
                         'the floor lives in CONTENT_FLOOR_ITEMS; a second copy is how the two answers drift')

    def test_the_file_states_the_window_it_used(self):
        rows = distinct_rows(B.CONTENT_FLOOR_ITEMS)
        stats = {}
        items, _ = B.build({'chan': rows}, NOW, stats=stats)
        self.assertTrue(items)
        self.assertEqual(stats['window']['minutes'], 120)

    def test_a_thin_hour_reaches_for_the_older_line_and_marks_it(self):
        # two fresh rows and one from three hours back, and nothing else in the day: the strip cannot be filled
        # from two hours, so the ladder takes the third and the row carries past_window. 2026-12-10: a
        # screen of two lines reads as a broken screen, and an honest age on an older line beats a blank strip.
        rows = [((NOW - B.dt.timedelta(minutes=30 + i)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                 'مباراة الأهلي وبيراميدز في الدوري المصري رقم %d' % i) for i in range(2)]
        rows.append(((NOW - B.dt.timedelta(minutes=200)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                     'مباراة ريال مدريد وإشبيلية في الليغا منذ ثلاث ساعات'))
        stats = {}
        items, _ = B.build({'chan': rows}, NOW, stats=stats)
        # three lines is below the floor at every ladder tier, so the window opens to the build window and the
        # strip is not left blank. The three-hour line is inside the fresh window (240), so it is not flagged;
        # the flag is drawn at the fresh boundary, not at whatever window the build used.
        self.assertEqual(stats['window']['minutes'], B.DISPLAY_WINDOW_EMPTY)
        self.assertTrue(stats['window']['empty_window'])
        self.assertEqual(len(items), 3)
        reached = [i for i in items if 'إشبيلية' in i['title_ar']]
        self.assertEqual(len(reached), 1)
        self.assertTrue(reached[0].get('past_window'))
        self.assertFalse(reached[0].get('outside_fresh_window'))

    def test_a_fed_strip_does_not_serve_the_ten_hour_old_headline(self):
        rows = distinct_rows(B.CONTENT_FLOOR_ITEMS)
        rows.append(((NOW - B.dt.timedelta(minutes=600)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                     'مباراة ريال مدريد وإشبيلية في الليغا منذ عشرة ساعات'))
        stats = {}
        items, _ = B.build({'chan': rows}, NOW, stats=stats)
        self.assertEqual(stats['window']['minutes'], 120)
        self.assertNotIn('إشبيلية', ' '.join(i['title_ar'] for i in items))


class BodyBackfillTest(unittest.TestCase):
    """«الخبر ينزل كامل». Measured on the served file at 09:34Z: 201 items, 66 with a
    body, and every item without one was older than the ones with one - the body is fetched when a line is first
    built and never again, so a carried story keeps the nothing it got."""

    def test_a_story_with_no_body_gets_one(self):
        items = [{'url': 'https://www.youm7.com/story/1', 'title_ar': 'خبر', 'body_ar': ''}]
        c = {}
        B.backfill_bodies(items, c, fetch=lambda url, title, c: 'نص الخبر كامل')
        self.assertEqual(items[0]['body_ar'], 'نص الخبر كامل')
        self.assertEqual(c['backfilled'], 1)

    def test_a_story_that_already_has_a_body_is_not_fetched_again(self):
        calls = []
        items = [{'url': 'https://www.youm7.com/story/1', 'title_ar': 'خبر', 'body_ar': 'موجود'}]
        B.backfill_bodies(items, {}, fetch=lambda url, title, c: calls.append(url))
        self.assertEqual(calls, [])
        self.assertEqual(items[0]['body_ar'], 'موجود')

    def test_the_backfill_has_its_own_budget(self):
        # sharing the first pass's budget would starve it: an ordinary morning build spends all ten on new lines
        # 2026-12-10: the rows carry a desk the map can read, because a desk it cannot read is now skipped instead
        # of spending a slot - the budget this test pins is the budget of a row that can actually be filled.
        calls = []
        items = [{'url': 'https://www.youm7.com/story/%d' % i, 'title_ar': 'خبر %d' % i, 'body_ar': ''}
                 for i in range(30)]
        c = {'attempted': 10}
        B.backfill_bodies(items, c, fetch=lambda url, title, c: calls.append(url) or 'نص')
        self.assertEqual(len(calls), B.ARTICLE_BACKFILL_PER_BUILD)
        self.assertEqual(c['backfill_attempted'], B.ARTICLE_BACKFILL_PER_BUILD)
        self.assertEqual(c['attempted'], 10)      # the first pass's counter is untouched

    def test_a_desk_we_cannot_read_is_not_counted_as_filled(self):
        items = [{'url': 'https://news.google.com/rss/articles/xyz', 'title_ar': 'خبر', 'body_ar': ''}]
        c = {}
        B.backfill_bodies(items, c, fetch=lambda url, title, c: None)
        self.assertEqual(c['backfilled'], 0)
        self.assertEqual(items[0]['body_ar'], '')

    def test_an_item_with_no_url_is_skipped(self):
        items = [{'title_ar': 'خبر', 'body_ar': ''}]
        c = {}
        B.backfill_bodies(items, c, fetch=lambda url, title, c: 'نص')
        self.assertEqual(c['backfill_attempted'], 0)

class BodyKindTest(unittest.TestCase):
    """«رقم بيقيس حاجة مش المفروض تتقاس بيفضل يبان عطل». Measured on the served file at
    09:34Z: 135 of 201 rows had no body and 27 of those were t.me posts with no page to read at all."""

    def test_a_channel_post_with_no_text_is_not_called_a_post(self):
        # 2026-12-10: this test used to pin the opposite, because a t.me url was enough to write `post`. Measured on
        # the served file at 13:43Z: 14 rows said `post` and carried no `body_ar` key at all, and all 14 opened on
        # t.me are a single sentence - the channel published a headline, nothing was lost, and the label was the
        # only thing wrong. The label now answers "does this row carry text".
        items = [{'url': 'https://t.me/mercato077/165091', 'source': 'mercato077', 'title_ar': 'خبر'}]
        c = {}
        B.label_body_kind(items, c)
        self.assertEqual(items[0]['body_kind'], 'none')
        self.assertEqual(c['no_body_posts'], 1)
        self.assertEqual(c['no_body_articles'], 0)

    def test_a_channel_post_that_carries_text_is_still_a_post(self):
        items = [{'url': 'https://t.me/mercato077/165091', 'source': 'mercato077',
                  'title_ar': 'خبر', 'body_ar': 'نص أطول من العنوان بكثير' }]
        c = {}
        B.label_body_kind(items, c)
        self.assertEqual(items[0]['body_kind'], 'post')
        self.assertEqual(c['no_body_posts'], 0)
        self.assertEqual(c['articles_with_body'], 0, 'a post is not an article and stays out of the article ratio')

    def test_the_body_counts_reach_the_served_health_block(self):
        # 2026-12-10: the builder counted these rows and kept the numbers in memory, so a reader of news.json had to
        # recount them by hand. Twice in one day, once by the person who asked for the counter.
        import datetime as dt
        h = B.source_health_block(dt.datetime(2026, 12, 10, 13, 0), {}, {}, [], {}, {},
                                  {'no_body_posts': 14, 'no_body_articles': 13})
        self.assertEqual(h['body_counts']['no_body_posts'], 14)
        self.assertEqual(h['body_counts']['no_body_articles'], 13)

    def test_an_article_with_a_body_says_so(self):
        items = [{'url': 'https://www.youm7.com/story/1', 'source': 'youm7_sport', 'body_ar': 'نص'}]
        c = {}
        B.label_body_kind(items, c)
        self.assertEqual(items[0]['body_kind'], 'article')
        self.assertEqual(c['no_body_articles'], 0)

    def test_an_article_without_a_body_is_counted_as_one(self):
        items = [{'url': 'https://www.youm7.com/story/1', 'source': 'youm7_sport', 'body_ar': ''}]
        c = {}
        B.label_body_kind(items, c)
        self.assertEqual(items[0]['body_kind'], 'none')
        self.assertEqual(c['no_body_articles'], 1)
        self.assertEqual(c['no_body_posts'], 0)

    def test_the_desks_with_no_publisher_list_say_so_on_the_row(self):
        items = [{'url': 'https://news.google.com/rss/articles/x', 'source': 'filgoal', 'body_ar': ''},
                 {'url': 'https://news.google.com/rss/articles/y', 'source': 'kooora', 'body_ar': ''}]
        c = {'publisher_probe': {'kooora': {'code': 200, 'checked_at': 'T'}}}
        B.label_body_kind(items, c)
        self.assertIs(items[0]['publisher_list'], False)
        self.assertIs(items[1]['publisher_list'], True)
        self.assertEqual(c['publisher_list'], {'filgoal': 1})

    def test_every_desk_is_on_one_of_the_three_lists(self):
        for name in ('elwatannews', 'kooora', 'yallakora'):
            self.assertIn(name, B.PUBLISHER_LIST)
        self.assertNotIn('aljazeera_sport', B.PUBLISHER_LIST)
        self.assertIn('aljazeera_sport', B.POLICY_CLOSED)
        for name in ('filgoal', 'shorouknews'):
            self.assertIn(name, B.NO_USABLE_LIST)
            self.assertTrue(B.NO_USABLE_LIST[name])
        # every desk the mirror carries is asked once a build, whichever list it is on
        for name in ('elwatannews', 'kooora', 'yallakora', 'btolat',
                     'almasryalyoum', 'alarabiya_sport', 'filgoal', 'shorouknews'):
            self.assertIn(name, B.PUBLISHER_PROBE)

    def test_the_probe_asks_each_desk_once_and_stamps_the_answer(self):
        # «طلب واحد لكل ناشِر (٩ طلبات، رخيصة)»
        asked = []

        def fetch(url):
            asked.append(url)
            return 200 if 'youm7' in url else 403

        c = {}
        got = B.probe_publishers(c, fetch=fetch, now='2026-12-09T09:50:00Z')
        self.assertEqual(len(asked), len(B.PUBLISHER_PROBE))
        self.assertEqual(len(set(asked)), len(asked))
        self.assertEqual(got['kooora'], {'code': 403, 'checked_at': '2026-12-09T09:50:00Z',
                                         'article_unreachable': True})

    def test_a_probe_that_cannot_open_the_reader_page_says_so(self):
        # measured 2026-12-10: yallakora's sitemap answered 200 while its front page and every article answered
        # 403. A row that borrows that 200 vouches for a desk nothing can be read from.
        c = {}
        got = B.probe_publishers(c, fetch=lambda url: 403, now='2026-12-10T12:40:00Z')
        for desk, row in got.items():
            self.assertEqual(row['code'], 403)
            self.assertIs(row['article_unreachable'], True)

    def test_a_probe_that_opens_the_reader_page_carries_no_such_flag(self):
        c = {}
        got = B.probe_publishers(c, fetch=lambda url: 200, now='2026-12-10T12:40:00Z')
        for desk, row in got.items():
            self.assertNotIn('article_unreachable', row)

    def test_no_probe_asks_a_sitemap(self):
        # the sitemap lists urls; it is not a page, and its 200 says nothing about the pages it lists
        for desk, url in B.PUBLISHER_PROBE.items():
            self.assertNotIn('sitemap', url, '%s still probes a sitemap' % desk)

    def test_a_known_list_opens_only_when_the_network_answered(self):
        items = [{'url': 'https://news.google.com/rss/articles/x', 'source': 'elwatannews', 'body_ar': ''}]
        c = {'publisher_probe': {'elwatannews': {'code': 200, 'checked_at': 'T'}}}
        B.label_body_kind(items, c)
        self.assertIs(items[0]['publisher_list'], True)
        c = {'publisher_probe': {'elwatannews': {'code': 403, 'checked_at': 'T'}}}
        B.label_body_kind(items, c)
        self.assertIsNone(items[0]['publisher_list'])
        self.assertEqual(c['publisher_list_unprobed'], {'elwatannews': 1})

    def test_a_desk_with_a_broken_list_stays_false_even_when_it_answers_200(self):
        # filgoal answers 200 and its sitemap has been frozen at 2025-12-30 since: reachable is not the question
        items = [{'url': 'https://news.google.com/rss/articles/x', 'source': 'filgoal', 'body_ar': ''}]
        c = {'publisher_probe': {'filgoal': {'code': 200, 'checked_at': 'T'}}}
        B.label_body_kind(items, c)
        self.assertIs(items[0]['publisher_list'], False)

    def test_a_desk_that_was_never_asked_is_unknown_not_closed(self):
        # the fault this pins: a static list wrote "closed" over a 403 measured from one sandbox, and 26 rows
        # stayed closed forever because nobody asked again
        items = [{'url': 'https://news.google.com/rss/articles/x', 'source': 'btolat', 'body_ar': ''}]
        c = {'publisher_probe': {'btolat': {'code': 403, 'checked_at': 'T'}}}
        B.label_body_kind(items, c)
        self.assertIsNone(items[0]['publisher_list'])
        self.assertEqual(c['publisher_list'], {})

class BodyBudgetFollowsTheClock(unittest.TestCase):
    """Owner 2026-12-10: «الأحدث الأول». The cap was spent inside the per-feed loop, so which stories got a body
    depended on the order the feeds were read, not on publication time."""

    def _cands(self):
        return [
            ({'published_at': '2026-12-10T08:00:00Z', 'title_ar': 'قديم', 'url': 'https://www.kooora.com/a'},
             'https://www.kooora.com/a'),
            ({'published_at': '2026-12-10T11:50:00Z', 'title_ar': 'جديد', 'url': 'https://www.kooora.com/b'},
             'https://www.kooora.com/b'),
            ({'published_at': '2026-12-10T10:00:00Z', 'title_ar': 'وسط', 'url': 'https://www.kooora.com/c'},
             'https://www.kooora.com/c'),
        ]

    def test_the_newest_story_is_filled_first(self):
        seen = []

        def fetch(url, title, counter):
            seen.append(title)
            return 'متن'

        c = {}
        B.fill_bodies_newest_first(self._cands(), c, fetch=fetch, limit=1)
        self.assertEqual(seen, ['جديد'])
        self.assertEqual(c['attempted'], 1)
        self.assertEqual(c['with_body'], 1)

    def test_the_budget_is_spent_in_publication_order(self):
        seen = []
        B.fill_bodies_newest_first(self._cands(), {}, fetch=lambda u, t, c: seen.append(t) or 'متن', limit=3)
        self.assertEqual(seen, ['جديد', 'وسط', 'قديم'])

    def test_a_row_that_already_has_its_page_is_not_asked_again(self):
        cands = [({'published_at': '2026-12-10T12:00:00Z', 'title_ar': 'x', 'url': 'https://www.kooora.com/x',
                   'body_from': 'page', 'body_ar': 'متن'}, 'https://www.kooora.com/x')]
        seen = []
        B.fill_bodies_newest_first(cands, {}, fetch=lambda u, t, c: seen.append(t) or 'متن')
        self.assertEqual(seen, [])

    def test_a_desk_with_no_container_marker_costs_nothing(self):
        cands = [({'published_at': '2026-12-10T12:00:00Z', 'title_ar': 'x',
                   'url': 'https://t.me/chan/1'}, 'https://t.me/chan/1')]
        c = {}
        B.fill_bodies_newest_first(cands, c, fetch=lambda u, t, cc: 'متن')
        self.assertEqual(c.get('attempted', 0), 0)
        self.assertEqual(c.get('with_body', 0), 0)

    def test_a_line_whose_only_content_is_an_unread_picture_is_not_served(self):
        # 2026-12-11 (parent): measured on the served file at 00:56Z - 3 rows carried `body_have: image` and no
        # `body_ar` at all, so the strip showed a caption for a picture nobody had read. The row leaves the file
        # and the number is written, so the loss is visible instead of the rows going quiet.
        row = {'id': 'x1', 'title_ar': 'تشكيلة الأهلي أمام الزمالك في الدوري المصري',
               'published_at': '2026-12-06T21:00:00Z', 'has_image': True}
        kept, _ = B.drop_unread_picture_rows([row], [], {})
        self.assertEqual(kept, [])

    def test_a_picture_that_was_read_into_a_lineup_stays(self):
        row = {'id': 'x2', 'title_ar': 'تشكيلة الأهلي أمام الزمالك في الدوري المصري',
               'published_at': '2026-12-06T21:00:00Z', 'has_image': True,
               'body_ar': 'التشكيلة من الرسم: محمد الشناوي، محمد هاني'}
        stats = {}
        kept, _ = B.drop_unread_picture_rows([row], [], stats)
        self.assertEqual(kept, [row])
        self.assertEqual((stats.get('body') or {}).get('unread_pictures'), 0)

    def test_the_dropped_row_is_counted(self):
        row = {'id': 'x3', 'title_ar': 'صور من مران الأهلي اليوم', 'published_at': '2026-12-06T21:00:00Z',
               'has_image': True}
        stats = {}
        B.drop_unread_picture_rows([row], [], stats)
        self.assertEqual((stats.get('body') or {}).get('unread_pictures'), 1)

    def test_build_collects_candidates_and_fetches_nothing(self):
        # build() must stay pure: the request belongs to the pass that can see the whole build's candidates
        rows = [('2026-12-10T11:00:00Z', 'خبر كوورة جديد عن الأهلي والزمالك', 'https://www.kooora.com/1')]
        cands = []
        old = B.article_body
        B.article_body = lambda *a, **k: self.fail('build() fetched a page')
        try:
            items, _ = B.build({}, B.dt.datetime(2026, 12, 10, 12, 0, tzinfo=B.dt.timezone.utc),
                               feeds=[{'name': 'kooora', 'publish': True, 'rows': rows}],
                               articles={}, body_candidates=cands)
        finally:
            B.article_body = old
        self.assertEqual(len(cands), 1)
        self.assertNotIn('body_from', items[0])

class SitemapBodyTest(unittest.TestCase):
    """«لو طابقت عنوان غلط، البودي اللي هيطلع خبر تاني. والبودي الغلط أسوأ من الفاضي
    بكتير». So one exact match after normalisation fills a row; two candidates is a skip, never a pick."""

    LIST = ('<url><loc>https://www.elwatannews.com/news/details/1</loc>'
            '<news:title>ملف يلا كورة.. غرامة واعتراض</news:title></url>'
            '<url><loc>https://www.elwatannews.com/news/details/2</loc>'
            '<news:title>خبر تاني خالص</news:title></url>')

    def _items(self, title='ملف يلا كورة.. غرامة واعتراض', **kw):
        d = {'url': 'https://news.google.com/rss/articles/x', 'source': 'elwatannews',
             'title_ar': title, 'body_ar': '', 'body_kind': 'none'}
        d.update(kw)
        return [d]

    def test_one_exact_match_fills_the_row_and_takes_the_publisher_url(self):
        items = self._items()
        c = {}
        B.sitemap_body(items, c, fetch_list=lambda u: self.LIST,
                       fetch_body=lambda u, t, c: 'نص الخبر من الناشر')
        self.assertEqual(items[0]['body_ar'], 'نص الخبر من الناشر')
        self.assertEqual(items[0]['url'], 'https://www.elwatannews.com/news/details/1')
        self.assertEqual(c['sitemap_matched'], 1)
        self.assertEqual(c['sitemap_raw_diff'], 0)

    def test_two_candidates_are_skipped_not_picked(self):
        lst = self.LIST + ('<url><loc>https://www.elwatannews.com/news/details/3</loc>'
                           '<news:title>ملف يلا كورة.. غرامة واعتراض</news:title></url>')
        items = self._items()
        c = {}
        B.sitemap_body(items, c, fetch_list=lambda u: lst, fetch_body=lambda u, t, c: 'نص')
        self.assertEqual(items[0]['body_ar'], '')
        self.assertEqual(c['sitemap_ambiguous'], 1)
        self.assertEqual(c['sitemap_matched'], 0)

    def test_no_candidate_is_counted_as_missing(self):
        items = self._items(title='عنوان مش موجود في الليستة')
        c = {}
        B.sitemap_body(items, c, fetch_list=lambda u: self.LIST, fetch_body=lambda u, t, c: 'نص')
        self.assertEqual(c['sitemap_missing'], 1)

    def test_a_match_whose_raw_title_differs_is_counted(self):
        items = self._items(title='ملف يلا كورة.. غرامة وإعتراض')
        c = {}
        B.sitemap_body(items, c, fetch_list=lambda u: self.LIST, fetch_body=lambda u, t, c: 'نص')
        self.assertEqual(c['sitemap_matched'], 1)
        self.assertEqual(c['sitemap_raw_diff'], 1)

    def test_a_channel_post_is_not_looked_up(self):
        items = self._items(url='https://t.me/mercato077/1', source='mercato077', body_kind='post')
        c = {}
        B.sitemap_body(items, c, fetch_list=lambda u: self.LIST, fetch_body=lambda u, t, c: 'نص')
        self.assertEqual(c['sitemap_matched'], 0)

    def test_a_match_without_a_body_is_not_counted_as_filled(self):
        items = self._items()
        c = {}
        B.sitemap_body(items, c, fetch_list=lambda u: self.LIST, fetch_body=lambda u, t, c: None)
        self.assertEqual(c['sitemap_matched'], 0)
        self.assertEqual(c['sitemap_no_body'], 1)
        self.assertEqual(items[0]['url'], 'https://news.google.com/rss/articles/x')

    def test_the_sitemap_road_has_its_own_budget(self):
        asked = []
        items = [{'url': 'https://news.google.com/rss/articles/%d' % i, 'source': 'elwatannews',
                  'title_ar': 'ملف يلا كورة.. غرامة واعتراض', 'body_ar': '', 'body_kind': 'none'}
                 for i in range(30)]
        B.sitemap_body(items, {}, fetch_list=lambda u: self.LIST,
                       fetch_body=lambda u, t, c: asked.append(u) or 'نص')
        self.assertEqual(len(asked), B.ARTICLE_SITEMAP_PER_BUILD)

    def test_a_desk_with_no_known_list_is_never_looked_up(self):
        # the example desk is one that still has no publisher list: btolat was the example until its own news
        # sitemap was measured and added (2026-12-09 22:46Z), and a desk that has a list would make this test
        # assert the opposite of what it is here to check
        items = self._items(source='almasryalyoum')
        c = {}
        B.sitemap_body(items, c, fetch_list=lambda u: self.LIST, fetch_body=lambda u, t, c: 'نص')
        self.assertEqual(c['sitemap_matched'], 0)
        self.assertEqual(c['sitemap_missing'], 0)

class TheScreenWindowDecidesNothingAboutReading(unittest.TestCase):
    """2026-12-10: one number for what shows was deciding which address is read, in three places.

    `c101` fixed the file cut, `c155` the list gate, and this is the third: the alternate switch. A desk whose
    newest row is four hours old is not stopped - the ladder still has three hours of it to show - and the run
    must not replace its rows with another address's on the strength of the screen window.
    """

    NOW = B.dt.datetime(2026, 12, 10, 3, 52, tzinfo=B.dt.timezone.utc)

    def rows(self, minutes_ago):
        at = (self.NOW - B.dt.timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')
        return [(at, 'خبر عن الأهلي في الدوري', 'https://www.kooora.com/a')]

    def test_a_desk_four_hours_old_is_not_a_desk_to_replace(self):
        self.assertFalse(B.feed_content_is_stale(self.rows(249), self.NOW))

    def test_a_desk_with_nothing_in_the_day_is(self):
        self.assertTrue(B.feed_content_is_stale(self.rows(25 * 60), self.NOW))

    def test_a_desk_with_no_rows_at_all_is(self):
        self.assertTrue(B.feed_content_is_stale([], self.NOW))


class TheMirrorOnlyDesksAreOneNamedLine(unittest.TestCase):
    """A reader a month from now has to see seven desks on the mirror, not one quiet desk."""

    def test_the_line_names_every_desk(self):
        rows = {'kooora': {'ok': True, 'rows': 30, 'mirror_only': 30, 'served_by': 'mirror', 'items_kept': 0},
                'aljazeera_sport': {'ok': True, 'rows': 30, 'mirror_only': 30, 'served_by': 'mirror',
                                    'items_kept': 0}}
        block = B.source_health_block(B.dt.datetime(2026, 12, 10, 3, 52, tzinfo=B.dt.timezone.utc),
                                      {}, rows, [], {}, {}, {})
        self.assertEqual(block['mirror_only_desks']['count'], 2)
        self.assertEqual(block['mirror_only_desks']['names'], ['kooora', 'aljazeera_sport'])
        self.assertIn('mirror_only_desks: 2 (kooora, aljazeera_sport)', block['mirror_only_desks']['line'])


class TheListDecidesWhichAddressIsRead(unittest.TestCase):
    """2026-12-10: a desk with a usable list is served by its list, not by a mirror that cannot publish.

    Measured 03:52Z: kooora's list answered 200 with 268 rows and 107 publishable inside the day, newest four hours
    old; the build served its mirror instead, thirty rows all dropped as `mirror_link`, zero on the screen. The
    screen window had closed the gate on a list that was the only road out.
    """

    NOW = B.dt.datetime(2026, 12, 10, 3, 52, tzinfo=B.dt.timezone.utc)

    def rows(self, minutes_ago, n=3, mirror=False):
        out = []
        for i in range(n):
            at = (self.NOW - B.dt.timedelta(minutes=minutes_ago + i)).strftime('%Y-%m-%dT%H:%M:%SZ')
            url = 'https://news.google.com/rss/articles/x%d' % i if mirror else 'https://www.kooora.com/a%d' % i
            out.append((at, 'عنوان %d' % i, url))
        return out

    def test_a_list_four_hours_old_beats_a_mirror_that_cannot_publish(self):
        # `mirror_rows` is the mirror rows that can still publish, which for a Google News mirror is none of them:
        # every row is a mirror link and the policy drops it. kooora at 03:52Z is exactly this shape.
        self.assertTrue(B.list_serves(self.rows(249, 10), [], self.NOW))

    def test_an_empty_list_leaves_the_mirror(self):
        self.assertFalse(B.list_serves([], self.rows(5, 30, mirror=True), self.NOW))

    def test_a_list_older_than_the_build_window_is_not_a_list(self):
        self.assertFalse(B.list_serves(self.rows(25 * 60, 10), self.rows(5, 30, mirror=True), self.NOW))

    def test_a_mirror_that_can_publish_and_is_fresher_keeps_the_desk(self):
        self.assertFalse(B.list_serves(self.rows(120, 10), self.rows(5, 30), self.NOW))


class PublisherListTest(unittest.TestCase):
    """«الميرور بيأخّر الأخبار ساعات. المصدر الأساسي يبقى ليستة الناشر نفسه». Measured
    the same morning: aljazeera's own list had a 07:40Z story while the mirror's newest row was 00:00Z."""

    XML = ('<urlset><url><loc>https://www.aljazeera.net/sport/2026/12/9/a</loc>'
           '<news:news><news:publication_date>2026-12-09T07:40:06+00:00</news:publication_date>'
           '<news:title>خبر رياضة جديد</news:title></news:news></url>'
           '<url><loc>https://www.aljazeera.net/sport/2026/12/8/b</loc>'
           '<news:news><news:publication_date>2026-12-08T22:00:00+00:00</news:publication_date>'
           '<news:title>خبر أقدم</news:title></news:news></url></urlset>')

    def test_a_list_gives_time_title_and_the_publisher_url(self):
        rows = B.parse_publisher_list(self.XML, {'name': 'aljazeera_sport'})
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], '2026-12-09T07:40:06Z')
        self.assertEqual(rows[0][1], 'خبر رياضة جديد')
        self.assertEqual(rows[0][2], 'https://www.aljazeera.net/sport/2026/12/9/a')
        self.assertFalse(rows[0][3])
        self.assertEqual([r[0] for r in rows], sorted([r[0] for r in rows], reverse=True))

    def test_a_bare_day_falls_back_to_lastmod_for_the_time_of_day(self):
        xml = ('<urlset><url><loc>https://www.yallakora.com/n/1</loc>'
               '<news:news><news:publication_date>2026-12-09</news:publication_date>'
               '<news:title>خبر يلا كورة</news:title></news:news>'
               '<lastmod>2026-12-09T02:25:58+00:00</lastmod></url></urlset>')
        rows = B.parse_publisher_list(xml, {'name': 'yallakora'})
        self.assertEqual(rows[0][0], '2026-12-09T02:25:58Z')

    def test_an_undated_row_is_counted_not_dropped_quietly(self):
        xml = ('<urlset><url><loc>https://www.aljazeera.net/sport/x</loc>'
               '<news:news><news:title>بلا تاريخ</news:title></news:news></url></urlset>')
        diag = {}
        rows = B.parse_publisher_list(xml, {'name': 'aljazeera_sport'}, diag)
        self.assertEqual(rows, [])
        self.assertEqual(diag.get('undated'), 1)

    def test_the_four_desks_that_have_a_list_declare_it(self):
        for name in ('elwatannews', 'kooora', 'yallakora'):
            self.assertIn(name, B.PUBLISHER_LIST)
        # aljazeera_sport declares its list and is held out by policy (body_match False)
        for f in B.FEEDS:
            if f.get('list_url') and f.get('body_match', True):
                self.assertEqual(B.PUBLISHER_LIST[f['name']], f['list_url'])



class ListLocalOffset(unittest.TestCase):
    """A publisher that labels its own wall clock as UTC is not two hours fresher than it is."""

    def test_yallakora_list_time_is_shifted_to_utc(self):
        import datetime as dt
        xml = ('<?xml version="1.0" encoding="UTF-8"?><urlset>'
               '<url><loc>https://www.yallakora.com/a/news/1/x/</loc>'
               '<news:news><news:publication_date>2026-12-09</news:publication_date>'
               '<news:title>خبر</news:title></news:news>'
               '<lastmod>2026-12-09T02:25:58+00:00</lastmod></url></urlset>')
        desk = {'name': 'yallakora', 'lang': 'ar', 'publish': True, 'kind': 'sitemap',
                'list_local_offset_hours': 2}
        rows = B.parse_publisher_list(xml, desk, {})
        self.assertEqual(len(rows), 1)
        # the story's own page says 02:25 ص Cairo = 00:25Z, and that is what the row must carry
        self.assertEqual(rows[0][0], '2026-12-09T00:25:58Z')

    def test_a_list_without_the_offset_keeps_the_stamp_it_was_given(self):
        import datetime as dt
        xml = ('<?xml version="1.0" encoding="UTF-8"?><urlset>'
               '<url><loc>https://www.elwatannews.com/news/1</loc>'
               '<news:news><news:publication_date>2026-12-09T02:25:58+00:00</news:publication_date>'
               '<news:title>خبر</news:title></news:news></url></urlset>')
        desk = {'name': 'elwatannews', 'lang': 'ar', 'publish': True, 'kind': 'sitemap'}
        rows = B.parse_publisher_list(xml, desk, {})
        self.assertEqual(rows[0][0], '2026-12-09T02:25:58Z')


class ChannelNewest(unittest.TestCase):
    def _page(self, stamps):
        return ''.join('<div class="tgme_widget_message_wrap"><div data-post="c/%d"></div>'
                       '<div class="tgme_widget_message_text">x%d</div><time datetime="%s"></time></div>' % (i, i, st)
                       for i, st in enumerate(stamps))

    def test_page_order_is_oldest_first_so_newest_is_the_max(self):
        rows = B.parse_channel(self._page(['2026-12-08T21:40:00+00:00', '2026-12-09T08:26:45+00:00',
                                          '2026-12-08T22:45:00+00:00']), {})
        self.assertEqual(max(r[0] for r in rows), '2026-12-09T08:26:45Z')
        self.assertNotEqual(rows[0][0], '2026-12-09T08:26:45Z')

    def test_the_pause_is_the_clock_not_a_list(self):
        # 2026-12-09: the manual pause list is gone - a channel quiet for CHANNEL_PAUSE_HOURS is paused
        # by the clock and comes back on its first new post. What is left of the old mechanism is the record.
        self.assertNotIn('ZTT9I', B.CHANNELS)
        self.assertEqual([c['name'] for c in B.CHANNELS_PAUSED_RECORD], ['ZTT9I'])
        self.assertEqual(B.CHANNEL_PAUSE_HOURS, 48)
        self.assertFalse(hasattr(B, 'CHANNELS_PAUSED'))


class ListAhead(unittest.TestCase):
    def test_a_mirror_that_is_not_old_but_is_behind_loses_to_the_list(self):
        mirror = [('2026-12-09T07:40:00Z', 'a', 'u', False)]
        lst = [('2026-12-09T11:31:00Z', 'b', 'u2', False)]
        self.assertTrue(B.list_is_ahead(lst, mirror))

    def test_a_gap_under_the_margin_keeps_the_mirror(self):
        mirror = [('2026-12-09T11:20:00Z', 'a', 'u', False)]
        lst = [('2026-12-09T11:35:00Z', 'b', 'u2', False)]
        self.assertFalse(B.list_is_ahead(lst, mirror))

    def test_empty_cases(self):
        self.assertFalse(B.list_is_ahead([], [('2026-12-09T11:20:00Z', 'a', 'u', False)]))
        self.assertTrue(B.list_is_ahead([('2026-12-09T11:35:00Z', 'b', 'u2', False)], []))

    def test_aljazeera_news_road_is_the_mirror_only(self):
        d = next(f for f in B.FEEDS if f['name'] == 'aljazeera_sport')
        self.assertIs(d['list_news'], False)
        for n in ('elwatannews', 'kooora', 'yallakora'):
            self.assertTrue(next(f for f in B.FEEDS if f['name'] == n).get('list_news', True))


class AljazeeraNotCrawled(unittest.TestCase):
    def test_no_sitemap_read_for_news_bodies_or_probe(self):
        d = next(f for f in B.FEEDS if f['name'] == 'aljazeera_sport')
        self.assertIs(d['list_news'], False)
        self.assertIs(d['body_match'], False)
        self.assertIn('list_url', d)
        self.assertNotIn('aljazeera_sport', B.PUBLISHER_PROBE)
        self.assertEqual(B.sitemap_titles('aljazeera_sport', fetch=lambda u: self.fail('fetched ' + u)), {})

    def test_its_rows_are_labelled_closed_by_policy(self):
        items = [{'url': 'https://news.google.com/rss/articles/x', 'source': 'aljazeera_sport', 'body_ar': ''}]
        c = {}
        B.label_body_kind(items, c)
        self.assertIs(items[0]['publisher_list'], False)


class AljazeeraHasNoBodyContainer(unittest.TestCase):
    def test_no_container_for_a_publisher_we_do_not_read(self):
        self.assertNotIn('aljazeera.net', [h for h, _ in B.ARTICLE_CONTAINERS])


class AFeedRowCarriesTheSameVerdictAsSourceHealth(unittest.TestCase):
    """A desk's state exists in one place or it does not exist at all.

    Measured 2026-12-09 22:03Z on the served file: source_health.mirror_only named nine desks with 30 mirror rows
    each, and all nine still read ok or stale in feed_sources. The two lists described the same desk differently,
    and the screen that reads feed_sources showed nine desks publishing normally while none of their rows could
    be published.
    """

    NOW = B.dt.datetime(2026, 12, 9, 22, 3, tzinfo=B.dt.timezone.utc)

    def rows(self, name, row):
        feeds = {f['name']: {'ok': True, 'items_kept': 4, 'items_display': 2}
                 for f in B.FEEDS if f['name'] in B.DECLARED_FEEDS}
        feeds[name] = row
        block = B.source_health_block(self.NOW, {}, feeds, [], {}, {}, {}, None)
        return block, {r['name']: r for r in B.feed_sources_rows(block, feeds)}

    def test_a_mirror_only_desk_says_mirror_only_in_feed_sources_too(self):
        block, rows = self.rows('filgoal', {'ok': True, 'items_kept': 0, 'items_display': 0, 'mirror_only': 30})
        self.assertEqual([r['name'] for r in block['mirror_only']], ['filgoal'])
        self.assertEqual(rows['filgoal']['state'], 'not_publishable')
        self.assertEqual(rows['filgoal']['mirror_rows'], 30)
        self.assertEqual(rows['filgoal']['state_ar'], B.STATE_AR['not_publishable'])
        self.assertEqual(rows['filgoal']['since'], block['mirror_only'][0]['since'])
        # the row answered and published nothing, so it does not read as ok however it is accounted for
        self.assertFalse(rows['filgoal']['ok'])
        self.assertTrue(rows['filgoal']['degraded'])
        self.assertTrue(rows['filgoal']['reason'])

    def test_a_desk_that_read_rows_and_published_nothing_is_not_ok(self):
        # measured 2026-12-10 11:33Z: alarabiya_sport read 30 rows and published 0, and its row said ok because
        # `ok` was copied from "the page answered". The page answering is not the desk publishing.
        block, rows = self.rows('filgoal', {'ok': True, 'items_kept': 0, 'items_display': 0})
        self.assertFalse(rows['filgoal']['ok'])
        self.assertTrue(rows['filgoal']['degraded'])
        block, rows = self.rows('filgoal', {'ok': True, 'items_kept': 2, 'items_display': 2})
        self.assertTrue(rows['filgoal']['ok'])
        self.assertNotIn('degraded', rows['filgoal'])

    def test_a_desk_that_published_a_row_is_not_relabelled(self):
        block, rows = self.rows('filgoal', {'ok': True, 'items_kept': 3, 'items_display': 1, 'mirror_only': 2})
        self.assertEqual(block['mirror_only'], [])
        self.assertNotEqual(rows['filgoal']['state'], 'mirror_only')
        self.assertNotIn('mirror_rows', rows['filgoal'])

    def test_every_desk_source_health_excludes_is_excluded_in_feed_sources(self):
        block, rows = self.rows('filgoal', {'ok': True, 'items_kept': 0, 'items_display': 0, 'mirror_only': 30})
        for r in block['mirror_only'] + block['refused_known']:
            self.assertEqual(rows[r['name']]['state'], r['state'])

    def test_a_mirror_feed_with_old_lines_on_screen_says_so(self):
        # measured 2026-12-09 22:03Z: yallakora's feed had become a Google search, kept nothing, and nine of its
        # older publisher rows were still on the strip. "excluded from publishing" beside nine visible lines is
        # the row contradicting itself; the sentence has to name which of the two it is.
        block, rows = self.rows('yallakora', {'ok': True, 'items_kept': 0, 'items_display': 9,
                                            'mirror_only': 30, 'newest_display': '2026-12-09T21:04:59Z'})
        self.assertEqual([r['name'] for r in block['mirror_only']], ['yallakora'])
        self.assertEqual(rows['yallakora']['state'], 'not_publishable')
        self.assertEqual(rows['yallakora']['state_ar'], B.MIRROR_ONLY_WITH_CARRIED_AR)
        self.assertEqual(rows['yallakora']['items_display'], 9)


class OneDeskDoesNotOwnTheStrip(unittest.TestCase):
    """The strip is a league screen, not one club's feed.

    Measured on the served file at 2026-12-09T22:03:06Z: five telegram channels held 147 of the 240 lines (61.3%)
    and one of them held 37. A reader opening the strip read the same club's posts with the league underneath.
    The rule is distribution: a desk may hold a share of the strip, and the lines over that share give way to the
    newest lines of the other desks.
    """

    def pool(self, counts):
        rows = []
        for name, n in counts.items():
            rows += [{'id': '%s-%d' % (name, i), 'source': name} for i in range(n)]
        return rows

    def test_a_busy_desk_gives_way_to_the_others(self):
        stats = {}
        pool = self.pool({'A': 30, 'B': 30, 'C': 30, 'D': 30, 'E': 30, 'F': 30})
        items = B.apply_source_share(pool, 40, share=0.10, stats=stats)
        per = {}
        for it in items:
            per[it['source']] = per.get(it['source'], 0) + 1
        self.assertEqual(len(items), 40, 'the strip is filled by the other desks, not left short')
        self.assertEqual(max(per.values()), 7, 'the ceiling rises one step for every desk, never for one desk')
        self.assertEqual(len(per), 6)
        self.assertEqual(stats['source_share']['ceiling'], 7)
        self.assertEqual(stats['source_share']['sources_on_screen'], 6)

    def test_a_quiet_hour_keeps_every_line_it_has(self):
        pool = self.pool({'A': 10})
        items = B.apply_source_share(pool, 240, share=0.10)
        self.assertEqual(len(items), 10, 'a share rule must never shorten a strip that has nothing else to show')

    def test_the_file_states_what_the_cap_and_the_share_took(self):
        stats = {}
        pool = self.pool({'A': 40, 'B': 40, 'C': 40})
        B.apply_source_share(pool, 30, share=0.10, stats=stats)
        self.assertEqual(stats['cap_cut'], {'before': 120, 'after': 30, 'dropped': 90})
        self.assertEqual(stats['source_share']['limit'], 30)

class ArabicNameMatchTest(unittest.TestCase):
    """A read off a picture against the app's map: whole words, one letter of slack, and never a guess.

    Measured 2026-12-09 on a real lineup card (d_s29/12434): the reader produced «اردا غولير» and the map carries
    «أردا جولر», so the read and the correct spelling both counted as unknown and the card published nothing.
    """

    MAP = {'Arda Guler': {'ar': 'أردا جولر'},
           'Mohamed Salah': {'ar': 'محمد صلاح'},
           'Jude Bellingham': {'ar': 'جود بيلينغهام'},
           'Vinicius Junior': {'ar': 'فينيسيوس جونيور'}}

    def test_a_read_one_letter_off_the_map_names_the_player(self):
        got, how = B.match_arabic_name('اردا غولير', self.MAP)
        self.assertEqual(got, 'أردا جولر')
        self.assertEqual(how, 'one-letter')

    def test_the_map_spelling_matches_itself_exactly(self):
        self.assertEqual(B.match_arabic_name('أردا جولر', self.MAP), ('أردا جولر', 'exact'))

    def test_a_team_name_is_not_a_player(self):
        self.assertEqual(B.match_arabic_name('ريال مدريد', self.MAP)[0], None)

    def test_a_surname_alone_is_not_a_match(self):
        # one word cannot say which player: the surname rule needs a first name to stand on
        self.assertEqual(B.match_arabic_name('غولير', self.MAP)[0], None)

    def test_two_players_that_fit_is_not_a_match(self):
        # the map carries two rows that fold to the same name: one read cannot choose between two players
        two = {'A': {'ar': 'أردا جولر'}, 'B': {'ar': 'اردا غولر'}}
        got, why = B.match_arabic_name('اردا غولر', two)
        self.assertEqual(got, None)
        self.assertIn('fit', why)

    def test_an_exact_fit_wins_over_a_looser_one(self):
        two = {'A': {'ar': 'أردا جولر'}, 'B': {'ar': 'أردا كولر'}}
        self.assertEqual(B.match_arabic_name('اردا غولر', two), ('أردا جولر', 'exact'))

    def test_the_count_gates_on_the_same_rule(self):
        self.assertEqual(B._arabic_known(['اردا غولير', 'ريال مدريد'], self.MAP), 1)


class GraphicReadsFileTest(unittest.TestCase):
    """The picture's read is kept, because a matching rule cannot be measured against strings nobody wrote down."""

    def test_a_read_is_kept_and_one_picture_keeps_one_row(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        try:
            path = os.path.join(d, 'graphic_reads.json')
            B.graphic_reads_append({'post': 'a/1', 'image_sha': 'x', 'read_ar': ['أ']}, path=path)
            B.graphic_reads_append({'post': 'a/1', 'image_sha': 'x', 'read_ar': ['ب']}, path=path)
            B.graphic_reads_append({'post': 'a/2', 'image_sha': 'y', 'read_ar': ['ج']}, path=path)
            rows = json.load(open(path, encoding='utf-8'))['reads']
            self.assertEqual([r['post'] for r in rows], ['a/1', 'a/2'])
            self.assertEqual(rows[0]['read_ar'], ['ب'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_the_file_keeps_the_newest_only(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        try:
            path = os.path.join(d, 'graphic_reads.json')
            for i in range(5):
                B.graphic_reads_append({'post': 'a/%d' % i, 'image_sha': str(i)}, path=path, keep=3)
            rows = json.load(open(path, encoding='utf-8'))['reads']
            self.assertEqual([r['post'] for r in rows], ['a/2', 'a/3', 'a/4'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

class TheSportDeskIsReadOnItsOwnTag(unittest.TestCase):
    """A desk that reads a whole site's feed is gated by the item's own tag, not by its words.

    aljazeera.net publishes one feed for the whole site: measured 2026-12-10 06:05Z, 25 items, 7 tagged رياضة and
    the rest أخبار, سياسة, اقتصاد, صحة, علوم, تكنولوجيا. A word test would call a politics story about a football
    federation sport and miss a sport story whose headline carries none of the words, so the tag decides and a row
    with no tag is not sport.
    """

    def feed(self, *items):
        return '<rss><channel>' + ''.join(items) + '</channel></rss>'

    def item(self, title, cat=None, hour=15):
        tag = '<category>%s</category>' % cat if cat else ''
        return ('<item><title>%s</title><link>https://www.aljazeera.net/news/%d</link>'
                '<pubDate>Mon, 07 Dec 2026 %02d:00:00 GMT</pubDate>%s</item>' % (title, hour, hour, tag))

    def rows(self, *items, **kw):
        src = {'name': 'aljazeera_sport', 'sport_category': 'رياضة'}
        src.update(kw)
        return B.parse_feed(self.feed(*items), src)

    def test_only_the_tagged_row_survives(self):
        rows = self.rows(self.item('خبر رياضي', 'رياضة', 15),
                         self.item('خبر سياسي', 'سياسة', 14),
                         self.item('خبر بلا تصنيف', None, 13))
        self.assertEqual([r[1] for r in rows], ['خبر رياضي'])

    def test_a_row_with_no_tag_is_not_sport(self):
        self.assertEqual(self.rows(self.item('خبر بلا تصنيف', None)), [])

    def test_one_sport_tag_among_several_is_enough(self):
        xml = ('<item><title>خبر</title><link>u</link><pubDate>Mon, 07 Dec 2026 15:00:00 GMT</pubDate>'
               '<category>أخبار</category><category>رياضة</category></item>')
        self.assertEqual([r[1] for r in self.rows(xml)], ['خبر'])

    def test_a_desk_without_the_setting_drops_nothing(self):
        items = (self.item('خبر سياسي', 'سياسة'), self.item('خبر بلا تصنيف', None))
        rows = B.parse_feed(self.feed(*items), {'name': 'some_desk'})
        self.assertEqual(len(rows), 2)

    def test_the_drops_are_counted(self):
        diag = {}
        B.parse_feed(self.feed(self.item('رياضي', 'رياضة'), self.item('سياسي', 'سياسة'),
                               self.item('بلا تصنيف', None)),
                     {'name': 'aljazeera_sport', 'sport_category': 'رياضة'}, diag)
        self.assertEqual(diag.get('category_not_sport'), 2)


class TheAljazeeraDeskReadsTheFeedTheSiteDeclares(unittest.TestCase):
    def test_the_address_is_the_feed_the_site_publishes(self):
        d = next(f for f in B.FEEDS if f['name'] == 'aljazeera_sport')
        self.assertEqual(d['url'], 'https://www.aljazeera.net/rss')
        self.assertEqual(d['sport_category'], 'رياضة')
        # the sitemap stays closed by robots.txt: the feed is the road, the crawl is still not
        self.assertIs(d['list_news'], False)
        self.assertIs(d['body_match'], False)


class TheBodyCountDoesNotDouble(unittest.TestCase):
    """Owner 2026-12-10: the served build reported 32 posts and 56 articles without a body while the file held
    16 and 30 - label_body_kind runs twice a build and its counters accumulated instead of being set."""

    def _items(self):
        return [
            {'source': 'kooora', 'url': 'https://www.kooora.com/a', 'body_ar': 'متن', 'body_from': 'page'},
            {'source': 'kooora', 'url': 'https://www.kooora.com/b', 'body_ar': ''},
            {'source': 'yallakora', 'url': 'https://www.yallakora.com/c', 'body_ar': ''},
            {'source': 'chan', 'url': 'https://t.me/chan/1', 'body_ar': ''},
        ]

    def test_the_same_items_count_the_same_twice(self):
        c = {'publisher_probe': {'kooora': {'code': 200}, 'yallakora': {'code': 403,
                                                                        'article_unreachable': True}}}
        B.label_body_kind(self._items(), c)
        once = {k: c[k] for k in ('no_body_posts', 'no_body_articles', 'no_body_unreachable',
                                  'articles_with_body', 'body_ratio', 'body_ratio_base')}
        B.label_body_kind(self._items(), c)
        twice = {k: c[k] for k in once}
        self.assertEqual(once, twice)

    def test_an_unreachable_desk_leaves_the_ratio_and_says_why(self):
        items = self._items()
        c = {'publisher_probe': {'kooora': {'code': 200}, 'yallakora': {'code': 403,
                                                                        'article_unreachable': True}}}
        B.label_body_kind(items, c)
        self.assertEqual(c['no_body_unreachable'], 1)
        self.assertEqual(c['no_body_articles'], 1)      # kooora's empty row, the one a fix could move
        self.assertIs(items[2].get('body_unreachable'), True)
        self.assertEqual(c['body_ratio_base'], 2)       # one filled article + one fillable empty one
        self.assertEqual(c['body_ratio'], 50.0)

    def test_a_post_is_not_in_the_ratio(self):
        c = {'publisher_probe': {}}
        B.label_body_kind([{'source': 'chan', 'url': 'https://t.me/chan/1', 'body_ar': ''}], c)
        self.assertEqual(c['no_body_posts'], 1)
        self.assertEqual(c['body_ratio_base'], 0)
        self.assertIsNone(c['body_ratio'])

class TheBodyBudgetFollowsTheWork(unittest.TestCase):
    """Owner 2026-12-10: «١٠ مش سقف، ١٠ رقم اتكتب مرة». The build spent ten requests, all ten gave a body, and
    fourteen items in the window with a container marker still had no page read."""

    def _cands(self, n, host='https://www.kooora.com'):
        return [({'published_at': '2026-12-10T%02d:00:00Z' % (23 - i), 'title_ar': 'خبر %d' % i,
                  'url': '%s/%d' % (host, i)}, '%s/%d' % (host, i)) for i in range(n)]

    def test_a_quiet_window_spends_only_what_it_has(self):
        cands = self._cands(8)
        c = {}
        B.fill_bodies_newest_first(cands, c, fetch=lambda u, t, cc: 'متن', in_window=[p[0] for p in cands])
        self.assertEqual(c['in_window_with_container'], 8)
        self.assertEqual(c['attempted'], 8)

    def test_a_busy_window_stops_at_the_ceiling(self):
        cands = self._cands(40)
        c = {}
        B.fill_bodies_newest_first(cands, c, fetch=lambda u, t, cc: 'متن', in_window=[p[0] for p in cands])
        self.assertEqual(c['in_window_with_container'], 40)
        self.assertEqual(c['attempted'], B.ARTICLE_BUDGET_CEILING)

    def test_only_the_window_is_counted(self):
        cands = self._cands(5)
        c = {}
        B.fill_bodies_newest_first(cands, c, fetch=lambda u, t, cc: 'متن', in_window=[cands[0][0]])
        self.assertEqual(c['in_window_with_container'], 1)
        self.assertEqual(c['attempted'], 1)

    def test_a_desk_with_no_container_is_not_work(self):
        cands = self._cands(3, host='https://t.me/chan')
        c = {}
        B.fill_bodies_newest_first(cands, c, fetch=lambda u, t, cc: 'متن', in_window=[p[0] for p in cands])
        self.assertEqual(c['in_window_with_container'], 0)
        self.assertEqual(c.get('attempted', 0), 0)

class BodyHaveSaysWhatWeHold(unittest.TestCase):
    """`body_kind` is the source's word; `body_have` is what this build actually holds.

    2026-12-10: 19 of the 79 rows on the served file were `body_kind: post` with no words at all, and the label
    read as a promise of text that was not there. `post` stays (it is what the channel published), and the new
    field answers the other question: text, a picture we could not read, or nothing at all.
    """

    def test_a_picture_is_read_off_the_markup_the_page_already_holds(self):
        self.assertTrue(B.post_has_photo('<a class="tgme_widget_message_photo_wrap" href="#"></a>'))
        self.assertTrue(B.post_has_photo(
            "<i style=\"background-image:url('https://cdn.example/p.jpg')\"></i>"))
        # an emoji is a background image too, and a post carrying only emoji carries no picture
        self.assertFalse(B.post_has_photo(
            "<i style=\"background-image:url('https://telegram.org/img/emoji/1.png')\"></i>"))
        self.assertFalse(B.post_has_photo('<div class="tgme_widget_message_text">خبر</div>'))

    def test_a_post_with_no_words_and_a_picture_says_image(self):
        # 2026-12-10: the kind describes the text and `body_have` describes what we hold, so a wordless post is
        # `none` with `body_have: image` - the picture is still named, and nothing claims a body it does not have.
        items = [{'id': 'a', 'url': 'https://t.me/c/1', 'has_image': True}]
        B.label_body_kind(items, {})
        self.assertEqual(items[0]['body_kind'], 'none')
        self.assertEqual(items[0]['body_have'], 'image')

    def test_a_post_with_no_words_and_no_picture_says_none(self):
        items = [{'id': 'b', 'url': 'https://t.me/c/2', 'has_image': False}]
        B.label_body_kind(items, {})
        self.assertEqual(items[0]['body_have'], 'none')

    def test_a_row_whose_picture_was_never_read_claims_nothing(self):
        items = [{'id': 'c', 'url': 'https://t.me/c/3'}]
        B.label_body_kind(items, {})
        self.assertNotIn('body_have', items[0])

    def test_a_row_with_text_says_text(self):
        items = [{'id': 'd', 'url': 'https://t.me/c/4', 'body_ar': 'نص الخبر كامل', 'has_image': True}]
        B.label_body_kind(items, {})
        self.assertEqual(items[0]['body_have'], 'text')


class TheMirrorIsAskedOnceEverySixBuilds(unittest.TestCase):
    """One Google request per desk per build is 120 an hour for five desks, and Google answers 429.

    Measured 2026-12-10 11:40Z: 24 builds in the previous hour, 5 desks whose first address is a Google News
    query, one 429 on yallakora's mirror at 11:31. The comparison is a fact that moves in minutes, so it is asked
    every sixth build instead of every build - and the two desks that have no other road keep asking every build.
    """

    def test_a_google_mirror_is_not_asked_on_every_build(self):
        src = {'name': 'kooora', 'url': 'https://news.google.com/rss/search?q=site:kooora.com',
               'list_url': 'https://www.kooora.com/list'}
        self.assertTrue(B.mirror_fetch_due(src, {}, None)[0], 'nothing cached: ask')
        self.assertFalse(B.mirror_fetch_due(src, {'mirror_cache': {'kooora': {'builds_since': 0}}}, None)[0])
        self.assertFalse(B.mirror_fetch_due(src, {'mirror_cache': {'kooora': {'builds_since': 4}}}, None)[0])
        self.assertTrue(B.mirror_fetch_due(src, {'mirror_cache': {'kooora': {'builds_since': 5}}}, None)[0],
                        'the sixth build asks')

    def test_a_desk_whose_mirror_is_its_only_road_is_asked_every_build(self):
        src = {'name': 'alarabiya_sport', 'url': 'https://news.google.com/rss/search?q=site:alarabiya.net/sport'}
        self.assertTrue(B.mirror_fetch_due(src, {'mirror_cache': {'alarabiya_sport': {'builds_since': 0}}},
                                           None)[0])

    def test_a_publisher_feed_is_not_part_of_the_cadence(self):
        src = {'name': 'btolat', 'url': 'https://www.btolat.com/rss'}
        self.assertTrue(B.mirror_fetch_due(src, {'mirror_cache': {'btolat': {'builds_since': 0}}}, None)[0])

    def test_the_comparison_and_its_age_reach_the_next_build(self):
        # a skipped fetch is "not asked since 11:20", not "asked and no difference": the block carries both
        entry = {'checked_at': '2026-12-10T11:20:00Z', 'newest': '2026-12-10T11:18:00Z',
                 'publishable_newest': None, 'builds_since': 3}
        now = B.dt.datetime(2026, 12, 10, 11, 30, tzinfo=B.dt.timezone.utc)
        block = B.source_health_block(now, {}, {'kooora': {'ok': True, 'items_kept': 3,
                                                           'mirror_cache_entry': entry}}, [], {}, {}, {}, None)
        self.assertEqual(block['mirror_cache'], {'kooora': entry})


class TheBodyIsTheRestOfThePost(unittest.TestCase):
    """A post with more than a headline served its first sentence twice, once as the title and again under it.

    2026-12-10: measured on the served file at 13:43Z, 12 rows whose body_ar begins with its own title_ar. Every one
    of them is a post, and every one carried on past the title (26 to 297 more characters), so the text was there and
    only the repeat was wrong. `startswith` is exact: a body that differs from the title by spacing is left whole.
    """

    def test_a_body_that_starts_with_its_title_is_cut_to_what_follows_it(self):
        title = 'مورينيو يعادل أنشيلوتي برصيد 146 فوزًا'
        body = title + ' فاز كلاهما في 73٪ من مبارياتهما، أي فوزين أكثر من ميغيل مونوز.'
        self.assertEqual(B.body_after_title(title, body),
                         'فاز كلاهما في 73٪ من مبارياتهما، أي فوزين أكثر من ميغيل مونوز.')

    def test_a_body_that_differs_from_the_title_only_by_spacing_is_left_whole(self):
        title = 'قبل مواجهة برشلونة؛ ملقا يعلن إنهاء عقد المدرب'
        body = 'قبل مواجهة برشلونة ؛ ملقا يعلن إنهاء عقد المدرب بالتراضي'
        self.assertEqual(B.body_after_title(title, body), body)

    def test_a_remainder_too_short_to_stand_alone_is_not_a_body(self):
        title = 'خبر طويل بما يكفي ليكون عنوانًا كاملًا على الشريط'
        self.assertEqual(B.body_after_title(title, title + ' تم.'), '')

    def test_the_row_built_from_a_post_does_not_repeat_its_headline(self):
        head = 'مورينيو يعادل أنشيلوتي برصيد 146 فوزًا في أول 200 مباراة على رأس ريال مدريد'
        text = head + '. فاز كلاهما في 73٪ من مبارياتهما، أي فوزين أكثر من ميغيل مونوز، وبلغ كل منهما نهائيين.'
        items, _ = B.build(posts(('2026-12-06T20:00:00Z', text)), NOW)
        self.assertEqual(len(items), 1)
        self.assertIn('body_ar', items[0], 'the post carries a body: it is longer than its title')
        self.assertFalse(items[0]['body_ar'].startswith(items[0]['title_ar']))
        self.assertIn('فاز كلاهما', items[0]['body_ar'])


class TheCountersAndTheCarriedRows(unittest.TestCase):
    """Two ways the same number stayed invisible after the fix that was meant to publish it.

    2026-12-10: body_counts reached the served file with every value null (the counters live on the article cache
    and the health block reads `stats`), and 2 of 114 rows still began their body with their own title because a
    carried row is never re-parsed.
    """

    def test_the_body_counters_reach_the_dict_the_health_block_reads(self):
        articles = {'no_body_posts': 14, 'no_body_articles': 13, 'body_ratio': 76.4}
        stats = {}
        B.body_counts_for_health(articles, stats)
        self.assertEqual(stats['no_body_posts'], 14)
        self.assertEqual(stats['no_body_articles'], 13)
        self.assertEqual(stats['body_ratio'], 76.4)

    def test_a_carried_row_loses_the_repeat_too(self):
        title = 'تشكيلة المنتخب الاسباني تحت 17 سنة لمواجهة السنغال.'
        items = [{'id': 'x', 'title_ar': title, 'carried_at': '2026-12-10T13:56:21Z',
                  'body_ar': title + ' مباراة اسبانيا والسنغال في الساعة 4:00.'}]
        B.trim_repeated_titles(items)
        self.assertTrue(items[0]['body_ar'].startswith('مباراة اسبانيا'))
        self.assertFalse(items[0]['body_ar'].startswith(title))

    def test_a_carried_row_whose_remainder_is_too_short_loses_its_body(self):
        title = 'خبر طويل بما يكفي ليكون عنوانًا كاملًا على الشريط'
        items = [{'id': 'y', 'title_ar': title, 'body_ar': title + ' تم.'}]
        B.trim_repeated_titles(items)
        self.assertNotIn('body_ar', items[0])
