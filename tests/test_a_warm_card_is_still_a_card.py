"""A warm card is still a card.

Owner 2026-12-14 (parent): the reader matched `<article class="sch-match">` by equality, and the tv-guide page holds
22 articles of which 8 carry `class="sch-match sch-match-warm"`. Measured on the 16:44Z card: the reader reported 14
matches / 132 rows with a transponder where the page carries 22 / 171, and the 8 it dropped included Zed x Petrojet
and a match that was in play with no channel on it. So the fix is the class, and this is what stops it coming back.
"""
import html as html_mod
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import read_livefeed_card as r  # noqa: E402

INNER = ('<div class="sch-sat-group-label">Nilesat 201</span>'
         '<div class="sch-ch-row"><div class="sch-ch-name"><strong>أون سبورت</strong></div>'
         '<div class="sch-ch-coverage"><div class="sch-ch-sat-name">Nilesat 201</div>'
         '<span class="sch-ch-tp">11977</span></div></div>')


def card(cls, home_ar):
    payload = html_mod.escape(INNER, quote=True)
    return ('<article class="%s" data-full-channels="%s" data-server-date="2026-12-14" data-server-time="18:00">'
            '<div class="sch-compact-team-home"><span class="sch-i18n-name" data-i18n-ar="%s">%s</span></div>'
            '<div class="sch-compact-team-away"><span class="sch-i18n-name" data-i18n-ar="ضيف">ضيف</span></div>'
            '<div class="sch-time">18:00</div></article>') % (cls, payload, home_ar, home_ar)


def test_a_warm_card_is_read_like_any_other():
    page = card('sch-match', 'الأهلي المصري') + card('sch-match sch-match-warm', 'زد')
    matches = r.parse(page)
    assert [m['home_ar'] for m in matches] == ['الأهلي المصري', 'زد']
    assert all(m['channels'] and m['channels'][0]['tp'] == '11977' for m in matches)


def test_a_class_that_merely_starts_with_the_word_is_not_a_card():
    page = card('sch-matches', 'مش كارت')
    assert r.parse(page) == []
