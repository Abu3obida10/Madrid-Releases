"""The row that says it has no clock has to say why, in the words the gate reads.

Fourteen rows in match_details/index.json carried a correct key - `date|NA|ys:HOME|ys:AWAY`, no kickoff,
`kickoff_time_unknown: true` - and blocked anyway. The gate's honest-NA excuse asks a row for `kickoff_state:
not_announced` and a `kickoff_reason_ar` beside it, because an NA with nothing written next to it is a deleted field
and not a stated unknown. This index wrote neither name: it wrote `no_read_reason_code: reason_not_recorded`, which
says the read did not record why. That is a hole, not a reason.

So the build carries the centre's own statement onto the row and onto the document. The wording is the centre's,
copied verbatim: this build writes no sentence of its own about a source's silence. A fixture whose centre record
carries no statement keeps the hole it has, and the gate keeps blocking on it - inventing a reason would be the same
defect in the other direction, which is why the second test here is about what the build must NOT write.

Measured on the served tree: the gate's `match_key_shape` goes 14 -> 0, and the centre carries `kickoff_state:
not_announced` with a reason on all 14 of its not-announced rows, so no row depends on an invented field.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, 'scripts'), os.path.join(ROOT, 'scripts', 'feed_gate')):
    if p not in sys.path:
        sys.path.insert(0, p)

from feed_gate import validate_feeds as V  # noqa: E402
import build_match_details_feed as B  # noqa: E402

KEY = '2027-01-10|NA|ys:8633|ys:8581'
REASON = 'الليغا ما أعلنتش وقت ماتش ليفانتي؛ النادي نفسه كاتب 10 يناير'


def centre_rec(**extra):
    rec = {'match_key': KEY, 'kickoff_utc': None, 'status': 'not_started',
           'home_ar': 'ريال مدريد', 'away_ar': 'ليفانتي'}
    rec.update(extra)
    return rec


class TheBuildCarriesTheReason(unittest.TestCase):

    def test_the_row_and_the_document_carry_the_centres_words(self):
        doc, row = B.unread_followed_row(centre_rec(kickoff_state='not_announced',
                                                    kickoff_reason_ar=REASON), 'الدوري الإسباني')
        for target in (doc, row):
            self.assertEqual('not_announced', target.get('kickoff_state'))
            self.assertEqual(REASON, target.get('kickoff_reason_ar'))
            self.assertIsNone(target.get('kickoff_utc'))

    def test_the_gate_accepts_the_row_the_build_writes(self):
        # The two halves have to agree: what the builder writes is what the check reads.
        _doc, row = B.unread_followed_row(centre_rec(kickoff_state='not_announced',
                                                     kickoff_reason_ar=REASON), 'الدوري الإسباني')
        res = {'errors': [], 'warnings': []}
        V.check_key_pattern(res, [(KEY, row)], None)
        self.assertEqual([], [e['check'] for e in res['errors']], res['errors'])

    def test_the_same_row_without_the_carry_still_blocks(self):
        # The defect this patch repairs, kept as a test so the carry cannot quietly stop being needed.
        _doc, row = B.unread_followed_row(centre_rec(), 'الدوري الإسباني')
        res = {'errors': [], 'warnings': []}
        V.check_key_pattern(res, [(KEY, row)], None)
        self.assertEqual(['match_key_shape'], [e['check'] for e in res['errors']])

    def test_a_centre_with_no_reason_gets_no_invented_reason(self):
        # The centre states the state and writes no sentence. The state is copied because the centre said it; the
        # reason is not written, because a reason nobody wrote is the defect this whole family is about - and the
        # gate goes on blocking the row, which is the point: a hole stays a hole until someone fills it.
        doc, row = B.unread_followed_row(centre_rec(kickoff_state='not_announced'), 'الدوري الإسباني')
        for target in (doc, row):
            self.assertNotIn('kickoff_reason_ar', target)
            self.assertEqual('not_announced', target.get('kickoff_state'))
        res = {'errors': [], 'warnings': []}
        V.check_key_pattern(res, [(KEY, row)], None)
        self.assertEqual(['match_key_shape'], [e['check'] for e in res['errors']])

    def test_a_row_with_a_kickoff_carries_no_statement_about_missing_it(self):
        rec = centre_rec(kickoff_utc='2027-01-10T15:00:00Z', kickoff_state='not_announced',
                         kickoff_reason_ar=REASON)
        _doc, row = B.unread_followed_row(rec, 'الدوري الإسباني')
        self.assertNotIn('kickoff_state', row)
        self.assertNotIn('kickoff_reason_ar', row)


if __name__ == '__main__':
    unittest.main()
