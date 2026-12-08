"""An Arabic lineup graphic carries no shirt numbers, and it was never even tried.

Owner 2026-12-08 (parent): «الخبر اللي أصله صورة يتقرا وتطلع منه تشكيلة حقيقية». Measured on the served file at
10:19Z: graphic {attempted 6, too_few 5, weak 1, players 24, numbers 0, mapped_ar 1}, and the two real lineup
graphics of that hour - GOOL53/5788 and GOOL53/5791, a pitch with eleven circles and an Arabic name under each -
never got a turn, because the six-picture budget was spent in channel order on posters and quote cards.

The contract these tests hold:
  * the budget goes to the best candidate first: a caption that says تشكيلة, or that lists names, is read before
    a poster;
  * the Latin reader returns nothing on an Arabic graphic, and the Arabic reader is the path that reads it - only
    where the caption says the picture is a lineup, because that pass cannot read a number and needs a guard;
  * the Arabic pass is not run on a machine without `ara`, and that is counted as nothing read rather than as a
    graphic with nothing on it;
  * the names come back as the graphic spells them, cleaned of the furniture tesseract reads around them.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402


class ArabicNameTest(unittest.TestCase):
    """Every string here is what tesseract actually returned on GOOL53/5791, furniture included."""

    def test_a_clean_name_survives(self):
        for raw, want in (
            ('كريم أدييمي', 'كريم أدييمي'),
            ('دانييل أولمو', 'دانييل أولمو'),
            ('جوليز كاوندي', 'جوليز كاوندي'),
            ('جوان جارسيا', 'جوان جارسيا'),
            ('رافينياً', 'رافينيا'),
            ('رودري', 'رودري'),
        ):
            self.assertEqual(B._arabic_name(raw), want, raw)

    def test_the_graphics_furniture_is_not_a_name(self):
        for raw in ('0', '©', 'ل', '000', '50 ©', '3', '|', '', '   ', '5 6ج سيد [ | 3'):
            self.assertIsNone(B._arabic_name(raw), raw)

    def test_a_formation_word_is_not_a_player(self):
        for raw in ('التشكيلة', 'تشكيلة', 'الجولة', 'الاحتياط'):
            self.assertIsNone(B._arabic_name(raw), raw)

    def test_a_line_that_is_not_a_name_at_all_is_dropped(self):
        self.assertIsNone(B._arabic_name('شهاانسددسسسو(٠7شللوب 4'))


class FragmentTest(unittest.TestCase):
    def test_half_a_name_read_off_the_same_circle_is_dropped(self):
        self.assertEqual(B._drop_fragments(['كريم أدييمي', 'كريم', 'رودري']), ['كريم أدييمي', 'رودري'])

    def test_two_different_players_sharing_a_word_both_stay(self):
        self.assertEqual(B._drop_fragments(['إريك جارسيا', 'جوان جارسيا']), ['إريك جارسيا', 'جوان جارسيا'])


class ArabicGraphicTest(unittest.TestCase):
    def setUp(self):
        # no test reaches the network: the embed page and the picture are handed in
        self._players = B.graphic_players
        self._players_ar = B.graphic_players_ar
        self._by_name = B.graphic_players_by_name
        self._langs = B._tess_langs
        self._get = B.get
        self._get_bytes = B.get_bytes
        B._tess_langs = lambda: {'eng', 'ara'}
        B.graphic_players = lambda path, names, workdir=None: []
        B.graphic_players_by_name = lambda path, names, workdir=None: []
        B.get = lambda url: "<i style=\"background-image:url('https://cdn.example/post.jpg')\"></i>"
        B.get_bytes = lambda url: b'\xff\xd8\xff'   # never opened: both readers are stubbed

    def tearDown(self):
        B.graphic_players = self._players
        B.graphic_players_ar = self._players_ar
        B.graphic_players_by_name = self._by_name
        B._tess_langs = self._langs
        B.get = self._get
        B.get_bytes = self._get_bytes

    def test_an_arabic_pitch_is_read_as_a_lineup(self):
        names = ['رافينيا', 'باو كوبارسي', 'جوان جارسيا', 'فيرمين لوبيز', 'إريك جارسيا', 'جيرارد مارتن']
        B.graphic_players_ar = lambda path, workdir=None: names
        c = {}
        out = B.graphic_lineup('GOOL53/5791', B.load_names_ar(), c,
                               caption='تشكيلة برشلونة بحسب الموثوق خافي ميغيل')
        self.assertEqual(out, names)
        self.assertEqual(c.get('arabic_lineups'), 1)
        self.assertEqual(c.get('arabic_names'), 6)

    def test_five_names_are_not_a_lineup(self):
        B.graphic_players_ar = lambda path, workdir=None: ['رافينيا', 'رودري', 'جوان جارسيا',
                                                          'جوليز كاوندي', 'إريك جارسيا']
        c = {}
        self.assertEqual(B.graphic_lineup('GOOL53/5791', B.load_names_ar(), c, caption='تشكيلة'), [])
        self.assertEqual(c.get('too_few'), 1)

    def test_a_caption_that_is_not_a_lineup_is_not_ocrd_for_arabic(self):
        def boom(path, workdir=None):
            raise AssertionError('the Arabic pass must not run without the lineup word')
        B.graphic_players_ar = boom
        self.assertEqual(B.graphic_lineup('mercato077/164820', {}, {}, caption='بوستر مانشستر سيتي'), [])

    def test_a_dense_card_is_not_published_as_a_lineup(self):
        # what GOOL53/5788 actually read: eight lines, one of them a name the app's map carries
        B.graphic_players_ar = lambda path, workdir=None: [
            'غيرا', 'دجوي', 'لابورت هويسين', 'دالجة', 'التيميرا', 'نوما', 'فاوغاس ناليس الزلزولي', 'العا']
        c = {}
        self.assertEqual(B.graphic_lineup('GOOL53/5788', B.load_names_ar(), c,
                                          caption='تشكيلة الجولة 15 من الدوري الاسباني حسب'), [])
        self.assertEqual(c.get('arabic_weak'), 1)

    def test_the_pitch_of_that_hour_is_published(self):
        # what GOOL53/5791 actually read, all ten lines
        names = ['كريم أدييمي', 'دانييل أولمو', 'جوليز كاوندي', 'إريك جارسيا', 'جيرارد مارتن',
                 'جوان جارسيا', 'رافينيا', 'رودري', 'باو كوبارسي', 'فيرمين لوبيز']
        B.graphic_players_ar = lambda path, workdir=None: names
        c = {}
        self.assertEqual(B.graphic_lineup('GOOL53/5791', B.load_names_ar(), c, caption='تشكيلة'), names)
        self.assertEqual(c.get('arabic_mapped'), 7)

    def test_no_arabic_language_means_no_read_and_no_lie(self):
        B._tess_langs = lambda: {'eng'}
        self.assertEqual(B.graphic_players_ar('/nonexistent.jpg'), [])


class OrderTest(unittest.TestCase):
    """The cap is six pictures; which six is the whole question."""

    def test_the_lineup_word_outranks_a_poster(self):
        lineup = B.graphic_priority('تشكيلة برشلونة بحسب الموثوق خافي ميغيل',
                                    'تشكيلة برشلونة بحسب الموثوق خافي ميغيل')
        poster = B.graphic_priority('بوستر مانشستر سيتي 📸', 'بوستر مانشستر سيتي 📸')
        self.assertGreater(lineup, poster)

    def test_a_caption_that_lists_names_outranks_a_plain_one(self):
        listing = B.graphic_priority('كوندي كوبارسي', 'كوندي كوبارسي ايريك مارتن رودري غافي أولمو أدييمي رافينها غوردون')
        plain = B.graphic_priority('قمة اليوم', 'قمة اليوم، سنشاهد متعة قوية جدا واهداف كثيرة')
        self.assertGreater(listing, plain)

    def test_the_build_reads_the_best_candidate_first(self):
        posts = {'mercato077': [
            ('2026-12-08T10:20:00Z', 'بوستر مانشستر سيتي 📸', 'mercato077/164820'),
            ('2026-12-08T10:19:00Z', 'قمة اليوم، سنشاهد متعة قوية جدا', 'mercato077/164824'),
            ('2026-12-08T10:18:00Z', 'تشكيلة برشلونة بحسب الموثوق خافي ميغيل', 'GOOL53/5791'),
        ]}
        order = []

        def fake_lineup(post, names, counter=None, caption=None):
            order.append(post)
            counter['attempted'] = counter.get('attempted', 0) + 1
            return []

        real = B.graphic_lineup
        B.graphic_lineup = fake_lineup
        try:
            B.build(posts, B.dt.datetime(2026, 12, 8, 11, 0, tzinfo=B.dt.timezone.utc),
                    graphic={}, stats={})
        finally:
            B.graphic_lineup = real
        self.assertEqual(order[0], 'GOOL53/5791', order)

    def test_the_cap_still_holds(self):
        posts = {'mercato077': [('2026-12-08T10:%02d:00Z' % i, 'تشكيلة رقم %d هنا' % i, 'mercato077/%d' % i)
                                for i in range(B.GRAPHIC_MAX_PER_BUILD + 4)]}
        seen = []

        def fake_lineup(post, names, counter=None, caption=None):
            seen.append(post)
            counter['attempted'] = counter.get('attempted', 0) + 1
            return []

        real = B.graphic_lineup
        B.graphic_lineup = fake_lineup
        try:
            B.build(posts, B.dt.datetime(2026, 12, 8, 11, 0, tzinfo=B.dt.timezone.utc),
                    graphic={}, stats={})
        finally:
            B.graphic_lineup = real
        self.assertEqual(len(seen), B.GRAPHIC_MAX_PER_BUILD)


class NumberlessGraphicTest(unittest.TestCase):
    """A graphic that prints Latin names and no shirt numbers: the map is the test, at fifteen names."""

    def setUp(self):
        self._lines = B._latin_lines
        self._players = B.graphic_players
        self._by_name = B.graphic_players_by_name
        self._langs = B._tess_langs
        self._get = B.get
        self._get_bytes = B.get_bytes
        B._tess_langs = lambda: {'eng'}
        B.get = lambda url: "<i style=\"background-image:url('https://cdn.example/x.jpg')\"></i>"
        B.get_bytes = lambda url: b'x'
        B.graphic_players = lambda path, names, workdir=None: []

    def tearDown(self):
        B._latin_lines = self._lines
        B.graphic_players = self._players
        B.graphic_players_by_name = self._by_name
        B._tess_langs = self._langs
        B.get = self._get
        B.get_bytes = self._get_bytes

    def test_a_word_the_map_knows_becomes_a_player(self):
        B._latin_lines = lambda path, workdir=None: (
            [{'text': 'Semenyo', 'box': {}}, {'text': 'BARCELONA', 'box': {}},
             {'text': 'Eric Garcia', 'box': {}}, {'text': 'ab', 'box': {}}], None, None, 0, 0)
        names = {'Semenyo': {'ar': 'أنطوان سيمنيو'}, 'Eric Garcia': {'ar': 'إريك جارسيا'}}
        out = B.graphic_players_by_name('/nonexistent.jpg', names)
        self.assertEqual([p['ar'] for p in out], ['أنطوان سيمنيو', 'إريك جارسيا'])
        self.assertTrue(all(p['num'] == '' for p in out))

    def test_fourteen_names_are_not_a_lineup_and_fifteen_are(self):
        fourteen = [{'num': '', 'latin': 'P%d' % i, 'ar': 'لاعب %d' % i} for i in range(14)]
        B.graphic_players_by_name = lambda path, names, workdir=None: fourteen
        self.assertEqual(B.graphic_lineup('x/1', {}, {}, caption='تشكيلة اليوم'), [])
        B.graphic_players_by_name = lambda path, names, workdir=None: fourteen + [
            {'num': '', 'latin': 'P14', 'ar': 'لاعب ١٤'}]
        self.assertEqual(len(B.graphic_lineup('x/1', {}, {}, caption='تشكيلة اليوم')), 15)

    def test_the_numbered_reader_still_comes_first(self):
        def boom(path, names, workdir=None):
            raise AssertionError('a graphic the numbered reader read is not read again by name')
        B.graphic_players = lambda path, names, workdir=None: [
            {'num': 9, 'latin': 'Haaland', 'ar': 'إيرلينج هالاند'}] * 8
        B.graphic_players_by_name = boom
        out = B.graphic_lineup('x/1', {}, {}, caption='تشكيلة اليوم')
        self.assertEqual(len(out), 8)

    def test_a_caption_without_the_lineup_word_is_not_read_by_name(self):
        def boom(path, names, workdir=None):
            raise AssertionError('no lineup word, no name matching')
        B.graphic_players_by_name = boom
        self.assertEqual(B.graphic_lineup('x/1', {}, {}, caption='بوستر مانشستر سيتي'), [])


class TriedLineTest(unittest.TestCase):
    """Every picture the run tried says which URL it fetched and how much of it it read."""

    def setUp(self):
        self._players = B.graphic_players
        self._by_name = B.graphic_players_by_name
        self._players_ar = B.graphic_players_ar
        self._lines = B._latin_lines
        self._langs = B._tess_langs
        self._get = B.get
        self._get_bytes = B.get_bytes
        B._tess_langs = lambda: {'eng'}
        B.graphic_players = lambda path, names, workdir=None: []
        B.graphic_players_by_name = lambda path, names, workdir=None: []
        B.graphic_players_ar = lambda path, workdir=None: []
        B._latin_lines = lambda path, workdir=None: ([{'text': 'a'}, {'text': 'b'}, {'text': 'c'}], None, None, 0, 0)
        B.get = lambda url: "<i style=\"background-image:url('https://cdn.example/the-first-picture.jpg')\"></i>"
        B.get_bytes = lambda url: b'x'

    def tearDown(self):
        B.graphic_players = self._players
        B.graphic_players_by_name = self._by_name
        B.graphic_players_ar = self._players_ar
        B._latin_lines = self._lines
        B._tess_langs = self._langs
        B.get = self._get
        B.get_bytes = self._get_bytes

    def test_the_line_names_the_picture_and_the_words(self):
        c = {}
        B.graphic_lineup('mercato077/164794', {}, c, caption='تشكيلة برشلونة المتوقعة اليوم')
        tried = c.get('tried') or []
        self.assertEqual(len(tried), 1)
        self.assertEqual(tried[0]['post'], 'mercato077/164794')
        self.assertEqual(tried[0]['image'], 'https://cdn.example/the-first-picture.jpg')
        self.assertEqual(tried[0]['words'], 3)
        self.assertEqual(tried[0]['players'], 0)

    def test_a_picture_that_could_not_be_fetched_says_so_and_adds_no_line(self):
        B.get = lambda url: '<html>no picture here</html>'
        c = {}
        self.assertEqual(B.graphic_lineup('x/1', {}, c, caption='تشكيلة'), [])
        self.assertEqual(c.get('no_image'), 1)
        self.assertFalse(c.get('tried'))


class PredictedLabelTest(unittest.TestCase):
    """A predicted XI is published and named as predicted - the parent's own words."""

    NOW = B.dt.datetime(2026, 12, 8, 11, 0, tzinfo=B.dt.timezone.utc)

    def setUp(self):
        self._lineup = B.graphic_lineup
        B.graphic_lineup = lambda post, names, counter=None, caption=None: ['رافينيا', 'رودري']

    def tearDown(self):
        B.graphic_lineup = self._lineup

    def _body(self, caption):
        posts = {'mercato077': [('2026-12-08T10:30:00Z', caption, 'mercato077/1')]}
        items, _ = B.build(posts, self.NOW, graphic={}, stats={})
        return items[0]['body_ar']

    def test_a_predicted_eleven_says_so(self):
        self.assertIn('التشكيلة المتوقعة من الرسم:', self._body('صحيفة الماركا، تشكيلة برشلونة المتوقعة اليوم.'))

    def test_a_confirmed_eleven_does_not(self):
        body = self._body('تشكيلة برشلونة الرسمية امام مانشستر سيتي')
        self.assertIn('التشكيلة من الرسم:', body)
        self.assertNotIn('المتوقعة', body)


class WorkflowHasTheLanguageTest(unittest.TestCase):
    def test_the_runner_installs_the_arabic_pack(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, '.github', 'workflows', 'refresh-news-ticker.yml')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        self.assertIn('tesseract-ocr-ara', text)


if __name__ == '__main__':
    unittest.main()
