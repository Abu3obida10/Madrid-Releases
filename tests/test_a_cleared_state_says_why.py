"""A field that is cleared says why it was cleared.

Measured 2026-12-11 on the chain up to 0099: `scripts/` carries 90 sites of `x['field'] = None`. 44 of them write a
companion record field in the same function (`*_previous`, `*_dropped`, `*_absent`, `*_source_time`, `*_lead`,
`*_conflict`, `*_note`); the other 46 were audited one by one. 13 build a fresh dict, so nothing is cleared. 32 of the
remaining 33 record the removed value in another field of the same row, and one did not:
`build_match_center.back_commentator_state` cleared `commentator_state` and wrote nothing beside it, so a reader
could not tell "no state" from "the state was taken away".

0100 fixes that one and keeps the two that clear a value a card prints (`commentator_state`, and the kickoff a
postponed row loses). This test is the part that lasts: a new clear that neither records the value nor appears in
ALLOWED with a reason fails here, in whichever file it is written, before it reaches a served row.
"""
import ast
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import build_match_center as B

# a key that records what was removed, or why the field is empty.
# 2026-12-17 (parent): the audit of the 29 clears still unexplained found every one of them recording the removal
# under a word this pattern did not carry - `*_withheld`, `*_unattributed`, `cleared`, `*_refused`, `reason`,
# `*_restated`, `why_served_nothing`. Those are the same record as `*_previous` and `*_absent`: they name what
# happened to the value. Widening the pattern is what the audit means, rather than 27 lines of ALLOWED that would
# excuse each site by name and teach a new one nothing.
RECORD = re.compile(r'(previous|_dropped|_absent|source_time|_was|_kept|_replaced|_conflict|_lead|_note|'
                    r'_withheld|_unattributed|cleared|_refused|reason|_restated|_served_nothing|why_)')

ALLOWED = {
    ('apply_kickoff_contract.py', 'apply_contract', 'kickoff_utc'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_competition_tables.py', 'apply_name_map', 'player_ar'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_competition_tables.py', 'clear_publish_claims', 'published_from'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_competition_tables.py', 'mark_table_in_source', 'table_in_source'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_expected_lineups.py', 'attach_lines', 'line'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_expected_lineups.py', 'attach_lines', 'line_source'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_center.py', 'annotate_score_read', 'score_read_before_end'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_center.py', 'annotate_score_read', 'score_read_minutes'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_center.py', 'annotate_score_source_state', 'score_source_state'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_center.py', 'apply_score_backfill', 'minute'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_center.py', 'apply_score_backfill', 'scorers'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_center.py', 'apply_score_backfill', 'ticks_agree'): 'the dict is built in this pass, so nothing is cleared',
    ('build_match_center.py', 'mark_absent_goals', 'scorers'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_center.py', 'normalise_statuses', 'kickoff_source_agreement'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_details.py', 'main', 'bytes'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_details.py', 'main', 'bytes'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_details.py', 'main', 'bytes'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_details_feed.py', 'fill_from_365', 'name_ar'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_details_feed.py', 'fill_from_365', 'name_latin'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_details_feed.py', 'fill_from_match_page', 'name_ar'): 'the dict is built in this pass, so nothing is cleared',
    ('build_match_scorers.py', 'move_latin_names', 'player_name_ar'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_stats.py', 'label_ys_ids', 'fotmob_match_id'): 'the dict is built in this pass, so nothing is cleared',
    ('build_match_stats.py', 'repair_fotmob_ids', 'fotmob_id_source'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_match_table.py', 'apply_source_marks', 'fetched_at'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('build_news_ticker.py', 'label_body_kind', 'publisher_list'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('check_read_windows.py', 'audit', 'minutes_before_kickoff'): 'the dict is built in this pass, so nothing is cleared',
    ('export_lineups.py', 'rows_from_line', 'row_index'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('export_lineups.py', 'rows_from_line', 'row_label_ar'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('lineup_order.py', 'mark_photos', 'photo_fallback'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('lineup_post_whistle.py', 'apply_look', 'error'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('lineup_post_whistle.py', 'apply_look', 'error'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('lineup_post_whistle.py', 'apply_look', 'error'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('lineup_post_whistle.py', 'apply_look', 'error'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('lineup_post_whistle.py', 'apply_look', 'file'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('lineup_post_whistle.py', 'apply_look', 'file'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('live_from_lane.py', 'mark_disputed_score', 'away'): 'the dict is built in this pass, so nothing is cleared',
    ('live_from_lane.py', 'mark_disputed_score', 'home'): 'the dict is built in this pass, so nothing is cleared',
    ('live_job.py', 'parse', 'score_away'): 'the dict is built in this pass, so nothing is cleared',
    ('live_job.py', 'parse', 'score_home'): 'the dict is built in this pass, so nothing is cleared',
    ('quarantine_centre_rows.py', '_fill_the_field', 'channel_alt'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('quarantine_centre_rows.py', '_fill_the_field', 'channel_ar'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('quarantine_centre_rows.py', '_fill_the_field', 'channel_ar'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('quarantine_centre_rows.py', '_fill_the_field', 'channel_name_unresolved'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('repair_prefix_and_duplicate.py', 'repair', 'fotmob_away_id'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    ('repair_prefix_and_duplicate.py', 'repair', 'fotmob_home_id'): 'the removed value is recorded in another field of the same row (audited 2026-12-11)',
    # audited 2026-12-17 (parent): the eleven left after the pattern was widened. Each records the removal in a field
    # of the same row that names what happened, rather than repeating the value.
    ('apply_channels_audit_20261214.py', 'language_field', 'language'): 'the key is added as null where the row does not carry it - a default, not a removal - and the change log counts it with value=None',
    ('backfill_goal_names_from_centre.py', 'main', 'name_missing_reason'): 'the clear is the record: the condition above it (name_source == match_center) is why the reason no longer applies, and reason_cleared counts them',
    ('build_match_center.py', 'apply_channel_state_export', 'channel_state_read_at'): 'the row says why in channel_state (not_read / outside_window) and channel_state_source, set in the same branch',
    ('build_match_center.py', 'clear_a_score_that_did_not_change', 'score_was'): 'score_was is the record field itself, cleared when the published score did not move; the function name is the why and cleared counts them',
    ('build_match_events.py', 'build_score_conflict', 'scorer_count_agrees_with'): 'null is the answer "neither count agrees", and the conflict dict carries both counts (ours, theirs) beside it',
    ('files_read_without_writer.py', 'report', 'writer_module'): 'the entry is placed in the runtime bucket, and the bucket is what says why there is no writer module',
    ('guard_lineups_are_not_frozen.py', 'next_state', 'frozen_for_hours'): 'the value is unknown because first_frozen_at would not parse, and the row keeps that field',
    ('merge_directory_lines.py', 'apply', 'platform'): 'a row that now carries a line is a tv row and carries no platform (owner 2026-12-16); kind is the record and the gained log lists the row',
    ('merge_lineups_export.py', 'drop_short_sides', 'reason_ar'): 'state is restated from what the row carries (shape_of), and the sentence described an absence that is gone',
    ('write_referee_from_ys.py', 'build_rows', 'referee'): 'state (named_latin_only) and name_latin carry the name that could not be printed in Arabic',
}


def _functions(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            yield node


def _keys_written(fn):
    out = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) \
                        and isinstance(t.slice.value, str):
                    out.add(t.slice.value)
    return out


def clears():
    """Every `row['field'] = None` in scripts/, with the function that holds it and what it records beside it."""
    found = []
    for root, dirs, files in os.walk(SCRIPTS):
        dirs[:] = [d for d in dirs if d != '__pycache__']
        for name in sorted(files):
            if not name.endswith('.py'):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, SCRIPTS)
            with open(path, encoding='utf-8') as f:
                try:
                    tree = ast.parse(f.read())
                except SyntaxError:
                    continue
            for fn in _functions(tree):
                written = _keys_written(fn)
                for sub in ast.walk(fn):
                    if not (isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Constant)
                            and sub.value.value is None):
                        continue
                    for t in sub.targets:
                        if not (isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)
                                and isinstance(t.slice.value, str)):
                            continue
                        key = t.slice.value
                        recorded = sorted(k for k in written if RECORD.search(k) and k != key)
                        found.append((rel, fn.name, key, recorded))
    return found


class AClearSaysWhy(unittest.TestCase):
    def test_the_scan_sees_the_clears(self):
        # a scan that silently finds nothing passes every rule below it
        self.assertGreaterEqual(len(clears()), 90)

    def test_a_new_clear_records_what_it_removed(self):
        unexplained = ['%s:%s clears %r and records nothing beside it' % (rel, fn, key)
                       for rel, fn, key, recorded in clears()
                       if not recorded and (rel, fn, key) not in ALLOWED]
        self.assertEqual([], unexplained)

    def test_every_allowed_clear_still_exists(self):
        # a stale entry is a hole: the file may have moved on and a new clear can hide behind the old name
        live = {(rel, fn, key) for rel, fn, key, _ in clears()}
        stale = sorted(k for k in ALLOWED if k not in live)
        self.assertEqual([], stale)

    def test_a_cleared_commentator_state_says_why(self):
        rec = {'commentator_state': 'not_announced_yet'}
        B.back_commentator_state(rec, {'pairs': []})
        self.assertIsNone(rec.get('commentator_state'))
        self.assertTrue(str(rec.get('commentator_state_absent') or '').strip())

    def test_a_state_its_sources_name_stands(self):
        rec = {'commentator_state': 'not_announced_yet'}
        B.back_commentator_state(rec, {'pairs': [{'sources': ['ysscores']}]})
        self.assertEqual('not_announced_yet', rec.get('commentator_state'))
        self.assertFalse(rec.get('commentator_state_absent'))
        self.assertEqual('match_channels_pairs', rec['commentator_provenance']['source'])


if __name__ == '__main__':
    unittest.main()
