"""Every number the files publish is written in Latin digits, and none is left behind.

Owner 2026-12-15 (parent 16:22). The app's font has no glyph for U+066B, so a frequency written «١١٩٢٠٫٢» drew as
`11116□5` on the television - a number that is not there. The mapping already existed in
`build_match_sat_verified.py` for the same reason and nobody wired it to the two other files.

These tests pin the conversion, the count it prints, and the guard that refuses a document still carrying one.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import latin_digits as ld  # noqa: E402


def test_arabic_indic_digits_become_latin():
    assert ld.latin_digits('١١٩٢٠') == '11920'
    assert ld.latin_digits('قناة ٣') == 'قناة 3'


def test_the_two_arabic_separators_are_the_ones_the_font_is_missing():
    """U+066B is the character that drew a box; it is a decimal point, and it has to become one."""
    assert ld.latin_digits('١١٩٢٠٫٢') == '11920.2'
    assert ld.latin_digits('١٬٢٣٤') == '1,234'


def test_a_latin_string_is_left_byte_for_byte():
    s = 'beIN 3 12245 V · 7.3W'
    assert ld.latin_digits(s) == s


def test_non_strings_are_returned_untouched():
    """The walker hands it whatever it finds; a number or a None must not become a string."""
    for v in (None, 7, 3.5, True):
        assert ld.latin_digits(v) is v


def test_the_walk_counts_what_it_changed():
    doc = {'a': 'قناة ٣', 'b': ['١٢', 'ok'], 'c': {'d': '٫'}, 'e': 5}
    strings, chars = ld.latin_digits_everywhere(doc)
    assert (strings, chars) == (3, 4), (strings, chars)
    assert doc['a'] == 'قناة 3' and doc['b'][0] == '12' and doc['c']['d'] == '.'


def test_a_second_pass_finds_nothing_to_do():
    """Idempotence is what makes the printed count readable: a second cycle must print 0, not the same number."""
    doc = {'a': 'قناة ٣', 'b': ['١١٩٢٠٫٢']}
    ld.latin_digits_everywhere(doc)
    assert ld.latin_digits_everywhere(doc) == (0, 0)


def test_the_guard_names_every_string_still_carrying_one():
    """One entry per string, with the path that holds it and the first character found there.

    A path is what a reader needs to find the row; the character is what proves the guard looked at the text and not
    at the path.
    """
    doc = {'rows': [{'note': '١١٩٢٠٫٢'}, {'note': 'ok'}], 'top': '٣'}
    left = ld.arabic_indic_left(doc)
    assert len(left) == 2, left
    paths = sorted(p for p, _ in left)
    assert paths == ['/rows[0]/note', '/top'], paths
    assert dict(left)['/top'] == '٣'
    assert dict(left)['/rows[0]/note'] == '١'


def test_a_clean_document_has_nothing_left():
    assert ld.arabic_indic_left({'a': '11920.2', 'b': ['ok']}) == []


def test_both_writers_call_it():
    """A module nobody calls is a module that does not exist: the two files that publish numbers must wire it."""
    root = Path(__file__).resolve().parents[1] / 'scripts'
    for name in ('channel_merge.py', 'build_channels_frequencies.py'):
        text = (root / name).read_text(encoding='utf-8')
        assert 'import latin_digits' in text, name
        assert 'latin_digits_everywhere(' in text, name
        assert 'arabic_indic_left(' in text, name
