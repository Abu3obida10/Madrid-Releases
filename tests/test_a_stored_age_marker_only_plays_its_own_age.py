"""A team whose stored name carries an age marker never plays outside that age group.

Owner 2026-12-14 (parent): nine decisions in `data/team_names.json` store the age marker in the name itself -
`إيطاليا تحت 17`, `اليابان تحت 17` - because 365scores prints the marker and the centre printed the bare name
(method: source). That is safe only while the id is the youth side and only plays youth fixtures: measured that
day, all nine ids appear in `كأس العالم تحت 17 سنة` and in nothing else.

The display layer derives the marker from the fixture's competition and leaves a name that already carries it alone,
so the two rules agree today. What nothing watched is the day one of those ids turns up in a senior competition: the
stored name would then print `تحت 17` on a fixture that is not under 17, and no guard in the repo would say a word.
This is that guard, and it is cheap: it reads the two files the repo already publishes.

The decision on 2026-12-14 was to leave the nine decisions as they are and keep this trip-wire instead of moving the
marker out of the name. If it fires, the answer is the recorded rule: the marker belongs to the fixture's
competition, so the name goes back to the bare form and the display layer draws the marker.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import team_display_names as D  # noqa: E402


def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return json.load(f)


class AStoredAgeMarkerOnlyPlaysItsOwnAge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.decided = {str(r['id']): r for r in (load('data/team_names.json').get('teams') or [])}
        cls.marked = {tid: D.age_marker(r.get('name')) for tid, r in cls.decided.items() if D.age_marker(r.get('name'))}
        cls.rows = load('match_center.json').get('matches') or []

    def test_the_stored_marker_is_still_on_the_names_it_was_recorded_on(self):
        # a zero here would make the rest of this file check nothing, and it would also mean the names changed shape
        # without anyone deciding that - the nine are named so the message says which ones moved
        self.assertEqual(len(self.marked), 9,
                         'the number of decided names carrying an age marker moved: %s' % sorted(self.marked))

    def test_no_marked_team_plays_a_fixture_without_its_age_group(self):
        off = []
        for m in self.rows:
            for side in ('home', 'away'):
                tid = str(m.get(side + '_team_id') or '')
                marker = self.marked.get(tid)
                if not marker:
                    continue
                comp = str(m.get('competition_ar') or '')
                if D.age_marker(comp) != marker:
                    off.append((m.get('match_key'), self.decided[tid]['name'], comp or '(no competition)'))
        self.assertEqual(off[:5], [],
                         '%d row(s) put a team whose name carries %s in a competition that does not: %s'
                         % (len(off), 'an age group', off[:5]))


if __name__ == '__main__':
    unittest.main()
