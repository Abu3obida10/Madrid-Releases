"""A Latin name the feed printed becomes the map's Arabic spelling, or it stays Latin. Nothing is transliterated."""
import importlib.util
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import unittest

spec = importlib.util.spec_from_file_location(
    'bms', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'build_match_scorers.py'))
bms = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bms)

MAP = {
    'names': {
        'Mateus Mane': {'ar': 'ماتيوس ماني', 'athlete_id': '198793',
                        'source': '365scores', 'source_url': 'https://example.test/athletes/?athletes=198793'},
        'Zinho Gano': {'ar': 'زينهو جانو', 'athlete_id': '1236',
                       'source': '365scores', 'source_url': 'https://example.test/athletes/?athletes=1236'},
        'No Arabic Yet': {'athlete_id': '999', 'source_url': 'https://example.test/athletes/?athletes=999'},
    }
}


def _map(tmp_path=None):
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_name_map_test.json')
    with open(p, 'w', encoding='utf-8') as fh:
        json.dump(MAP, fh, ensure_ascii=False)
    return p


def run(scorers, map_path):
    by_name, by_id = bms.load_name_map(map_path)
    filled = bms.fill_names_from_map(scorers, by_name, by_id)
    os.unlink(map_path)
    return filled




class TheMapFillsAnArabicNameOrLeavesItLatin(unittest.TestCase):
    def test_athlete_id_match_fills_the_arabic_name(self):
        s = [{'player_name_ar': 'Mateus Mané', 'photo': 'https://img.test/v7/Athletes/198793'}]
        filled = run(s, _map())
        assert s[0]['player_name_ar'] == 'ماتيوس ماني'
        assert s[0]['name_latin'] == 'Mateus Mané'
        assert s[0]['name_lang'] == 'ar'
        assert s[0]['name_ar_matched_by'] == 'athlete_id'
        assert s[0]['name_ar_source'].endswith('198793')
        assert filled == ['Mateus Mané']


    def test_exact_name_match_when_the_photo_carries_no_athlete_id(self):
        s = [{'player_name_ar': 'Zinho Gano', 'photo': None}]
        run(s, _map())
        assert s[0]['player_name_ar'] == 'زينهو جانو'
        assert s[0]['name_ar_matched_by'] == 'exact_name'


    def test_a_name_the_map_has_not_resolved_stays_latin(self):
        s = [{'player_name_ar': 'Harry Boyes', 'photo': 'https://img.test/v23/Athletes/94797'}]
        filled = run(s, _map())
        assert s[0]['player_name_ar'] == 'Harry Boyes'
        assert 'name_ar_source' not in s[0]
        assert 'name_lang' not in s[0]
        assert filled == []


    def test_an_arabic_name_is_never_touched(self):
        s = [{'player_name_ar': 'محمد صلاح', 'photo': 'https://img.test/v1/Athletes/198793'}]
        run(s, _map())
        assert s[0]['player_name_ar'] == 'محمد صلاح'
        assert 'name_latin' not in s[0]


    def test_a_map_entry_with_no_arabic_spelling_is_not_used(self):
        s = [{'player_name_ar': 'No Arabic Yet', 'photo': 'https://img.test/v1/Athletes/999'}]
        filled = run(s, _map())
        assert s[0]['player_name_ar'] == 'No Arabic Yet'
        assert filled == []


    def test_the_photo_url_id_is_read_and_a_missing_photo_is_safe(self):
        assert bms.athlete_id_of('https://imagecache.test/image/upload/v17/Athletes/143582') == '143582'
        assert bms.athlete_id_of(None) is None
        assert bms.athlete_id_of('https://imagecache.test/Athletes/default.png') is None


if __name__ == '__main__':
    unittest.main()
