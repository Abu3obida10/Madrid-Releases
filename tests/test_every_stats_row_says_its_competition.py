"""Every stats row says which competition it belongs to, and where that label came from.

Owner 2026-12-10 (recorded on the competition-label todo): `match_stats.json` carried no competition label on any
row, so a youth fixture read on screen as a bare team name with nothing around it. The shape was measured before
the patch and again after it:

    match_stats.json     444 rows, 27 U17, no competition field on any row      (2026-12-10)
    match_stats.json     424 rows, all labelled from the centre                (2026-12-14)

One decider: the label is read from `match_center.json` by match_key, because the centre is the only place that
canonicalises competition names and two deciders would eventually put two names on one match. The row records which
file it read and when that file was generated, so a label is a fact with a source rather than a string that appeared.
"""
import json
import os
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')


def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return json.load(f)


class EveryStatsRowSaysItsCompetition(unittest.TestCase):
    def setUp(self):
        self.stats = (load('match_stats.json').get('matches') or [])
        self.centre = {m.get('match_key'): m for m in (load('match_center.json').get('matches') or [])}

    def test_no_row_is_silently_null(self):
        self.assertTrue(self.stats, 'match_stats.json holds no rows, so this test would check nothing')
        blank = [r.get('match_key') for r in self.stats if not str(r.get('competition_ar') or '').strip()]
        self.assertEqual(blank[:5], [], '%d stats row(s) carry no competition label' % len(blank))

    def test_every_label_names_the_file_it_was_read_from_and_when(self):
        for r in self.stats:
            self.assertEqual(r.get('competition_source'), 'match_center',
                             '%s does not say where its label came from' % r.get('match_key'))
            self.assertTrue(str(r.get('competition_source_updated_at') or '').strip(),
                            '%s carries a label with no read time' % r.get('match_key'))

    def test_the_label_is_the_one_the_centre_decided(self):
        off = []
        for r in self.stats:
            want = (self.centre.get(r.get('match_key')) or {}).get('competition_ar')
            if want and r.get('competition_ar') != want:
                off.append((r.get('match_key'), want, r.get('competition_ar')))
        self.assertEqual(off[:5], [], '%d row(s) print a competition the centre does not' % len(off))

    def test_a_youth_fixture_keeps_its_age_group_in_the_label(self):
        # the fixture's own competition is where the age group lives; the team's stored name must not be the only
        # place it survives, or the card loses it the moment the name is printed on its own
        youth = [r for r in self.stats if 'تحت 17' in str(r.get('competition_ar') or '')]
        self.assertTrue(youth, 'no youth fixture is labelled, so the label is not doing the job it was added for')


if __name__ == '__main__':
    unittest.main()
