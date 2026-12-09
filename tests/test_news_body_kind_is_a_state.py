"""A word the file chose is not a value somebody forgot to fill, and the headline stays checked.

Owner 2026-12-09 (parent): "الخطأ ده كان هيغطي على placeholder حقيقي في نفس الملف" - the news lane began writing
body_kind (article|post|none) at 07:47Z, the gate counted every `none` as a placeholder string, and the published
news.json carried 59 placeholder errors at 08:44Z while the real placeholder count in that file was 0. A false
count under the same name is a blindfold: a real placeholder in the same file hides inside it. So both facts are
pinned here on the same row - `none` passes, and a real placeholder in the headline still turns the gate red.

The second hole this closes: a headline is free text and the junk check skipped free text, so a builder template
left in a headline (`{title}`) was invisible to the gate. It is a finding now; a url endpoint template is not.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


def checks_of(res):
    return {e['check']: e['count'] for e in res['errors']}


def empty_res():
    return {'errors': [], 'warnings': [], 'fields': {}, 'status': 'ok'}


def item(**extra):
    row = {'id': 'n1', 'title_ar': 'الأهلي يفوز على الزمالك', 'published_at': '2026-12-09T08:00:00Z',
           'body_kind': 'none'}
    row.update(extra)
    return row


class TheNoBodyStateIsAState(unittest.TestCase):
    def _hygiene(self, *rows):
        res = empty_res()
        V.check_text_hygiene(res, [(r['id'], r) for r in rows], V.SPECS['news.json'])
        return checks_of(res)

    def test_each_of_the_three_words_passes(self):
        for word in ('article', 'post', 'none'):
            self.assertEqual({}, self._hygiene(item(body_kind=word)), word)

    def test_a_real_placeholder_in_the_headline_still_turns_the_gate_red(self):
        self.assertEqual({'placeholder': 1}, self._hygiene(item(title_ar='غير معروف')))

    def test_a_template_left_in_the_headline_turns_the_gate_red(self):
        self.assertEqual({'template_junk': 1}, self._hygiene(item(title_ar='{title}')))

    def test_a_real_placeholder_beside_the_state_is_counted_on_its_own(self):
        # both facts in one file: one row carries the vocabulary word, one carries a placeholder
        self.assertEqual({'placeholder': 1}, self._hygiene(item(id='a'), item(id='b', title_ar='none')))

    def test_a_body_field_is_still_checked(self):
        self.assertEqual({'placeholder': 1}, self._hygiene(item(body_ar='غير متاح')))

    def test_a_url_endpoint_template_is_not_a_leak(self):
        self.assertEqual({}, self._hygiene(item(url='https://www.ysscores.com/ar/match/{id}/')))

    def test_an_em_dash_inside_a_carried_body_is_a_warning_not_an_error(self):
        # Owner 2026-12-09 (parent): the body is the publisher's own text, carried off their page. A dash in it is
        # their punctuation; calling it a missing value made one em dash the only thing failing news.json.
        res = empty_res()
        V.check_text_hygiene(res, [('n1', item(body_ar='الدوحة – افتتح مركز الجزيرة للدراسات'))],
                             V.SPECS['news.json'])
        self.assertEqual(checks_of(res).get('dash', 0), 0)
        self.assertEqual({w['check']: w['count'] for w in res['warnings']}.get('dash_in_prose'), 1)

    def test_a_body_that_is_only_a_dash_is_still_an_error(self):
        self.assertEqual({'dash': 1}, self._hygiene(item(body_ar='—')))

    def test_a_dash_in_a_value_we_write_is_still_an_error(self):
        # the exemption is the publisher's prose, not the file: a field this lane fills keeps the strict rule
        self.assertEqual({'dash': 1}, self._hygiene(item(url='https://example.com/a–b')))


if __name__ == '__main__':
    unittest.main()
