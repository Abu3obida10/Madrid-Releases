"""A block that carries both zone names is still judged, and the kind says what the page actually printed.

Pipeline parent 2026-12-11, on the four blocks that carry `clock_zone` and `source_display_zone` together:

  "تحجب بس لو `clock_zone` موجود من غير `source_display_zone`. البلوك شايل الاسمين ... فالداتا بتعمل اللي طلبه
   منها القانون، والقانون هو اللي غلط." and "لما البوابة تبقى بتقبل الاسمين، لازم العدّاد `name_duplicated` يفضل
   في التقرير، والحارس يفضل بيطبع الأربعة بالاسم في كل بناء."

And on the kind: "كلمة جديدة اسمها `page_zone`. مش `reader_locale`. البلوك نفسه بيقول page_said: the page prints the
kickoff in GMT - اللي طبع UTC هي الصفحة، مش لوكال القاري."

What is pinned here: the gate stops blocking a block that keeps both names, keeps counting it by name, and still asks
whether its clock converts - the `continue` that used to sit there meant the one shape the owner said to keep was the
one shape the conversion check never saw. `page_zone` is read off `page_said`, never guessed.
"""
import inspect
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'scripts'), os.path.join(ROOT, 'scripts', 'feed_gate')):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_match_center as B       # noqa: E402
import channel_merge                 # noqa: E402
import kickoff_policy                # noqa: E402
import match_identity                # noqa: E402
import migrate_clock_zone_name as M  # noqa: E402

try:
    from feed_gate import validate_feeds as V
except ImportError:                  # the gate is importable flat too
    import validate_feeds as V       # noqa: E402

KEY = '2026-12-13|19:00|ys:9826|ys:10260'


def both_names(value='2026-12-13T19:00:00Z', raw='19:00', zone='UTC', page_said='the page prints the kickoff in GMT'):
    """The shape the four blocks on the served centre carry: the old name and the new one, same value."""
    return {'kind': 'own_read', 'url': 'https://www.ysscores.com/ar/match/5795558/x',
            'read_at_utc': '2026-12-10T22:49:36Z', 'value_utc': value, 'raw_clock': raw,
            'clock_zone': zone, 'source_display_zone': zone, 'page_said': page_said,
            'name_duplicated': {'new': zone, 'old': zone}}


def row(sources):
    return {'match_key': KEY, 'kickoff_utc': '2026-12-13T19:00:00Z', 'kickoff_sources': sources}


def run_gate(rows):
    res = {'status': 'ok', 'records': 0, 'complete': 0, 'partial': 0, 'empty': 0,
           'fields': {}, 'metrics': {}, 'errors': [], 'warnings': []}
    V.check_clock_zone(res, rows, {})
    return res


def codes(res):
    return {e['check']: e for e in res['errors']}


class BothNamesIsCountedAndStillJudged(unittest.TestCase):
    def test_a_block_with_both_names_is_counted_by_name(self):
        res = run_gate([(KEY, row([both_names()]))])
        self.assertIn('clock_zone_name_duplicated', codes(res))
        self.assertEqual(codes(res)['clock_zone_name_duplicated']['count'], 1)

    def test_a_block_with_both_names_does_not_block_on_the_old_name(self):
        res = run_gate([(KEY, row([both_names()]))])
        self.assertNotIn('clock_zone_name_still_written', codes(res))

    def test_the_old_name_alone_still_blocks(self):
        alone = both_names()
        alone.pop('source_display_zone')
        res = run_gate([(KEY, row([alone]))])
        self.assertIn('clock_zone_name_still_written', codes(res))

    def test_a_block_with_both_names_is_still_asked_whether_its_clock_converts(self):
        """The shape the owner said to keep was the shape the conversion check never saw."""
        wrong = both_names(value='2026-12-13T17:00:00Z')     # 19:00 printed in UTC is 19:00Z, not 17:00Z
        res = run_gate([(KEY, row([wrong]))])
        self.assertIn('clock_zone_conversion_off', codes(res))
        self.assertEqual(codes(res)['clock_zone_conversion_off']['count'], 1)

    def test_a_block_with_both_names_that_converts_is_quiet(self):
        res = run_gate([(KEY, row([both_names()]))])
        self.assertNotIn('clock_zone_conversion_off', codes(res))


class TheKindSaysWhereTheZoneCameFrom(unittest.TestCase):
    def test_the_page_printing_the_zone_makes_it_page_zone(self):
        self.assertEqual(kickoff_policy.zone_kind_from_page_said('the page prints the kickoff in GMT'),
                         kickoff_policy.ZONE_KIND_PAGE)
        self.assertEqual(kickoff_policy.zone_kind_from_page_said('the page states the start in +00:00'),
                         kickoff_policy.ZONE_KIND_PAGE)

    def test_a_silent_page_gets_no_kind(self):
        self.assertEqual(kickoff_policy.zone_kind_from_page_said(''), '')
        self.assertEqual(kickoff_policy.zone_kind_from_page_said(None), '')

    def test_page_zone_is_in_the_vocabulary(self):
        self.assertIn('page_zone', kickoff_policy.ZONE_KINDS)
        self.assertIn('reader_locale', kickoff_policy.ZONE_KINDS)

    def test_the_migration_reads_the_kind_off_page_said_not_a_default(self):
        block = {'clock_zone': 'UTC', 'page_said': 'the page prints the kickoff in GMT'}
        self.assertEqual(M._kind_for(block), 'page_zone')

    def test_the_migration_keeps_reader_locale_when_the_page_said_nothing(self):
        self.assertEqual(M._kind_for({'clock_zone': 'America/Los_Angeles'}), 'reader_locale')

    def test_the_migration_fills_the_kind_on_a_block_that_keeps_both_names(self):
        block = {'clock_zone': 'UTC', 'source_display_zone': 'UTC', 'page_said': 'the page prints the kickoff in GMT'}
        report = {'renamed': 0, 'already': 0, 'both': 0, 'conflict_recorded': 0}
        M.migrate({'matches': [{'match_key': KEY, 'kickoff_sources': [block]}]}, report)
        self.assertEqual(block.get('source_display_zone_kind'), 'page_zone')


class TheBuilderStampsTheKindFromThePage(unittest.TestCase):
    """The migration's walker never reached the four blocks inside `kickoff_sources`; the builder writes the file,
    so the builder is where the kind has to land."""

    def test_a_reader_locale_block_whose_page_printed_gmt_becomes_page_zone(self):
        block = {'source_display_zone': 'UTC', 'source_display_zone_kind': 'reader_locale',
                 'page_said': 'the page prints the kickoff in GMT'}
        self.assertEqual(kickoff_policy.stamp_zone_kind([block]), 1)
        self.assertEqual(block['source_display_zone_kind'], 'page_zone')

    def test_a_block_with_no_kind_gets_one(self):
        block = {'source_display_zone': 'UTC', 'page_said': 'the page states the start in +00:00'}
        self.assertEqual(kickoff_policy.stamp_zone_kind([block]), 1)
        self.assertEqual(block['source_display_zone_kind'], 'page_zone')

    def test_a_block_whose_page_said_nothing_is_left_alone(self):
        block = {'source_display_zone': 'America/Los_Angeles', 'source_display_zone_kind': 'reader_locale'}
        self.assertEqual(kickoff_policy.stamp_zone_kind([block]), 0)
        self.assertEqual(block['source_display_zone_kind'], 'reader_locale')

    def test_a_kind_that_is_not_reader_locale_is_not_overwritten(self):
        block = {'source_display_zone': 'Asia/Riyadh', 'source_display_zone_kind': 'venue',
                 'page_said': 'the page prints the kickoff in GMT'}
        self.assertEqual(kickoff_policy.stamp_zone_kind([block]), 0)
        self.assertEqual(block['source_display_zone_kind'], 'venue')

    def test_the_centre_builder_runs_it(self):
        self.assertIn('kickoff_policy.stamp_zone_kind', inspect.getsource(B))


class TheChannelsRowsRunTheSameRule(unittest.TestCase):
    def test_the_merge_calls_the_owner(self):
        src = inspect.getsource(channel_merge)
        self.assertIn('drop_keys_a_row_calls_dead(file_rows)', src)

    def test_the_owner_clears_the_three_shapes(self):
        rows = [{'match_key': KEY, 'rekeyed_from': KEY,
                 'rejected_legacy_keys': [{'key': KEY, 'why': 'says the live key is dead'}],
                 'legacy_keys': [KEY]}]
        self.assertEqual(match_identity.drop_keys_a_row_calls_dead(rows), 1)
        self.assertNotIn('rejected_legacy_keys', rows[0])
        self.assertNotIn('legacy_keys', rows[0])
        self.assertNotIn('rekeyed_from', rows[0])

    def test_a_row_naming_another_key_is_left_alone(self):
        other = '2026-12-13|17:00|ys:9826|ys:10260'
        rows = [{'match_key': KEY, 'rekeyed_from': other,
                 'rejected_legacy_keys': [{'key': other, 'why': 'the old time'}]}]
        self.assertEqual(match_identity.drop_keys_a_row_calls_dead(rows), 0)
        self.assertEqual(rows[0]['rejected_legacy_keys'][0]['key'], other)


class ADeclaredRefusalSurvivesTheBuild(unittest.TestCase):
    """`split_legacy_keys` rebuilds the list from `legacy_keys`, so a refusal whose key left the row was lost."""

    def test_a_declared_refusal_the_recompute_cannot_produce_stays(self):
        old = '2026-12-13|17:00|ys:9826|ys:10260'
        rows = [{'match_key': KEY, 'date': '2026-12-13',
                 'rejected_legacy_keys': [{'key': old, 'why': 'the kickoff before the correction'}]}]
        B.split_legacy_keys(rows)
        self.assertEqual([e['key'] for e in rows[0]['rejected_legacy_keys']], [old])

    def test_a_refusal_naming_the_rows_own_key_is_dropped(self):
        rows = [{'match_key': KEY, 'date': '2026-12-13',
                 'rejected_legacy_keys': [{'key': KEY, 'why': 'says the live key is dead'}]}]
        B.split_legacy_keys(rows)
        self.assertNotIn('rejected_legacy_keys', rows[0])

    def test_a_row_with_no_legacy_keys_still_drops_the_refusal_of_its_own_key(self):
        rows = [{'match_key': KEY, 'date': '2026-12-13', 'legacy_keys': [],
                 'rejected_legacy_keys': [{'key': KEY, 'why': 'says the live key is dead'}]}]
        B.split_legacy_keys(rows)
        self.assertNotIn('rejected_legacy_keys', rows[0])

class ARecordThatDisagreesWithThePublishedKickoffSaysSo(unittest.TestCase):
    """`value_rule: clock` says where the value came from, not that it disagrees with the row."""

    def _row(self):
        return {'match_key': '2026-12-10|13:00|ys:6585|ys:1068865', 'kickoff_utc': '2026-12-10T13:00:00Z',
                'kickoff_source': 'https://www.bbc.com/sport/football/live/c9zr52p866nmt',
                'kickoff_sources': [{'kind': 'restore', 'url': 'https://www.ysscores.com/ar/match_date_to',
                                     'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': '2026-12-10T04:00:00Z',
                                     'raw_clock': '05:30 ص', 'source_display_zone': 'America/Los_Angeles'}]}

    def test_the_record_says_the_value_contradicts_the_published_kickoff(self):
        import repair_kickoff_records as R
        doc = {'matches': [self._row()]}
        R.repair_record_values(doc)
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['value_utc'], '2026-12-10T13:30:00Z')
        self.assertTrue(src['contradicts_published_kickoff'])
        self.assertEqual(src['contradicts_published_kickoff_utc'], '2026-12-10T13:00:00Z')
        self.assertEqual(src['contradicts_published_kickoff_source'],
                         'https://www.bbc.com/sport/football/live/c9zr52p866nmt')

    def test_a_record_that_agrees_is_not_marked(self):
        import repair_kickoff_records as R
        rec = self._row()
        rec['kickoff_utc'] = '2026-12-10T13:30:00Z'      # the conversion is what the row publishes
        doc = {'matches': [rec]}
        R.repair_record_values(doc)
        self.assertNotIn('contradicts_published_kickoff', doc['matches'][0]['kickoff_sources'][0])


class ARecordWithNoZoneSaysWhyItWasNotConverted(unittest.TestCase):
    """Pipeline parent 2026-12-11: a row with no source_display_zone is absent with a reason, not an invented
    conversion."""

    def test_a_scoped_record_with_no_zone_is_not_converted_and_says_why(self):
        # The key here was one of the four the publisher named, which turned out not to be conversion records at all
        # (see ABlockNineHoursBehindItsRow below). The rule under test is the conversion path's, so it is pinned on a
        # row that path still owns.
        import repair_kickoff_records as R
        key = '2026-12-10|13:00|ys:6585|ys:1068865'
        rec = {'kind': 'restore', 'url': 'https://www.ysscores.com/ar/match_date_to',
               'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': '2026-12-10T04:00:00Z', 'raw_clock': '05:30 \u0635'}
        doc = {'matches': [{'match_key': key, 'kickoff_utc': '2026-12-10T13:00:00Z', 'kickoff_sources': [rec]}]}
        out = R.repair_record_values(doc)
        self.assertEqual(rec['value_utc'], '2026-12-10T04:00:00Z')
        self.assertIn('zone_absent_reason', rec)
        self.assertEqual(len([x for x in out if x.get('absent')]), 1)


class ABlockNineHoursBehindItsRowTakesTheCentresValue(unittest.TestCase):
    """Pipeline parent 2026-12-11, correcting the diagnosis of the four rows: "الصف بينشر الصح؛ اللي غلط هو بلوك
    المصدر ... فالباتش يحدّث بلوك المصدر من قيمة المركز، مش يحوّل تاني. لو حوّل على البلوك الغلط هتبقى النتيجة
    21:30Z." The block's own clock and zone are not arithmetic the repair runs: the centre already publishes the
    time, and the block takes it."""

    KEY = '2026-12-12|12:30|ys:8411|ys:8549'

    def _doc(self, value='2026-12-12T03:30:00Z', zone='America/Los_Angeles', row_kickoff='2026-12-12T12:30:00Z'):
        rec = {'kind': 'restore', 'url': 'https://www.ysscores.com/ar/match_date_to',
               'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': value, 'raw_clock': '04:30 \u0635',
               'source_display_zone': zone}
        return {'matches': [{'match_key': self.KEY, 'kickoff_utc': row_kickoff, 'kickoff_sources': [rec]}]}

    def _centre(self, kickoff='2026-12-12T12:30:00Z'):
        return {'matches': [{'match_key': self.KEY, 'kickoff_utc': kickoff}]}

    def test_the_block_takes_the_centres_value_not_a_conversion_of_its_own_fields(self):
        import repair_kickoff_records as R
        doc = self._doc(zone='Asia/Riyadh')      # a conversion here would say 01:30Z, and the wrong one said 21:30Z
        out = R.repair_record_values(doc, self._centre())
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['value_utc'], '2026-12-12T12:30:00Z')
        self.assertEqual(src['value_utc_was'], '2026-12-12T03:30:00Z')
        self.assertEqual(src['value_rule'], R.PUBLISHED)
        self.assertEqual(src['value_from'], 'match_center.json kickoff_utc for this key')
        self.assertNotIn('zone_field_read', src)
        self.assertEqual([v['now'] for v in out if not v.get('absent')], ['2026-12-12T12:30:00Z'])

    def test_the_rows_published_kickoff_is_not_moved(self):
        import repair_kickoff_records as R
        doc = self._doc()
        R.repair_record_values(doc, self._centre())
        self.assertEqual(doc['matches'][0]['kickoff_utc'], '2026-12-12T12:30:00Z')

    def test_a_block_that_already_agrees_is_left_alone(self):
        import repair_kickoff_records as R
        doc = self._doc(value='2026-12-12T12:30:00Z')
        self.assertEqual(R.repair_record_values(doc, self._centre()), [])
        self.assertNotIn('value_rule', doc['matches'][0]['kickoff_sources'][0])

    def test_a_fixture_the_centre_does_not_publish_is_absent_with_its_reason(self):
        import repair_kickoff_records as R
        doc = self._doc()
        out = R.repair_record_values(doc, {'matches': []})
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['value_utc'], '2026-12-12T03:30:00Z')
        self.assertIn('zone_absent_reason', src)
        self.assertEqual(len([v for v in out if v.get('absent')]), 1)

    def test_no_zone_named_is_no_obstacle_when_the_value_comes_from_the_centre(self):
        import repair_kickoff_records as R
        doc = self._doc()
        doc['matches'][0]['kickoff_sources'][0].pop('source_display_zone')
        R.repair_record_values(doc, self._centre())
        self.assertEqual(doc['matches'][0]['kickoff_sources'][0]['value_utc'], '2026-12-12T12:30:00Z')

    def test_a_centre_that_disagrees_with_the_row_is_named(self):
        import repair_kickoff_records as R
        doc = self._doc(row_kickoff='2026-12-12T13:00:00Z')
        R.repair_record_values(doc, self._centre())
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['value_utc'], '2026-12-12T12:30:00Z')
        self.assertEqual(src['centre_disagrees_with_row_kickoff'], '2026-12-12T13:00:00Z')

    def test_the_four_rows_the_gate_counted_are_scoped(self):
        import repair_kickoff_records as R
        for key in ('2026-12-12|12:30|ys:8411|ys:8549', '2026-12-12|12:30|ys:10172|ys:9817',
                    '2026-12-12|12:30|ys:10194|ys:8659', '2026-12-12|15:00|ys:8344|ys:8466'):
            self.assertIn(key, R.SCOPED)
