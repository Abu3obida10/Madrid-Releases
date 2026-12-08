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
    return {'errors': [], 'warnings': [], 'fields': {}, 'status': 'ok'}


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

    def test_a_row_that_names_no_site_is_unlabelled(self):
        res = empty_res()
        V.check_score_provenance(res, [('k', self._row(source='live-lane/unstated'))], {})
        self.assertEqual(checks_of(res), {'score_unlabelled': 1})

    def test_a_row_that_names_one_site_and_points_at_another_is_wrong(self):
        res = empty_res()
        row = {'score': {'source': 'filgoal', 'verified_url': 'https://www.ysscores.com/x',
                         'verified_source': 'filgoal'}}
        V.check_score_provenance(res, [('k', row)], {})
        self.assertEqual(checks_of(res), {'score_source_url_wrong': 1})

    def test_the_old_name_is_gone(self):
        res = empty_res()
        V.check_score_provenance(res, [('k', self._row(source='unstated'))], {})
        self.assertNotIn('score_source_url_mismatch', checks_of(res))


if __name__ == '__main__':
    unittest.main()
