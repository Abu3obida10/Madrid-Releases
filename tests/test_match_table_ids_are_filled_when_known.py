"""No published standings row may go out without an id the repo already knows for that club.

The failure this guards against is the one that costs the whole card: a row joins the club's block, its profile,
its rank and its top scorer by ys_team_id, and a row that arrives without one falls back to the name - which is
how two clubs with one name end up sharing a page (parent 2026-12-10: "الربط بالـid مش بالاسم").

So the rule, not the count: a row may be empty only when the repo binds that name to no id, or to more than one.
The test reads the same catalogues the builder fills from, so it fails the moment a row is built for a club whose
id the repo already holds - whatever today's total happens to be.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_table  # noqa: E402
import club_name_key as cnk  # noqa: E402
import team_id_fill  # noqa: E402


def _rows():
    with open(os.path.join(ROOT, 'match_table.json'), encoding='utf-8') as f:
        doc = json.load(f)
    for t in doc.get('tables') or []:
        for r in t.get('rows') or []:
            yield t.get('league_name_ar') or t.get('league_name_latin'), r


def _a_declared_withdrawal(row):
    """True when the row lost its id to the enforcement rule and the record says which row kept it."""
    d = row.get('ys_team_id_dropped') or {}
    return bool(d.get('id_was') and d.get('claimants') and d.get('rule') and 'kept_by' in d)


class MatchTableIdsAreFilledWhenKnown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fill, cls.ambiguous = team_id_fill.load_fill_map(ROOT)

    def test_a_row_whose_club_the_repo_binds_to_one_id_carries_that_id(self):
        """Owner 2026-12-13 (parent 04:26): the invariant is not "a row whose name is bound must carry the id".

        `enforce_one_cid_per_ys_id` breaks that on purpose when a stronger claimant holds the same ys id, and the row it
        emptied says so on itself. So the rule is: a row whose name the repo binds carries `ys_team_id`, **or** carries
        `ys_team_id_dropped` with the id it lost, who kept it, who claimed it and the rule that decided. A row with
        neither is the defect - the join falls back to the name, and two clubs with one name end up sharing a page.
        """
        empty = []
        for league, r in _rows():
            name = r.get('name_ar')
            if r.get('ys_team_id') or not name:
                continue
            if _a_declared_withdrawal(r):
                continue
            hit = team_id_fill.lookup(self.fill, name)
            if hit:
                empty.append('%s: %s -> %s (bound by %s)'
                             % (league, name, hit['team_id'], ', '.join(hit['bound_by'])))
        self.assertFalse(empty, '%d row(s) could carry an id the repo already holds and do not, and do not say who '
                                'kept it either:\n  %s' % (len(empty), '\n  '.join(empty[:25])))

    def test_a_row_that_lost_its_id_says_which_row_kept_it(self):
        """A withdrawal is a decision only if the record is complete: the id, the claimants, who kept it, and why.

        A half-written record reads as an absence with a reason when it is an absence with a form - the same way a
        provenance object naming a lane read as a source for a whole night.
        """
        incomplete = []
        for league, r in _rows():
            d = r.get('ys_team_id_dropped')
            if not d:
                continue
            missing = [k for k in ('id_was', 'kept_by', 'claimants', 'rule') if k not in d]
            if missing or not d.get('id_was') or not d.get('claimants') or not d.get('rule'):
                incomplete.append('%s: %s is missing %s' % (league, r.get('name_ar'), ', '.join(missing) or 'a value'))
        self.assertFalse(incomplete, 'row(s) record a lost id without saying what was decided:\n  %s'
                         % '\n  '.join(incomplete[:25]))

    def test_a_row_never_contradicts_the_id_the_repo_binds_its_name_to(self):
        bad = []
        for league, r in _rows():
            name = r.get('name_ar')
            if not r.get('ys_team_id') or not name:
                continue
            hit = team_id_fill.lookup(self.fill, name)
            if hit and str(hit['team_id']) != str(r['ys_team_id']):
                bad.append('%s: %s carries %s, the repo binds it to %s'
                           % (league, name, r['ys_team_id'], hit['team_id']))
        self.assertFalse(bad, 'row(s) carry an id their own name is bound to a different id for:\n  %s'
                         % '\n  '.join(bad[:25]))

    def test_a_name_two_ids_claim_is_not_filled_by_guessing(self):
        # The ambiguous names are the reason the fill exists rather than a name lookup. If one of them ever
        # appears in the fill map, the rule has been broken somewhere upstream.
        for name in self.ambiguous:
            self.assertNotIn(name, self.fill,
                             '%r is claimed by %d ids and must not be filled' % (name, len(self.ambiguous[name])))

    def test_the_builder_keeps_the_step(self):
        # A rule enforced only by the file today is a rule the next build undoes. The fill has to be a step of
        # the builder that writes the file, not a script someone remembered to run.
        import build_match_table
        self.assertTrue(callable(getattr(build_match_table, 'fill_ids', None)),
                        'build_match_table must expose fill_ids()')
        with open(os.path.join(ROOT, 'scripts', 'build_match_table.py'), encoding='utf-8') as fh:
            src = fh.read()
        main_body = src.split('def main(', 1)[1]
        self.assertIn('fill_ids(doc)', main_body,
                      'the build must fill ys_team_id before it writes match_table.json')


if __name__ == '__main__':
    unittest.main()


class AWriteIsNotABuild(unittest.TestCase):
    """Parent 2026-12-10: a field named for freshness that measures the write always looks healthy.

    The fill step rewrites the file without building it from a source. If that write moves the build time, a lane
    that has stopped building looks fresh - which is what happened today: a fill at 11:49Z set updated_at and the
    freshness gate read it as a build, hiding a lane whose last real build was 09:30Z.
    """

    def test_a_write_dates_the_write_and_leaves_the_build_alone(self):
        doc = {'built_at': '2026-12-10T09:30:45Z', 'updated_at': '2026-12-10T09:30:45Z'}
        build_match_table.mark_written(doc)
        self.assertEqual(doc['built_at'], '2026-12-10T09:30:45Z', 'a fill is not a build')
        self.assertNotEqual(doc['written_at'], '2026-12-10T09:30:45Z', 'the write is dated')

    def test_a_build_dates_both(self):
        doc = {}
        build_match_table.mark_written(doc, built=True)
        self.assertEqual(doc['built_at'], doc['written_at'])
        self.assertTrue(doc['built_at'].endswith('Z'))

    def test_the_gate_reads_the_build_not_the_write(self):
        wf = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               '.github', 'workflows', 'refresh-match-table.yml'), encoding='utf-8').read()
        gate = [ln for ln in wf.splitlines() if 'match_table.json' in ln and 'built=' in ln]
        self.assertTrue(gate, 'the gate reads the file it gates')
        self.assertIn('built_at', gate[0], 'and it reads the build time, not the write time')
        self.assertLess(gate[0].index('built_at'), gate[0].index('updated_at'),
                        'built_at is preferred; the older names are only fallbacks for files written before it')
