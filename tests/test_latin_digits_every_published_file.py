"""Arabic-Indic digits are converted everywhere except the Quran files, named by name.

Owner rule 2026-12-19: "أرقام لاتينية في كل حاجة، والعربية-الهندية في محتوى القرآن بس." Measured that day: 3448 such
digits in 7 served files, 3435 of them inside names the source prints.
"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import arabic_digits as AD
import guard_latin_digits as G


def test_a_string_is_converted():
    assert AD.to_latin('يوتلسات ٨ غرب ب') == 'يوتلسات 8 غرب ب'
    assert AD.to_latin('على ٣٦٥') == 'على 365'
    assert AD.to_latin('۱۵') == '15', 'Persian digits are the same defect'


def test_nested_values_are_converted_and_keys_are_left_alone():
    doc = {'names': {'فيليم ٢': ['بدر ٢٦ شرق', 4]}}
    out = AD.to_latin(doc)
    assert out == {'names': {'فيليم ٢': ['بدر 26 شرق', 4]}}, 'a key is not a value'


def test_a_quran_file_is_never_touched(tmp_path):
    p = tmp_path / 'waaz.json'
    p.write_text(json.dumps({'aya': '﴿٣﴾'}, ensure_ascii=False), encoding='utf-8')
    assert AD.sweep_file(str(p)) == (0, 0)
    assert '٣' in p.read_text(encoding='utf-8')


def test_a_file_not_in_the_whitelist_is_converted(tmp_path):
    p = tmp_path / 'match_new.json'
    p.write_text(json.dumps({'name_ar': 'نايل سات ٧ غرب'}, ensure_ascii=False), encoding='utf-8')
    before, after = AD.sweep_file(str(p))
    assert (before, after) == (1, 0)
    assert json.load(open(p, encoding='utf-8'))['name_ar'] == 'نايل سات 7 غرب'


def test_the_guard_refuses_by_name_and_spares_the_quran(tmp_path):
    (tmp_path / 'waaz.json').write_text(json.dumps({'a': '﴿٣﴾'}, ensure_ascii=False), encoding='utf-8')
    (tmp_path / 'match_satellite.json').write_text(
        json.dumps({'matches': [{'sat': 'سهيل ٢'}]}, ensure_ascii=False), encoding='utf-8')
    assert G.main([str(tmp_path)]) == 1
    AD.sweep_file(str(tmp_path / 'match_satellite.json'))
    assert G.main([str(tmp_path)]) == 0
