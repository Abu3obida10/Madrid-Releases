"""The OCR lane reads the picture that carries text, not the two newest pictures.

Owner 2026-12-10 (parent 15:00): the lane read the last `per` pictures on the page and stopped, so on a channel
whose newest pictures are adverts it read the emptiest ones and reported `read 0 characters` while the day's
fixture card sat further back. Measured on t.me/s/infosat44 with 22 pictures: the last three read 0 characters
each, and picture 0 carries the fixture, the channel box and the frequency band.

The rule: walk backwards over at most `max_photos` pictures and stop once `per` of them read. `unreadable`
counts the ones that carried nothing on the way, so the health line still says how much was tried.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('tgocr', os.path.join(ROOT, 'scripts', 'telegram_ocr.py'))
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)

LONG = 'مباراة الهلال والعين على بي إن سبورت 1 الساعة الثامنة مساء بتوقيت القاهرة ' * 2


def run(texts_by_index, photos, per=2, max_photos=6):
    """`texts_by_index` maps a photo's position from the END (0 = newest) to the text it reads."""
    seen = []

    def fetch(url):
        seen.append(url)
        return b'x'

    def ocr_fn(path):
        idx = int(path.rsplit('_', 1)[1].split('.')[0])
        return texts_by_index.get(idx, ('', None))[0], texts_by_index.get(idx, ('', None))[1]

    texts, tried, last_error = tg.select_readable('ch', photos, per=per, max_photos=max_photos,
                                                  fetch=fetch, ocr_fn=ocr_fn)
    return texts, tried, last_error, seen


class PhotoChoice(unittest.TestCase):
    def test_it_does_not_stop_on_the_two_newest_when_they_carry_nothing(self):
        texts, tried, _, _ = run({3: (LONG, None)}, ['a', 'b', 'c', 'd'])
        self.assertEqual(len(texts), 1, 'the picture that carries text was never read')
        self.assertEqual(tried, 4)

    def test_it_stops_once_it_has_read_enough(self):
        texts, tried, _, _ = run({0: (LONG, None), 1: (LONG, None), 2: (LONG, None)}, ['a', 'b', 'c'])
        self.assertEqual(len(texts), 2)
        self.assertEqual(tried, 2, 'it kept reading after it had two')

    def test_the_walk_is_bounded(self):
        texts, tried, _, _ = run({}, ['a'] * 20, max_photos=6)
        self.assertEqual(texts, [])
        self.assertEqual(tried, 6, 'an unbounded walk would read twenty pictures a channel a cycle')

    def test_a_short_read_is_not_a_read(self):
        texts, tried, last_error, _ = run({0: ('كأس', None)}, ['a'])
        self.assertEqual(texts, [])
        self.assertIn('too little', last_error)

    def test_an_ocr_error_is_carried_not_swallowed(self):
        texts, tried, last_error, _ = run({0: ('', 'Failed loading language ara')}, ['a'])
        self.assertEqual(texts, [])
        self.assertEqual(last_error, 'Failed loading language ara')


if __name__ == '__main__':
    unittest.main()
