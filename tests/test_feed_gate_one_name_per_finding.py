"""One name per finding: a check whose name says one thing and whose number counts another is unreadable.

Owner 2026-12-09 (parent): "اسم واحد يجمع اتنين هو اللي خلّى «٣١ مشكلة» تطلع «٠ مشكلة»." Two cases, both measured on
the served files at 00:52 Cairo:

  score_source_url_mismatch  31 rows said to name one site and point at another; all 31 named no site at all, and
                             the real mismatch count was 0.
  photo                      8 rows said to be "not a real http(s) URL"; all 8 were real urls to the source's own
                             stand-in image, and the invalid count was 0.

Each condition now has its own name, so the number under a name is the number of that thing.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


def checks_of(res):
    return {e['check']: e['count'] for e in res['errors']}


def empty_res():
    return {'errors': [], 'warnings': [], 'fields': {}, 'status': 'ok', 'metrics': {}, 'sets': {}}


class PhotosAreTwoFindings(unittest.TestCase):
    def test_a_url_that_is_not_http_is_invalid(self):
        res = empty_res()
        V.check_photos(res, [('k', {'scorers': [{'photo': 'ftp://x/y.png'}]})])
        self.assertEqual(checks_of(res), {'photo_url_invalid': 1})

    def test_the_sources_own_stand_in_image_is_a_placeholder_not_a_broken_url(self):
        res = empty_res()
        V.check_photos(res, [('k', {'scorers': [{'photo': 'https://imgs.ysscores.com/player/48/no_player.png'}]})])
        self.assertEqual(checks_of(res), {'photo_placeholder': 1})

    def test_the_old_name_is_gone(self):
        res = empty_res()
        V.check_photos(res, [('k', {'scorers': [{'photo': 'nope'}, {'photo': 'https://x/no-photo.png'}]})])
        self.assertNotIn('photo', checks_of(res))
        self.assertEqual(checks_of(res), {'photo_url_invalid': 1, 'photo_placeholder': 1})


class ScoreProvenanceIsTwoFindings(unittest.TestCase):
    def _row(self, **score):
        return {'score': dict(score), 'source_url': 'https://www.ysscores.com/match/1'}

    # Owner 2026-12-09 (parent 15:20): the source_url / source_url_source half of check_score_provenance is gone.
    # source_url_source is derived from the host of source_url (scripts/score_provenance.py:63-66), so the two can
    # never disagree and the comparison could never fail. The tests for it went with it: they tested a behaviour
    # that no longer exists, and a row carrying a page now says nothing about provenance either way.

    def test_a_row_that_names_one_site_and_points_at_another_is_wrong(self):
        res = empty_res()
        # reread_at so the only finding here is the url conflict: a row with a page and no read is its own finding
        # (verified_without_page, owner 2026-12-09 17:33) and this test is about the name.
        row = {'score': {'source': 'filgoal', 'verified_url': 'https://www.ysscores.com/x',
                         'verified_source': 'filgoal', 'reread_at': '2026-12-09T15:20:00Z'}}
        V.check_score_provenance(res, [('k', row)], {})
        self.assertEqual(checks_of(res), {'score_verified_url_conflict': 1})

    def test_a_row_carrying_a_page_and_no_label_is_not_a_finding(self):
        res = empty_res()
        V.check_score_provenance(res, [('k', self._row(source='365scores', source_url_source='filgoal'))], {})
        self.assertEqual(checks_of(res), {})

    def test_the_old_name_is_gone(self):
        res = empty_res()
        V.check_score_provenance(res, [('k', self._row(source='unstated'))], {})
        self.assertNotIn('score_source_url_mismatch', checks_of(res))


class AnEnumStateIsNotAPlaceholder(unittest.TestCase):
    """Owner 2026-12-09 (parent): "الحقل الواحد بيتعدّ في ملف ومش بيتعدّ في التاني" - `score` and `goals_witness`
    were counted as stand-in text in the details index and excluded in the centre. A value that says "there is no
    source" is a state the file chose to write, not a placeholder somebody forgot to fill."""

    def _hygiene(self, row, file='match_details/index.json'):
        res = empty_res()
        V.check_text_hygiene(res, [('k', row)], V.SPECS[file])
        return checks_of(res)

    def test_the_no_source_state_is_a_state_in_the_details_index(self):
        row = {'status': 'finished', 'score': {'home': 1, 'away': 0, 'source': 'none'},
               'goals_witness': 'none'}
        self.assertEqual({}, self._hygiene(row))

    def test_a_real_placeholder_in_a_value_field_is_still_counted(self):
        row = {'status': 'finished', 'venue': {'name_ar': '\u063a\u064a\u0631 \u0645\u0639\u0631\u0648\u0641'}}
        self.assertEqual({'placeholder': 1}, self._hygiene(row))

    def test_the_two_files_hold_the_field_to_the_same_rule(self):
        row = {'status': 'finished', 'score': {'home': 1, 'away': 0, 'source': 'none'}}
        self.assertEqual({}, self._hygiene(row, 'match_center.json'))
        self.assertEqual({}, self._hygiene(row, 'match_details/index.json'))


if __name__ == '__main__':
    unittest.main()
