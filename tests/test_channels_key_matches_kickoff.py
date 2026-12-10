"""Every published channel row's key must agree with its own kickoff, and one bad row fails the build.

Owner 2026-12-08 (parent), in the same breath as the re-key rule: "for every row: match_key.split('|')[0:2] ==
[date, kickoff_utc HH:MM]. لو صف واحد اختلف، البناء يفشل."

Two rows were published under a key their own kickoff contradicted: زد × السويس بتروجيت carried
`kickoff_utc` 2026-12-14T18:00:00Z under the key `2026-12-14|15:00|...`, and كاظمة × النصر الكويتي carried
2026-12-13T16:35:00Z and `date` 2026-12-13 under the key `2026-12-14|16:35|...`. `centre_guard` counts that as
"kickoff disagrees with its key", and it was the only thing standing between the file and a reader that joins on
the key while a screen prints the row.

The check is read-only and runs on the file in the repo, which is the file the worker serves.
"""
import datetime
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, 'match_channels.json')
CAIRO = datetime.timedelta(hours=2)


def cairo_date(kickoff_utc):
    """The day the same instant falls on in Cairo, which is the day this lane prints on a row.

    The one row that needs it is `2026-12-02|23:00|ys:10077|ys:10089`: kickoff 23:00Z, `date` 2026-12-03, and
    match_center carries the same pair. A key is UTC; the `date` field is the Cairo day, and the two differ by one
    day on a late kickoff. Both files agree on that row, so the check allows the Cairo day and nothing wider.
    """
    try:
        stamp = datetime.datetime.strptime(kickoff_utc[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return ''
    return (stamp + CAIRO).date().isoformat()


def violations(rows):
    """[(match_key, what is wrong)] for every row whose stated kickoff contradicts the key it is filed under."""
    out = []
    for m in rows or []:
        ko = str(m.get('kickoff_utc') or '')
        if not ko:
            # No stated time is not a disagreement: the key says NA, or the row is postponed and its key is
            # `postponed|ys:H|ys:A`. Only a stated kickoff can contradict a key.
            continue
        parts = str(m.get('match_key') or '').split('|')
        if len(parts) != 4:
            out.append((m.get('match_key'), 'the key is not date|HH:MM|home|away'))
            continue
        if (parts[0], parts[1]) != (ko[:10], ko[11:16]):
            out.append((m.get('match_key'), 'the key says %s|%s and kickoff_utc says %s'
                        % (parts[0], parts[1], ko)))
            continue
        date = str(m.get('date') or '')
        if date and date not in (ko[:10], cairo_date(ko)):
            out.append((m.get('match_key'), 'date says %s, kickoff_utc says %s' % (date, ko)))
    return out


class ChannelsKeyMatchesKickoff(unittest.TestCase):
    def test_no_row_in_the_published_file_contradicts_its_own_key(self):
        with open(FILE, encoding='utf-8') as fh:
            doc = json.load(fh)
        rows = doc.get('matches') or []
        # Pipeline parent 2026-12-10: the floor was a magic 1000, written when this file held 1064 rows. The scope
        # filter for his 34 competitions then took the file to 699 in one build, and the guard went red over a
        # legitimate decision - a row count that measures a past file size, not the property under test. The floor
        # is the file this one serves: match_channels carries at least one row per centre fixture. A guard that
        # cannot go vacuous and cannot fail a scope decision.
        with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as fh:
            centre_rows = len(json.load(fh).get('matches') or [])
        self.assertGreater(centre_rows, 0, 'the centre itself is empty, so this floor proves nothing')
        self.assertGreaterEqual(len(rows), centre_rows,
                                'the file has %d rows for a centre of %d fixtures: the check would be reading a '
                                'partial file' % (len(rows), centre_rows))
        bad = violations(rows)
        self.assertEqual(bad, [], '%d row(s) contradict their own key: %s' % (len(bad), bad[:5]))

    def test_a_row_whose_kickoff_moved_off_its_key_is_caught(self):
        planted = [{'match_key': '2026-12-14|15:00|ys:585662|ys:103017', 'date': '2026-12-14',
                    'kickoff_utc': '2026-12-14T18:00:00Z'}]
        self.assertEqual(violations(planted), [('2026-12-14|15:00|ys:585662|ys:103017',
                                               'the key says 2026-12-14|15:00 and kickoff_utc says '
                                               '2026-12-14T18:00:00Z')])

    def test_a_row_whose_day_moved_off_its_key_is_caught(self):
        planted = [{'match_key': '2026-12-14|16:35|ys:101718|ys:101710', 'date': '2026-12-13',
                    'kickoff_utc': '2026-12-14T16:35:00Z'}]
        self.assertEqual(violations(planted), [('2026-12-14|16:35|ys:101718|ys:101710',
                                               'date says 2026-12-13, kickoff_utc says 2026-12-14T16:35:00Z')])

    def test_a_row_with_no_time_and_a_postponed_key_are_not_disagreements(self):
        self.assertEqual(violations([{'match_key': '2026-12-14|NA|ys:1|ys:2', 'kickoff_utc': None},
                                     {'match_key': 'postponed|ys:7866|ys:207873', 'kickoff_utc': None,
                                      'date': '2026-12-08'}]), [])

    def test_a_late_kickoff_may_carry_its_cairo_day(self):
        # the row both files carry: 23:00Z on 2 December is 01:00 on 3 December in Cairo
        self.assertEqual(violations([{'match_key': '2026-12-02|23:00|ys:10077|ys:10089',
                                      'date': '2026-12-03',
                                      'kickoff_utc': '2026-12-02T23:00:00Z'}]), [])


if __name__ == '__main__':
    unittest.main()
