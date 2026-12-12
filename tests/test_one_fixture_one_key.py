"""One fixture, one key: a key the centre replaced does not stay in the file beside the new one.

Pipeline parent 2026-12-12 19:41: `match_channels.json` carried `2026-12-12|17:30|ys:101918|ys:101916` while the
centre had moved that fixture to `16:00` and recorded the old key in `legacy_keys`. The row never moved, because
the old key has the centre's shape (`ys:`), so `rekey_rows` took the "already canonical, leave it alone" branch
before it ever consulted the centre's record. `match_live.json` published the same match twice on the new key.

What is pinned here:
* a row on a key the centre replaced is moved, not kept, and the old key is recorded on the row;
* the file ends with one row per fixture - the old key is gone;
* two rows on the same key are merged into one rather than published twice;
* a file that still carries one key twice cannot leave `apply_to_doc`;
* a row on a key the centre never replaced is still left alone, so the fix does not rekey what it should not.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import centre_legacy_map as C  # noqa: E402

OLD = '2026-12-12|17:30|ys:101918|ys:101916'
NEW = '2026-12-12|16:00|ys:101918|ys:101916'
OTHER = '2026-12-12|19:45|ys:8121|ys:9848'


def centre(new_key=NEW, legacy=(OLD,), kickoff='2026-12-12T16:00:00Z'):
    return [{'match_key': new_key, 'kickoff_utc': kickoff, 'home_ar': 'النصر السعودي', 'away_ar': 'الشباب السعودي',
             'legacy_keys': list(legacy)}]


def row(key, **kw):
    r = {'match_key': key, 'date': '2026-12-12', 'kickoff_utc': '2026-12-12T16:00:00Z',
         'home_ar': 'النصر السعودي', 'away_ar': 'الشباب السعودي', 'status': 'live', 'minute': 75}
    r.update(kw)
    return r


class AKeyTheCentreReplacedIsMoved(unittest.TestCase):

    def test_the_old_key_does_not_survive_beside_the_new_one(self):
        rows = [row(OLD, channel_ar='beIN Sports 1')]
        out, counts, key_map = C.apply_to_doc(rows, centre())
        self.assertEqual([r['match_key'] for r in out], [NEW])
        self.assertEqual(key_map, {OLD: NEW})
        self.assertEqual(counts['rekeyed_canonical_legacy'], 1)
        self.assertEqual(counts['rekeyed_by_legacy'], 1)
        self.assertEqual(out[0]['legacy_keys'], [OLD])

    def test_the_moved_row_keeps_its_payload(self):
        out, _, _ = C.apply_to_doc([row(OLD, channel_ar='beIN Sports 1')], centre())
        self.assertEqual(out[0]['channel_ar'], 'beIN Sports 1')
        self.assertEqual(out[0]['minute'], 75)

    def test_two_rows_on_the_same_key_are_published_once(self):
        rows = [row(NEW, ys_match_id='5970221'), row(NEW, source_match_id='4789405')]
        out, counts, _ = C.apply_to_doc(rows, centre())
        self.assertEqual(len(out), 1)
        self.assertEqual(counts['duplicate_canonical'], 1)
        self.assertEqual(out[0]['ys_match_id'], '5970221')
        self.assertEqual(out[0]['source_match_id'], '4789405')

    def test_the_old_key_moves_even_when_the_new_row_already_exists(self):
        rows = [row(NEW, ys_match_id='5970221'), row(OLD, channel_ar='beIN Sports 1')]
        out, counts, _ = C.apply_to_doc(rows, centre())
        self.assertEqual([r['match_key'] for r in out], [NEW])
        self.assertEqual(out[0]['channel_ar'], 'beIN Sports 1')
        self.assertEqual(out[0]['legacy_keys'], [OLD])

    def test_a_canonical_key_the_centre_never_replaced_is_left_alone(self):
        rows = [row(OTHER)]
        out, counts, key_map = C.apply_to_doc(rows, centre())
        self.assertEqual([r['match_key'] for r in out], [OTHER])
        self.assertEqual(key_map, {})
        self.assertEqual(counts['already_canonical'], 1)
        self.assertEqual(counts['rekeyed_canonical_legacy'], 0)

    def test_the_row_is_still_counted_once(self):
        out, counts, _ = C.apply_to_doc([row(OLD)], centre())
        counted = (counts['already_canonical'] + counts['duplicate_canonical'] + counts['rekeyed_by_legacy']
                   + counts['rekeyed_by_id'] + counts['unkeyed_name_key'] + counts['rows_without_key'])
        self.assertEqual(counted, counts['rows_in'])
        self.assertEqual(counts['rows_out'], len(out))


class ADuplicateKeyCannotLeaveTheBuilder(unittest.TestCase):

    def test_the_guard_raises_on_one_key_twice(self):
        with self.assertRaises(AssertionError):
            C.assert_one_row_per_key([row(NEW), row(NEW)])

    def test_the_guard_passes_one_row_per_fixture(self):
        self.assertEqual(C.assert_one_row_per_key([row(NEW), row(OTHER)]), 2)

    def test_apply_to_doc_refuses_a_duplicate_the_merge_could_not_see(self):
        # a key repeated with allow_merge=False is the shape a builder can still hand in
        with self.assertRaises(AssertionError):
            C.apply_to_doc([row(NEW), row(NEW)], centre(), allow_merge=False)


if __name__ == '__main__':
    unittest.main()
