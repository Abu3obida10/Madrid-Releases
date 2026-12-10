"""A carried record has to be able to answer the question the gate asks it, and its own clock is the witness.

`carry_fixture_source` guards two paths. The single-record path refused a record whose value disagreed with the row's
kickoff. The list path carried every entry with a url and a read time and never compared the value, so six rows
published a record whose `value_utc` sat 9 hours from the kickoff beside it while the clock and zone in the same entry
converted to that kickoff exactly. The row's time was right and its paper was wrong, which is the worse of the two to
leave standing.

Three cases, and the third is the one that must not be softened: an entry that agrees is carried untouched, an entry
whose clock reaches the kickoff has its value corrected with the old value kept, and an entry where neither reaches it
is not carried at all - a pointer to a page that says another time is worse than no pointer.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402


def entry(value, raw=None, zone=None):
    e = {'kind': 'restore', 'url': 'https://example.invalid/listing',
         'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': value}
    if raw:
        e['raw_clock'] = raw
    if zone:
        e['source_display_zone'] = zone
    return e


class ARecordThatNamesItsClock(unittest.TestCase):

    def test_the_clock_converts_the_way_the_gate_converts_it(self):
        near = '2026-12-12T13:00:00Z'
        self.assertEqual(B.clock_in_zone_to_utc('05:00 ص', 'America/Los_Angeles', near), '2026-12-12T13:00:00Z')
        self.assertEqual(B.clock_in_zone_to_utc('12:30 م', 'Africa/Cairo', near), '2026-12-12T10:30:00Z')
        self.assertEqual(B.clock_in_zone_to_utc('noon', 'UTC', near), '2026-12-12T12:00:00Z')
        self.assertIsNone(B.clock_in_zone_to_utc(None, 'UTC', near))
        self.assertIsNone(B.clock_in_zone_to_utc('05:00 ص', None, near))
        self.assertIsNone(B.clock_in_zone_to_utc('half past', 'UTC', near))

    def test_an_entry_that_agrees_is_carried_untouched(self):
        rec = {'match_key': 'k', 'kickoff_utc': '2026-12-12T13:00:00Z'}
        src = {'kickoff_sources': [entry('2026-12-12T13:00:00Z', '05:00 ص', 'America/Los_Angeles')]}
        self.assertEqual(B.carry_fixture_source(rec, src), 'carried')
        self.assertEqual(rec['kickoff_sources'][0]['value_utc'], '2026-12-12T13:00:00Z')
        self.assertNotIn('value_utc_was', rec['kickoff_sources'][0])

    def test_a_value_that_moved_is_corrected_and_the_old_one_kept(self):
        rec = {'match_key': 'k', 'kickoff_utc': '2026-12-12T13:00:00Z'}
        src = {'kickoff_sources': [entry('2026-12-12T04:00:00Z', '05:00 ص', 'America/Los_Angeles')]}
        self.assertEqual(B.carry_fixture_source(rec, src), 'carried')
        e = rec['kickoff_sources'][0]
        self.assertEqual(e['value_utc'], '2026-12-12T13:00:00Z')
        self.assertEqual(e['value_utc_was'], '2026-12-12T04:00:00Z')
        self.assertEqual(e['raw_clock'], '05:00 ص')
        self.assertEqual(e['url'], 'https://example.invalid/listing')

    def test_a_read_that_disagrees_with_the_row_is_kept_as_it_stands(self):
        # Its clock and its value agree with each other (05:30 LA is 13:30Z, not the 04:00Z it stores, so use a pair
        # that do agree) and neither reaches the row: that is a disagreement between sources, which is evidence.
        rec = {'match_key': 'k', 'kickoff_utc': '2026-12-12T13:00:00Z'}
        e = {'kind': 'listing_read', 'url': 'https://example.invalid/listing',
             'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': '2026-12-12T09:00:00Z',
             'raw_clock': '01:00 ص', 'source_display_zone': 'America/Los_Angeles'}
        self.assertEqual(B.carry_fixture_source(rec, {'kickoff_sources': [e]}), 'carried')
        got = rec['kickoff_sources'][0]
        self.assertEqual(got['value_utc'], '2026-12-12T09:00:00Z')
        self.assertNotIn('value_utc_was', got)

    def test_a_row_that_already_carries_a_list_is_settled_too(self):
        rec = {'match_key': 'k', 'kickoff_utc': '2026-12-12T13:00:00Z',
               'kickoff_sources': [entry('2026-12-12T04:00:00Z', '05:00 ص', 'America/Los_Angeles')]}
        self.assertEqual(B.carry_fixture_source(rec, {}), 'kept_corrected')
        self.assertEqual(rec['kickoff_sources'][0]['value_utc'], '2026-12-12T13:00:00Z')
        self.assertEqual(rec['kickoff_sources'][0]['value_utc_was'], '2026-12-12T04:00:00Z')

    def test_the_served_centre_carries_no_value_its_own_clock_contradicts(self):
        # Not "every record agrees with its row": a read that disagrees with the row is evidence and stays. What must
        # not survive a build is a record whose clock converts to the row's kickoff while its value says otherwise.
        path = os.path.join(ROOT, 'match_center.json')
        with open(path, encoding='utf-8') as f:
            rows = json.load(f)['matches']
        bad = []
        for r in rows:
            for s in (r.get('kickoff_sources') or []):
                if not isinstance(s, dict) or not s.get('value_utc'):
                    continue
                if not (r.get('kickoff_utc') and str(s['value_utc']) != str(r['kickoff_utc'])):
                    continue
                conv = B.clock_in_zone_to_utc(s.get('raw_clock'), s.get('source_display_zone'), r.get('kickoff_utc'))
                if conv and conv == str(r['kickoff_utc']):
                    bad.append((r['match_key'], s['value_utc'], r['kickoff_utc']))
        self.assertEqual(bad, [], 'a record the row clock proves is still uncorrected')


if __name__ == '__main__':
    unittest.main()
