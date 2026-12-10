"""A platform label is not a channel, and the number it is written with is part of the channel.

Pipeline parent 2026-12-11: twelve broadcast entries on the served file carried `channel: "الوان"` with no id, no
kind and no platform, and health counted them as `frequency_channel_unknown`. The sources print «الوان 3» - the
platform word and one of its numbered channels - and the extractor matched the bare word out of the label list, so
the number was dropped and the platform's own name took the channel's place: two fields collapsed into one.

The rule this module pins: a platform label counts with its number or not at all, the platform travels beside the
name instead of inside it, and a numbered channel the registry does not know keeps its name, its platform and its
number with the reason it claims no id written on the row.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import telegram_ocr as T  # noqa: E402
import channel_merge as C  # noqa: E402

LINE = 'أودينيزي فيورنتينا 2:30pmالوان 3⃣'
FIXTURE = {'match_key': '2026-11-29|11:30|ys:8600|ys:8535',
           'home_name_ar': 'أودينيزي', 'away_name_ar': 'فيورنتينا'}


def merge(records, ids=None):
    """The merge as the file's writer calls it, on this lane's records alone."""
    return C.merge_match({'telegram-ocr': records}, ids if ids is not None else {})


class TestOneChannelOneNumber(unittest.TestCase):
    def test_every_spelling_of_the_number_is_the_same_channel(self):
        # the three digit sets and the keycap mark a phone keyboard leaves behind, with and without a space
        for written in ('الوان 3', 'الوان3', 'الوان ٣', 'الوان ۳', 'الوان 3⃣', 'ألوان ٣'):
            self.assertEqual(T.numbered_platform_hits(written), [('الوان 3', 'الوان', 3)], written)

    def test_the_bare_platform_word_is_not_a_channel(self):
        # the platform names the network, not one of its channels: with no number there is nothing to publish,
        # and the label list a real caller passes carries no platform word to match instead
        self.assertEqual(T.numbered_platform_hits('الوان'), [])
        alias = {'aliases': [{'app_name': 'الوان', 'status': 'unresolved'}]}
        self.assertEqual(T.lines_to_hits(['أودينيزي فيورنتينا 2:30pm الوان'], [FIXTURE], T.label_list(alias)), [])

    def test_the_label_list_never_hands_out_a_platform_label(self):
        # the alias table carries «الوان» as an unresolved app name, and a label list that repeats it matches the
        # platform word on every line of its own schedule
        alias = {'aliases': [{'app_name': 'الوان', 'status': 'unresolved'},
                             {'app_name': 'بي إن سبورت 1', 'status': 'mapped'}]}
        labels = T.label_list(alias)
        self.assertNotIn(T.norm('الوان'), [T.norm(l) for l in labels])
        self.assertIn('بي إن سبورت 1', labels)

    def test_the_source_line_gives_the_channel_and_the_platform_apart(self):
        hits = T.lines_to_hits([LINE], [FIXTURE], [])
        self.assertEqual(hits, [(FIXTURE['match_key'], 'الوان 3', 'الوان', 3)])


class TestTheMergeKeepsBothFields(unittest.TestCase):
    def test_the_ocr_record_is_read_with_its_platform_and_number(self):
        doc = {'run_at': '2026-12-11T00:00:00Z', 'counts': {},
               'matches': {FIXTURE['match_key']: [
                   {'channel': 'الوان 3', 'platform': 'الوان', 'channel_number': 3, 'source': 'x'}]}}
        old_root = C.ROOT
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'pipeline'))
            json.dump(doc, open(os.path.join(tmp, 'pipeline', 'telegram_ocr.json'), 'w', encoding='utf-8'))
            C.ROOT = tmp
            try:
                got, _health = C.read_telegram_ocr([])
            finally:
                C.ROOT = old_root
        rec = got[FIXTURE['match_key']][0]
        self.assertEqual(rec['channel'], 'الوان 3')
        self.assertEqual(rec['platform'], 'الوان')
        self.assertEqual(rec['channel_number'], 3)

    def test_the_row_keeps_the_name_the_platform_and_the_number(self):
        rec = {'channel': 'الوان 3', 'platform': 'الوان', 'channel_number': 3, 'commentator': None}
        rows = merge([rec])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['channel'], 'الوان 3')
        self.assertEqual(row['platform'], 'الوان')
        self.assertEqual(row['channel_number'], 3)

    def test_a_number_the_registry_does_not_know_claims_no_id_and_says_why(self):
        rec = {'channel': 'الوان 3', 'platform': 'الوان', 'channel_number': 3, 'commentator': None}
        row = merge([rec])[0]
        self.assertIsNone(row['channel_id'])
        self.assertTrue(str(row.get('channel_id_state') or '').strip(),
                        'a row that claims no id has to say why')
        self.assertIn('الرقم', row['channel_id_state'])

    def test_a_sibling_is_never_borrowed_to_look_complete(self):
        # the registry knows channel 4 of the same platform: that id belongs to another channel, not this one
        ids = {T.norm('الوان 4'): 'alwanfour'}
        row = merge([{'channel': 'الوان 3', 'platform': 'الوان', 'channel_number': 3, 'commentator': None}], ids)[0]
        self.assertIsNone(row['channel_id'])

    def test_the_cache_lane_reads_the_number_too(self):
        # the same defect lived in the lane that reads the stored posts, not only in the OCR job
        out, contributed, _used = C.telegram_records({'AlwanSports': [LINE]}, [FIXTURE], ['الوان'])
        self.assertEqual(contributed, 1)
        rec = out[FIXTURE['match_key']][0]
        self.assertEqual((rec['channel'], rec['platform'], rec['channel_number']), ('الوان 3', 'الوان', 3))


class TestTheStoredSource(unittest.TestCase):
    def test_no_alwan_line_on_the_stored_post_is_published_without_its_number(self):
        path = os.path.join(ROOT, 'pipeline', 'news_channel_cache.json')
        if not os.path.exists(path):
            self.skipTest('no stored post cache')
        posts = ((json.load(open(path, encoding='utf-8')).get('channels') or {})
                 .get('AlwanSports') or {}).get('posts') or []
        if not posts:
            self.skipTest('no stored AlwanSports post')
        rows = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))['matches']
        labels = T.label_list(json.load(open(os.path.join(ROOT, 'channel_alias_ar.json'), encoding='utf-8')))
        named = 0
        for post in posts:
            text = post[1]
            for _key, channel, platform, number in T.lines_to_hits(text.split('\n'), rows, labels):
                named += 1
                self.assertNotEqual(T.norm(channel), T.norm('الوان'),
                                    'the platform word was published as a channel: %r' % (channel,))
                self.assertIsNotNone(number, 'a channel was published with no number: %r' % (channel,))
                self.assertEqual(platform, 'الوان')
        self.assertGreater(named, 0, 'the stored post names this platform and nothing was read from it')


if __name__ == '__main__':
    unittest.main()
