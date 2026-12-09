"""A competition is an id, not a label.

Owner 2026-12-09: «دوري الدرجة الأولى» exists in Egypt, Saudi Arabia, Morocco and every other league, so a rule
that matched the label text would put the Egyptian second division on an English Championship fixture. The
canonical map carries an id per competition and the spellings it has seen; agreement is decided by that id.

The same map also holds one bucket - `name:المباريات الودية للأندية`, no `competition_id` - whose spellings include
the Polish, Turkish, Sudanese, Iraqi, Croatian, Moroccan and Algerian first divisions beside «مباراة ودية». A bucket
is not a competition: inside it only the same spelling agrees, and it says so, because otherwise a league fixture
agrees with a friendly.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fixture_match as F  # noqa: E402

INDEX = F.competition_index()
EN_CHAMPIONSHIP = 'الدوري الإنجليزي | الدرجة الأولى'
CHAMPIONSHIP_365 = 'تشامبيونشيب'
IRAQI = 'الدوري العراقي الدرجة الأولى'
FRIENDLY = 'مباراة ودية'


class TwoLabelsOfOneCompetitionAgree(unittest.TestCase):
    def test_by_the_id_the_registry_gives_them(self):
        ok, reason, note = F.competitions_agree(EN_CHAMPIONSHIP, CHAMPIONSHIP_365, INDEX)
        self.assertTrue(ok, reason)
        self.assertEqual(note, 'label_resolved')

    def test_the_same_label_is_agreement_without_a_resolution(self):
        self.assertEqual(F.competitions_agree('الدوري المصري', 'الدوري المصري', INDEX), (True, None, 'id'))

    def test_two_competitions_never_agree(self):
        ok, reason, note = F.competitions_agree('الدوري المصري', EN_CHAMPIONSHIP, INDEX)
        self.assertFalse(ok)
        self.assertIsNone(note)
        self.assertTrue(reason)


class ABucketIsNotACompetition(unittest.TestCase):
    def test_a_bucket_label_names_no_competition(self):
        cid, reason = F.competition_of(IRAQI, INDEX)
        self.assertIsNone(cid)
        self.assertIn('no competition', reason)

    def test_the_same_spelling_inside_a_bucket_agrees_and_says_it_is_by_spelling(self):
        self.assertEqual(F.competitions_agree(FRIENDLY, FRIENDLY, INDEX), (True, None, 'spelling'))

    def test_two_spellings_inside_one_bucket_do_not_agree(self):
        """Both sit in the friendlies bucket with no id: that is not an identity, and the league row is not a friendly."""
        ok, reason, note = F.competitions_agree(IRAQI, FRIENDLY, INDEX)
        self.assertFalse(ok)
        self.assertIsNone(note)

    def test_a_bucket_label_never_yields_a_resolution(self):
        for ours, theirs in ((IRAQI, FRIENDLY), (FRIENDLY, IRAQI), (IRAQI, IRAQI)):
            ok, _reason, note = F.competitions_agree(ours, theirs, INDEX)
            self.assertNotEqual(note, 'label_resolved', '%r vs %r claimed an identity' % (ours, theirs))


class AnUnknownLabelIsMissingCoverageNotADisagreement(unittest.TestCase):
    """Owner 2026-12-09: on 2026-12-05 all 24 competition refusals were one side unknown - the source appends the
    stage to the label («دوري أبطال أفريقيا - المجموعات») and the registry keys the competition without it - and
    refusing them cost 18 fixtures that were on the screen. A refusal is for two KNOWN competitions that differ."""

    def test_one_known_side_and_one_unknown_resolves_and_says_it_is_unverified(self):
        ok, reason, note = F.competitions_agree('مسابقة مش موجودة', 'الدوري المصري', INDEX)
        self.assertTrue(ok)
        self.assertEqual(note, 'unverified')
        self.assertIn('مسابقة مش موجودة', reason)

    def test_a_stage_suffix_is_not_part_of_the_competition(self):
        plain = F.competition_of('دوري أبطال أفريقيا', INDEX)[0]
        staged = F.competition_of('دوري أبطال أفريقيا - المجموعات', INDEX)[0]
        self.assertTrue(plain)
        self.assertEqual(staged, plain)

    def test_a_qualifier_is_not_a_stage_of_the_competition(self):
        """«- التصفيات» is a different competition from the group stage, so the qualifier word is never stripped."""
        plain = F.competition_of('دوري أبطال أفريقيا', INDEX)[0]
        self.assertTrue(plain)
        self.assertIsNone(F.competition_of('دوري أبطال أفريقيا - التصفيات', INDEX)[0])

    def test_two_unknown_labels_resolve_and_are_counted_as_unverified(self):
        """Owner 2026-12-09: absence of a competition name in the registry is not evidence against the fixture.
        Two labels nobody knows resolve the row and mark it `competition_unverified`, so the count says the registry
        is incomplete instead of the match disappearing."""
        ok, reason, note = F.competitions_agree('مسابقة مش موجودة', 'مسابقة تانية خالص', INDEX)
        self.assertTrue(ok)
        self.assertEqual(note, 'unverified')
        self.assertIn('carries no competition', reason)

    def test_one_side_with_no_label_is_refused(self):
        self.assertEqual(F.competitions_agree('', 'الدوري المصري', INDEX), (False, 'one side names no competition', None))


if __name__ == '__main__':
    unittest.main()
