"""One channel, one key: the registry never publishes two spellings of one name.

Owner 2026-12-10 (parent): the same channel was published under more than one spelling - «BEIN SPORTS XTRA 1»
and «beIN SPORTS XTRA 1» on one row, «ON Sport Max» and «On Sport Max» on another - and each spelling is a
separate key for whoever compares channel names. Measured on the file at 364eaa3: 202 published names over 172
keys, 11 keys carrying more than one spelling. scripts/normalize_channel_names.py applies the rule and the
registry now publishes one spelling per key; this test is what keeps it that way, because the file is edited in
place by the lanes and nothing else re-reads its name surface.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_name_key as nk  # noqa: E402

DOC = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))
CHANNELS = DOC['channels']


class OneKeyPerChannel(unittest.TestCase):
    def test_a_row_publishes_one_spelling_per_key(self):
        # The display name, the ledger name and the aliases are one surface: two spellings of one key on one row
        # is one channel counted twice by any consumer that keys by name.
        # 2026-12-14 (parent): one spelling per key holds inside one script. Across scripts it does not: the app
        # resolves a frequency by channel name from `channel_ar` + `aliases_ar` with a raw string match, so a Latin
        # spelling of an Arabic channel is the only key that reader has - folding it onto the Arabic name and calling
        # it a duplicate is what left «أون سبورت» on the phone written as «ON Sport» with no frequency behind it.
        doubled = []
        for row in CHANNELS:
            seen = {}
            for field, name in nk.published_names(row):
                k = nk.key(name)
                script = 'ar' if any('\u0600' <= ch <= '\u06ff' for ch in str(name)) else 'lat'
                # the same string twice is one spelling, not two: a row whose ledger name and alias are the same
                # Latin name publishes that name once to a reader keying by name.
                # ...and a spelling that differs only by case is the same spelling to any reader that folds case,
                # while both strings have to survive for the reader that does not.
                # 2026-12-15 (owner): a spelling a card prints stays in `aliases_ar` even when its key folds onto
                # another spelling on the same row - the row names those in `aliases_raw_match`, because the app
                # resolves a frequency by the raw string and never folds. That list is the one exception.
                raw_match = {str(a) for a in (row.get('aliases_raw_match') or [])}
                if (k, script) in seen and str(name).lower() != str(seen[(k, script)][1]).lower() \
                        and name not in raw_match:
                    doubled.append((row['channel_id'], seen[(k, script)][1], field, name))
                seen[(k, script)] = (field, name)
            # the row's own key is the display name's key, so a spelling that folds onto it is the same name
            if row.get('name_key') and row['name_key'] != nk.key(row['channel_ar']):
                doubled.append((row['channel_id'], 'name_key', row['name_key'], row['channel_ar']))
        self.assertEqual(doubled, [])

    def test_no_key_names_two_channels(self):
        by_key, conflicts = nk.index(CHANNELS)
        self.assertEqual(conflicts, {})
        # التست ده كان بيثبت سلوك قديم، والسلوك القديم كان غلط لأن الصيغة كانت بتفترض إن كل صف بينشر اسم عرض،
        # فبتعدّ المفتاح الفاضى (channel_ar = None) مرة واحدة أكتر من اللى القاعدة بتنشره. تلات صفوف
        # (saudisport1/2/3) دخلت من لينة KingOfSat كسجل قمر صناعى بلافتة إنجليزية بس، ومفيش اسم عربى ليها فى
        # الريبو كله، فالقاعدة - وهى الصح - مابتـنشرش مفتاح فاضى. اللى بيتقاس دلوقتى: مفاتيح الفهرس هى بالظبط
        # مفاتيح الأسماء المنشورة، ولا مفتاح زيادة ولا ناقص.
        published = [nk.key(n) for row in CHANNELS for _, n in nk.published_names(row)]
        self.assertEqual(len(by_key), len(set(published)),
                         'the index carries a key that no published name builds, or lost one that it does')
        # وصف من غير اسم عرض لازم ينشر اسم واحد بالظبط يقدر حد يوصله، وإلا يبقى قناة محدش يعرف يسميها
        for row in CHANNELS:
            if not str(row.get('channel_ar') or '').strip():
                names = [n for _, n in nk.published_names(row)]
                self.assertEqual(len(names), 1, (row['channel_id'], names))
                self.assertEqual(nk.resolve(names[0], by_key), row['channel_id'])

    def test_the_index_the_file_publishes_is_the_index_the_rule_builds(self):
        by_key, _ = nk.index(CHANNELS)
        self.assertEqual(DOC.get('name_index'), dict(sorted(by_key.items())))

    def test_a_name_resolves_to_the_row_that_publishes_it(self):
        by_key, _ = nk.index(CHANNELS)
        for row in CHANNELS:
            for _, name in nk.published_names(row):
                self.assertEqual(nk.resolve(name, by_key), row['channel_id'], name)

    def test_a_display_name_is_not_another_rows_alias(self):
        # two rows claiming one name is the ambiguity the resolver refuses, so it must not reach the file
        # 2026-12-15: a merged row is a tombstone, not a channel - it publishes no name (channel_name_key.is_merged),
        # so its `channel_ar` is not a display name another row's alias could collide with.
        displays = {nk.key(c['channel_ar']) for c in CHANNELS if not nk.is_merged(c)}
        self.assertEqual([(c['channel_id'], a) for c in CHANNELS for a in c.get('aliases_ar') or []
                          if nk.key(a) in displays], [])


if __name__ == '__main__':
    unittest.main()
