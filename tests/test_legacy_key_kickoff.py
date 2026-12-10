"""A legacy key names the same kickoff as the row that carries it, or it is not a legacy key.

Owner 2026-12-07: a key carrying another match's date and time passes every shape check and joins a reader to
the wrong row. It is the same defect class as a display name in an id field, so the rule is mechanical: same
date, same time, or the key leaves legacy_keys and its value is kept in rejected_legacy_keys.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
CENTER = os.path.join(ROOT, 'match_center.json')


def row(key, legacy):
    return {'match_key': key, 'legacy_keys': list(legacy)}


class SplitLegacyKeys(unittest.TestCase):
    def test_a_key_with_the_same_kickoff_stays(self):
        r = row('2026-12-06|13:00|al-ahly|zamalek', ['2026-12-06|13:00|ys:1|ys:2'])
        kept, rejected, own_dropped = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (1, 0))
        self.assertEqual(r['legacy_keys'], ['2026-12-06|13:00|ys:1|ys:2'])
        self.assertNotIn('rejected_legacy_keys', r)

    def test_a_key_with_another_date_leaves_the_row_and_is_recorded(self):
        bad = '2027-01-08|17:00|raja-club-athletic|al-ahly-egypt'
        r = row('2026-12-20|16:00|ys:101745|ys:102049',
                ['2026-12-20|16:00|ys:101745|ys:102049', bad])
        kept, rejected, own_dropped = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected, own_dropped), (0, 1, 1))
        # the own key left without a record and the bad key left with one, so the list itself is gone
        self.assertNotIn('legacy_keys', r)
        self.assertEqual([j['key'] for j in r['rejected_legacy_keys']], [bad])
        self.assertIn('2027-01-08', r['rejected_legacy_keys'][0]['why'])

    def test_a_key_with_the_same_date_and_another_time_leaves_the_row(self):
        bad = '2026-12-05|16:35|ys:10260|ys:8669'
        r = row('2026-12-05|15:00|ys:10260|ys:8669', [bad])
        kept, rejected, own_dropped = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (0, 1))
        self.assertNotIn('legacy_keys', r)
        self.assertEqual(r['rejected_legacy_keys'][0]['key'], bad)

    def test_a_key_with_no_time_leaves_the_row(self):
        r = row('2026-12-06|13:00|a|b', ['2026-12-06'])
        kept, rejected, own_dropped = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (0, 1))

    def test_an_iso_form_key_naming_the_same_kickoff_stays(self):
        # 2026-12-07T18:15:00Z|ys:101614|n:... is the same kickoff as 2026-12-07|18:15|ys:101614|ys:102145 in
        # another notation; the raw first field is not a date, so the comparison has to read the shape.
        good = '2026-12-07T18:15:00Z|ys:101614|n:نيفتشيفرغانه'
        bad = '2026-12-07T17:00:00Z|ys:101614|n:نيفتشيفرغانه'
        r = row('2026-12-07|18:15|ys:101614|ys:102145', [good, bad])
        kept, rejected, own_dropped = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected), (1, 1))
        self.assertEqual(r['legacy_keys'], [good])
        self.assertEqual(r['rejected_legacy_keys'][0]['key'], bad)

    def test_the_rows_own_key_is_not_a_legacy_key(self):
        # 2026-12-10 (owner): 595 of 699 served rows carried their current key inside legacy_keys - a list named
        # "the keys this row used to have" holding the key it has now. Nothing broke on it, which is why it lived.
        own = '2026-12-06|13:00|ys:8315|ys:8633'
        r = row(own, [own, '2026-12-06|13:00|al-ahly|zamalek'])
        kept, rejected, own_dropped = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected, own_dropped), (1, 0, 1))
        self.assertEqual(r['legacy_keys'], ['2026-12-06|13:00|al-ahly|zamalek'])
        self.assertNotIn('rejected_legacy_keys', r)

    def test_a_row_whose_only_legacy_key_is_its_own_loses_the_list(self):
        own = '2026-12-06|13:00|ys:8315|ys:8633'
        r = row(own, [own])
        kept, rejected, own_dropped = B.split_legacy_keys([r])
        self.assertEqual((kept, rejected, own_dropped), (0, 0, 1))
        self.assertNotIn('legacy_keys', r)

    def test_the_dropped_own_key_is_not_written_into_the_rejected_list(self):
        # a rejected key is an alias the row refuses; the own key is not an alias at all, so recording it there
        # would be the same mistake in a second field
        own = '2026-12-06|13:00|ys:8315|ys:8633'
        r = row(own, [own])
        B.split_legacy_keys([r])
        self.assertNotIn('rejected_legacy_keys', r)

    def test_a_second_run_is_stable(self):
        r = row('2026-12-06|13:00|a|b', ['2026-12-07|13:00|c|d'])
        B.split_legacy_keys([r])
        once = json.dumps(r, sort_keys=True)
        B.split_legacy_keys([r])
        self.assertEqual(once, json.dumps(r, sort_keys=True))


def _key_ids(k):
    parts = str(k or '').split('|')
    return tuple(parts[-2:]) if len(parts) >= 3 else ()


def _key_date_time(k):
    """(date, time) from a key, tolerating a key that jammed the whole timestamp into one field."""
    parts = str(k or '').split('|')
    date = parts[0] if parts else ''
    time = parts[1] if len(parts) > 1 else ''
    if 'T' in date:
        date, time = date[:10], date[11:16]
    elif 'T' in time:
        time = time[11:16]
    return (date, time)


def bad_legacy_keys(rows):
    """Legacy keys that name another fixture's kickoff.

    A row's own earlier kickoffs are allowed: the one it was corrected away from (kickoff_source_time), and any
    spelling of the same earlier kickoff the row also carries under its own ids - a cross-source key names the same
    match with slug ids instead of ys ids, and a re-key can leave the timestamp jammed into one field. What must not
    happen is a key naming a kickoff this row never had.
    """
    bad = []
    for r in rows:
        own = _key_date_time(r.get('match_key'))
        if not (len(own[0]) == 10 and own[0][4] == '-' and own[0][7] == '-'):
            continue                      # a postponed key carries no date, so there is no kickoff to compare
        src = str(r.get('kickoff_source_time') or '')
        allowed = {own}
        if len(src) >= 16:
            allowed.add((src[:10], src[11:16]))
        own_ids = _key_ids(r.get('match_key'))
        for k in r.get('legacy_keys') or []:
            if _key_ids(k) == own_ids:
                allowed.add(_key_date_time(k))
        for k in r.get('legacy_keys') or []:
            if _key_date_time(k) in allowed:
                continue
            bad.append((r.get('match_key'), k))
    return bad

class ServedFile(unittest.TestCase):
    """The published centre: no row may carry a legacy key that disagrees with its own kickoff."""

    def setUp(self):
        with open(CENTER, encoding='utf-8') as f:
            self.rows = json.load(f)['matches']

    def test_no_legacy_key_names_another_fixture(self):
        """A corrected row names its own previous time in a legacy key; that is the record, not a defect.

        Owner 2026-12-08 (parent): the earlier shape of this test said "no legacy key disagrees with its own
        kickoff", which silently encoded "corrections never happen" as a side effect of "keys never point at the
        wrong fixture". Only the second is the invariant. A legacy key may name THIS fixture's earlier kickoff -
        same id pair, or exactly the time the row recorded in kickoff_source_time - and never another fixture's.
        """
        bad = bad_legacy_keys(self.rows)
        self.assertEqual(bad, [], '%d legacy keys name another fixture: %r' % (len(bad), bad[:5]))

    def test_a_legacy_key_naming_another_fixture_is_still_red(self):
        """The narrowed rule still bites: a key that belongs to another match is caught."""
        row_ = {'match_key': '2027-01-03|15:15|ys:8633|ys:8305',
                'kickoff_source_time': '2027-01-03T14:00:00Z',
                'legacy_keys': ['2027-01-03|14:00|ys:8633|ys:8305',        # this fixture's own earlier kickoff
                                '2026-12-20|20:00|ys:9999|ys:8888']}       # another match entirely
        bad = bad_legacy_keys([row_])
        self.assertEqual(bad, [('2027-01-03|15:15|ys:8633|ys:8305', '2026-12-20|20:00|ys:9999|ys:8888')])

    def test_a_rejected_key_is_recorded_with_its_value(self):
        for r in self.rows:
            for j in r.get('rejected_legacy_keys') or []:
                self.assertTrue(j.get('key'), r.get('match_key'))
                self.assertTrue(j.get('why'), r.get('match_key'))
                self.assertNotIn(j['key'], r.get('legacy_keys') or [], r.get('match_key'))


if __name__ == '__main__':
    unittest.main()
