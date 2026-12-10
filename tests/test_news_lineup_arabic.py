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
import tempfile
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402


def _reads_path():
    """A file of the test's own for the kept read.

    2026-12-10: with no path, graphic_lineup keeps the read in pipeline/graphic_reads.json - the published file -
    which is how a `chan/1` row with an example.invalid picture reached main. The read is still written and still
    asserted; it is written where a test may write.
    """
    return os.path.join(tempfile.mkdtemp(), 'reads.json')


def _positions(names):
    """What the Arabic reader returns now: each name with the middle of the box it was read from."""
    return lambda path, workdir=None: [{'ar': n, 'cx': 100.0 + 100 * i, 'cy': 500.0}
                                       for i, n in enumerate(names)]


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
        self._players_ar_pos = B.graphic_players_ar_pos
        B.graphic_players_ar_pos = lambda path, workdir=None: []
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
        B.graphic_players_ar_pos = self._players_ar_pos
        B.graphic_players_by_name = self._by_name
        B._tess_langs = self._langs
        B.get = self._get
        B.get_bytes = self._get_bytes

    def test_an_arabic_pitch_is_read_as_a_lineup(self):
        names = ['رافينيا', 'باو كوبارسي', 'جوان جارسيا', 'فيرمين لوبيز', 'إريك جارسيا', 'جيرارد مارتن']
        B.graphic_players_ar_pos = _positions(names)
        c = {}
        out = B.graphic_lineup('GOOL53/5791', B.load_names_ar(), c,
                               caption='تشكيلة برشلونة بحسب الموثوق خافي ميغيل', reads_path=_reads_path())
        self.assertEqual(out, names)
        self.assertEqual(c.get('arabic_lineups'), 1)
        self.assertEqual(c.get('arabic_names'), 6)

    def test_five_names_are_not_a_lineup(self):
        B.graphic_players_ar_pos = _positions(['رافينيا', 'رودري', 'جوان جارسيا',
                                                          'جوليز كاوندي', 'إريك جارسيا'])
        c = {}
        self.assertEqual(B.graphic_lineup('GOOL53/5791', B.load_names_ar(), c, caption='تشكيلة', reads_path=_reads_path()), [])
        self.assertEqual(c.get('too_few'), 1)

    def test_a_caption_that_is_not_a_lineup_is_not_ocrd_for_arabic(self):
        def boom(path, workdir=None):
            raise AssertionError('the Arabic pass must not run without the lineup word')
        B.graphic_players_ar_pos = boom
        self.assertEqual(B.graphic_lineup('mercato077/164820', {}, {}, caption='بوستر مانشستر سيتي', reads_path=_reads_path()), [])

    def test_a_dense_card_is_not_published_as_a_lineup(self):
        # what GOOL53/5788 actually read: eight lines, one of them a name the app's map carries
        B.graphic_players_ar_pos = _positions([
            'غيرا', 'دجوي', 'لابورت هويسين', 'دالجة', 'التيميرا', 'نوما', 'فاوغاس ناليس الزلزولي', 'العا'])
        c = {}
        self.assertEqual(B.graphic_lineup('GOOL53/5788', B.load_names_ar(), c,
                                          caption='تشكيلة الجولة 15 من الدوري الاسباني حسب', reads_path=_reads_path()), [])
        self.assertEqual(c.get('arabic_weak'), 1)

    def test_the_pitch_of_that_hour_is_published(self):
        # what GOOL53/5791 actually read, all ten lines
        names = ['كريم أدييمي', 'دانييل أولمو', 'جوليز كاوندي', 'إريك جارسيا', 'جيرارد مارتن',
                 'جوان جارسيا', 'رافينيا', 'رودري', 'باو كوبارسي', 'فيرمين لوبيز']
        B.graphic_players_ar_pos = _positions(names)
        c = {}
        self.assertEqual(B.graphic_lineup('GOOL53/5791', B.load_names_ar(), c, caption='تشكيلة', reads_path=_reads_path()), names)
        # 8, not 7: the read is matched through match_arabic_name now, so «دانييل أولمو» names «داني أولمو»
        # (unique surname, same first three letters) instead of counting as unknown. Measured 2026-12-09 on
        # the same ten reads: 7 under the old exact-or-surname test, 8 under the new one.
        self.assertEqual(c.get('arabic_mapped'), 8)

    def test_no_arabic_language_means_no_read_and_no_lie(self):
        B._tess_langs = lambda: {'eng'}
        self.assertEqual(B.graphic_players_ar('/nonexistent.jpg'), [])


class CarryRetryTest(unittest.TestCase):
    """A post that arrived on an earlier build is read once more, not never.

    Measured 2026-12-08: mercato077/164794 (the Marca Barcelona XI) was carried into the 12:07 build, so it was
    not in the telegram loop's queue and could never be attempted again - the one graphic that reads 19 players
    locally got a single shot on the runner and then aged out of the channel's preview unread.
    """

    def setUp(self):
        self._lineup = B.graphic_lineup
        self._players = B.graphic_players
        self._by_name = B.graphic_players_by_name
        self._ar = B.graphic_players_ar
        self._langs = B._tess_langs
        B.graphic_players = lambda path, names, workdir=None: []
        B.graphic_players_by_name = lambda path, names, workdir=None: []
        B._tess_langs = lambda: {'eng'}

    def tearDown(self):
        B.graphic_lineup = self._lineup
        B.graphic_players = self._players
        B.graphic_players_by_name = self._by_name
        B.graphic_players_ar = self._ar
        B._tess_langs = self._langs

    def _run(self, prev_items, seen):
        def fake_lineup(post, names, counter=None, caption=None):
            seen.append(post)
            counter['attempted'] = counter.get('attempted', 0) + 1
            return []
        B.graphic_lineup = fake_lineup
        try:
            items, _log = B.build({}, B.dt.datetime(2026, 12, 8, 12, 7, tzinfo=B.dt.timezone.utc),
                                  prev_items=prev_items, graphic={}, stats={})
        finally:
            B.graphic_lineup = self._lineup
        return items

    def _carried(self, n):
        return [{'id': 'c%d' % i, 'title_ar': 'تشكيلة برشلونة رقم %d' % i,
                 'published_at': '2026-12-08T11:%02d:00Z' % (10 + i), 'source': 'GOOL53',
                 'url': 'https://t.me/GOOL53/%d' % (5700 + i)} for i in range(n)]

    def test_a_carried_lineup_post_is_read_again(self):
        seen = []
        self._run(self._carried(1), seen)
        self.assertEqual(seen, ['GOOL53/5700'])

    def test_a_carried_poster_is_not_read(self):
        seen = []
        self._run([{'id': 'p1', 'title_ar': 'بوستر مانشستر سيتي', 'published_at': '2026-12-08T11:30:00Z',
                    'source': 'GOOL53', 'url': 'https://t.me/GOOL53/5800'}], seen)
        self.assertEqual(seen, [])

    def test_the_carry_cap_is_three_a_build(self):
        seen = []
        self._run(self._carried(5), seen)
        self.assertEqual(len(seen), B.GRAPHIC_CARRY_MAX)

    def test_a_picture_that_will_be_trimmed_is_not_read(self):
        # Owner 2026-12-08 (parent): the reader spent twelve passes on GOOL53/5791 and read an eleven-name lineup,
        # and the story never reached the file because the dedupe keeps the older copy and the 240 cap had already
        # trimmed it. The read runs on the file that ships, so a picture that will be trimmed costs nothing.
        # 300 rows inside fifty minutes: more than MAX_ITEMS inside the narrowest window, so the cap is what
        # trims the strip and this test is about the cap, not about the window
        base = B.dt.datetime(2026, 12, 8, 10, 0, tzinfo=B.dt.timezone.utc)
        rows = [((base + B.dt.timedelta(seconds=10 * i)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                 'مباراة رقم %d في الدوري' % i, 'GOOL53/%d' % (5000 + i)) for i in range(300)]
        rows.append(('2026-12-08T05:30:00Z', 'تشكيلة برشلونة', 'GOOL53/4999'))
        seen = []

        def fake_lineup(post, names, counter=None, caption=None):
            seen.append(post)
            counter['attempted'] = counter.get('attempted', 0) + 1
            return []

        real = B.graphic_lineup
        B.graphic_lineup = fake_lineup
        try:
            items, _log = B.build({'GOOL53': rows}, B.dt.datetime(2026, 12, 8, 11, 0, tzinfo=B.dt.timezone.utc),
                                  graphic={}, stats={})
        finally:
            B.graphic_lineup = real
        self.assertEqual(len(items), B.MAX_ITEMS)
        self.assertNotIn('GOOL53/4999', seen)

    def test_a_retried_post_is_not_retried_again(self):
        items = self._run(self._carried(1), [])
        self.assertTrue(items[0].get('graphic_retry_at'), items[0])
        seen = []
        self._run(items, seen)
        self.assertEqual(seen, [])


class DedupeInheritsLineup(unittest.TestCase):
    """The lineup the picture reader pulled off a copy that loses the dupe still belongs to the story.

    Measured 2026-12-08 12:07Z: GOOL53/5791 read as 9 Arabic names (7 in the app's map), and the served file
    showed no lineup at all - the copy that carried it lost to Akhbar_Alkora/239383 in the dedupe and the lineup
    died with it. The rule that picks the line is untouched; the keeper inherits.
    """

    def test_the_lineup_moves_to_the_copy_that_ships(self):
        keeper = {'id': 'a', 'title_ar': 'تشكيلة برشلونة اليوم امام مانشستر سيتي من الموثوق خافي ميغيل',
                  'published_at': '2026-12-08T09:47:03Z', 'source': 'Akhbar_Alkora',
                  'url': 'https://t.me/Akhbar_Alkora/239383'}
        loser = {'id': 'b', 'title_ar': 'تشكيلة برشلونة بحسب الموثوق خافي ميغيل',
                 'published_at': '2026-12-08T10:05:00Z', 'source': 'GOOL53',
                 'url': 'https://t.me/GOOL53/5791', 'lineup_ar': ['رافينيا', 'رودري'],
                 'body_ar': 'التشكيلة من الرسم: رافينيا، رودري'}
        kept, removed = B.dedupe_stories([loser, keeper])
        self.assertEqual(removed, 1)
        self.assertEqual([it['id'] for it in kept], ['a'])
        self.assertEqual(kept[0]['lineup_ar'], ['رافينيا', 'رودري'])
        self.assertEqual(kept[0]['body_ar'], 'التشكيلة من الرسم: رافينيا، رودري')

    def test_a_keeper_with_its_own_lineup_keeps_it(self):
        keeper = {'id': 'a', 'title_ar': 'تشكيلة برشلونة اليوم امام مانشستر سيتي من الموثوق خافي ميغيل',
                  'published_at': '2026-12-08T09:47:03Z', 'source': 'Akhbar_Alkora',
                  'url': 'https://t.me/Akhbar_Alkora/239383', 'lineup_ar': ['جوان']}
        loser = {'id': 'b', 'title_ar': 'تشكيلة برشلونة بحسب الموثوق خافي ميغيل',
                 'published_at': '2026-12-08T10:05:00Z', 'source': 'GOOL53',
                 'url': 'https://t.me/GOOL53/5791', 'lineup_ar': ['رافينيا']}
        kept, _removed = B.dedupe_stories([loser, keeper])
        self.assertEqual(kept[0]['lineup_ar'], ['جوان'])


class CapKeepsTheStoryTest(unittest.TestCase):
    """A story does not leave the file because the copy the dedupe picked fell under the cap.

    Owner 2026-12-08 (parent): «الزوج المكرر يتختار منه النسخة اللي هتفضل فوق السقف، مش الأقدم بشكل أعمى».
    Measured 2026-12-08 14:11Z: the older copy of a story was kept, the 240 cap trimmed it, and the newer copy
    had already been merged away - so the story was gone from the file while a copy of it was inside the cap.
    """

    def test_the_copy_inside_the_cap_ships_when_the_keeper_is_trimmed(self):
        # 300 rows inside fifty minutes, so the cap is what trims the strip and not the window
        base = B.dt.datetime(2026, 12, 8, 10, 0, tzinfo=B.dt.timezone.utc)
        rows = [((base + B.dt.timedelta(seconds=10 * i)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                 'مباراة رقم %d في الدوري' % i, 'GOOL53/%d' % (6000 + i)) for i in range(300)]
        rows.append(('2026-12-08T05:10:00Z', 'تشكيلة برشلونة اليوم امام مانشستر سيتي من الموثوق خافي ميغيل',
                     'Akhbar_Alkora/111'))
        rows.append(('2026-12-08T10:45:00Z', 'تشكيلة برشلونة بحسب الموثوق خافي ميغيل', 'GOOL53/222'))
        items, _log = B.build({'GOOL53': rows, 'Akhbar_Alkora': []}, B.dt.datetime(2026, 12, 8, 11, 0,
                                                                                    tzinfo=B.dt.timezone.utc),
                              graphic=None, stats={})
        ids = {it['id'] for it in items}
        self.assertEqual(len(items), B.MAX_ITEMS)
        self.assertNotIn('Akhbar_Alkora/111', ids)
        kept = [it for it in items if it.get('url') == 'https://t.me/GOOL53/222']
        self.assertTrue(kept, 'the copy inside the cap must ship when the keeper is trimmed')
        self.assertEqual(kept[0]['published_at'], '2026-12-08T10:45:00Z')


class UnionTest(unittest.TestCase):
    """Two readers of one picture, joined by place: the eleven that neither read alone.

    Owner 2026-12-08 (parent): «اتنين بيقروا نفس الصورة، والنتيجة اتحاد الاتنين». Measured the same day: the
    runner's Arabic pass read «أنتوني جوردون» and the local pass did not, and the local pass read «فيرمين لوبيز»
    and «رودري» and «دانييل أولمو» where the runner merged two of them into one line.
    """

    def test_a_name_one_reader_missed_fills_its_place(self):
        arabic = [{'ar': 'رافينيا', 'cx': 100.0, 'cy': 100.0},
                  {'ar': 'رودري', 'cx': 300.0, 'cy': 100.0}]
        latin = [{'ar': 'أنتوني جوردون', 'cx': 500.0, 'cy': 100.0}]
        self.assertEqual(B._merge_lineup(arabic, latin), ['رافينيا', 'رودري', 'أنتوني جوردون'])

    def test_the_same_place_is_one_player_and_the_first_spelling_stands(self):
        arabic = [{'ar': 'محمد  صلاح', 'cx': 100.0, 'cy': 100.0}]
        latin = [{'ar': 'محمد صلاح', 'cx': 105.0, 'cy': 102.0}]
        self.assertEqual(B._merge_lineup(arabic, latin), ['محمد  صلاح'])

    def test_the_letter_variants_are_the_same_player(self):
        self.assertEqual(B._name_key('أحمد  مسعود'), B._name_key('احمد مسعود'))
        self.assertEqual(B._name_key('صلاة'), B._name_key('صلاه'))
        self.assertEqual(B._name_key('مصطفى'), B._name_key('مصطفي'))

    def test_two_reads_at_one_place_that_disagree_are_not_guessed_between(self):
        arabic = [{'ar': 'كريم أدييمي', 'cx': 100.0, 'cy': 100.0}]
        latin = [{'ar': 'كريم أديمي', 'cx': 104.0, 'cy': 101.0}]
        self.assertEqual(B._merge_lineup(arabic, latin), ['كريم أدييمي'])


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
        self.assertEqual(B.graphic_lineup('x/1', {}, {}, caption='تشكيلة اليوم', reads_path=_reads_path()), [])
        B.graphic_players_by_name = lambda path, names, workdir=None: fourteen + [
            {'num': '', 'latin': 'P14', 'ar': 'لاعب ١٤'}]
        self.assertEqual(len(B.graphic_lineup('x/1', {}, {}, caption='تشكيلة اليوم', reads_path=_reads_path())), 15)

    def test_the_numbered_reader_still_comes_first(self):
        def boom(path, names, workdir=None):
            raise AssertionError('a graphic the numbered reader read is not read again by name')
        B.graphic_players = lambda path, names, workdir=None: [
            {'num': 9, 'latin': 'Haaland', 'ar': 'إيرلينج هالاند'}] * 8
        B.graphic_players_by_name = boom
        out = B.graphic_lineup('x/1', {}, {}, caption='تشكيلة اليوم', reads_path=_reads_path())
        self.assertEqual(len(out), 8)

    def test_a_caption_without_the_lineup_word_is_not_read_by_name(self):
        def boom(path, names, workdir=None):
            raise AssertionError('no lineup word, no name matching')
        B.graphic_players_by_name = boom
        self.assertEqual(B.graphic_lineup('x/1', {}, {}, caption='بوستر مانشستر سيتي', reads_path=_reads_path()), [])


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
        B.graphic_players_ar_pos = _positions([])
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
        B.graphic_lineup('mercato077/164794', {}, c, caption='تشكيلة برشلونة المتوقعة اليوم', reads_path=_reads_path())
        tried = c.get('tried') or []
        self.assertEqual(len(tried), 1)
        self.assertEqual(tried[0]['post'], 'mercato077/164794')
        self.assertEqual(tried[0]['image'], 'https://cdn.example/the-first-picture.jpg')
        self.assertEqual(tried[0]['words'], 3)
        # 2026-12-10: the field was `players`, which reads like the outcome and is only the numbered Latin
        # reader's count, written before the Arabic fallback and before every gate. A reader saw 0 and inferred a
        # gate that does not exist, so the name says which reader it is and the old name is gone.
        self.assertEqual(tried[0]['latin_players'], 0)
        self.assertNotIn('players', tried[0])

    def test_a_picture_that_could_not_be_fetched_says_so_and_adds_no_line(self):
        B.get = lambda url: '<html>no picture here</html>'
        c = {}
        self.assertEqual(B.graphic_lineup('x/1', {}, c, caption='تشكيلة', reads_path=_reads_path()), [])
        self.assertEqual(c.get('no_image'), 1)
        self.assertFalse(c.get('tried'))


class PredictedLabelTest(unittest.TestCase):
    """A predicted XI is published and named as predicted - the parent's own words."""

    NOW = B.dt.datetime(2026, 12, 8, 11, 0, tzinfo=B.dt.timezone.utc)

    ELEVEN = ['رافينيا', 'رودري', 'باو كوبارسي', 'إريك جارسيا', 'جوان جارسيا', 'جيرارد مارتن',
              'فيرمين لوبيز', 'دانييل أولمو', 'كريم أدييمي', 'جوليز كاوندي', 'أنتوني جوردون']

    def setUp(self):
        self._lineup = B.graphic_lineup
        B.graphic_lineup = lambda post, names, counter=None, caption=None: list(self.ELEVEN)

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

    def test_a_short_lineup_says_how_short(self):
        # Owner 2026-12-08 (parent): «لو العدد النهائي مش ١١، اعتبرها فاشلة». Nine names under a line that says
        # تشكيلة is a lineup with a hole in it, so the line says how many of the eleven it carries.
        B.graphic_lineup = lambda post, names, counter=None, caption=None: self.ELEVEN[:9]
        body = self._body('تشكيلة برشلونة الرسمية امام مانشستر سيتي')
        self.assertIn('(ناقصة: 9 من 11)', body)
        self.assertIn('رافينيا', body)


class WorkflowHasTheLanguageTest(unittest.TestCase):
    def test_the_runner_installs_the_arabic_pack(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, '.github', 'workflows', 'refresh-news-ticker.yml')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        self.assertIn('tesseract-ocr-ara', text)


if __name__ == '__main__':
    unittest.main()
