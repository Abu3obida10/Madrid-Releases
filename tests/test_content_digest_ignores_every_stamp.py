"""A stamp is not content, in either digest, and a read clock is not a stamp.

2026-12-11 (parent): validate_feeds.content_digest strips STAMP_KEYS before hashing, and the revert check reads the
digest history it produces. A file republished under a new `updated` with identical data must therefore hash the same
as the version before it - otherwise "the same data came back" reads as "new content arrived", which is the exact case
the digest exists to catch. The same is true of `generated`, which five published files carry as their only stamp.

The other direction is the reason substantive_digest exists: a read clock is a fact from the source, not a claim about
when the file was written, so content_digest keeps it (the bytes did change) and substantive_digest drops it (what the
file says did not). Pinned here so neither half drifts into the other.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import validate_feeds as V  # noqa: E402


def doc(**extra):
    base = {'matches': [{'match_key': 'a', 'score_home': 2}], 'note': 'x'}
    base.update(extra)
    return base


class AStampIsNotContent(unittest.TestCase):
    def test_every_stamp_field_leaves_the_content_digest_alone(self):
        for field in ('updated', 'updated_at', 'generated', 'generated_at', 'generated_utc', 'refreshed_at'):
            self.assertIn(field, V.STAMP_KEYS, '%s is a stamp in the one definition and must be stripped' % field)
            self.assertEqual(V.content_digest(doc(**{field: '2026-12-11T00:00:00Z'})),
                             V.content_digest(doc(**{field: '2026-12-11T09:00:00Z'})),
                             'a republish under a new %s reads as new content' % field)

    def test_a_read_clock_is_content_for_the_revert_question_and_not_for_the_frozen_question(self):
        a = doc(matches=[{'match_key': 'a', 'read_at_utc': '2026-12-11T00:00:00Z'}])
        b = doc(matches=[{'match_key': 'a', 'read_at_utc': '2026-12-11T09:00:00Z'}])
        self.assertNotEqual(V.content_digest(a), V.content_digest(b),
                            'the bytes did change, and the revert check asks about bytes')
        self.assertEqual(V.substantive_digest(a), V.substantive_digest(b),
                         'what the file says did not change, so its stamp has not frozen')

    def test_a_real_change_still_moves_both(self):
        a = doc()
        b = doc(matches=[{'match_key': 'a', 'score_home': 3}])
        self.assertNotEqual(V.content_digest(a), V.content_digest(b))
        self.assertNotEqual(V.substantive_digest(a), V.substantive_digest(b))


if __name__ == '__main__':
    unittest.main()
